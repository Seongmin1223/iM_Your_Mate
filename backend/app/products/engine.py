"""대화 맥락에서 비교가 필요한 순간을 찾아 비교표 카드(Comparison)를 만든다.

- 숫자는 catalog.yaml(팀 공통 기준표)과 calc.py 에서만 나온다.
- LLM 에는 facts(말로 옮길 사실)만 넘기고, 답변에 계산과 다른 숫자가 있으면 바로잡는다.
- 추천 대신 선택지를 나란히 보여주고 고르는 건 사용자 몫으로 둔다 (금소법 적합성·설명의무).
"""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from ..schemas import Comparison, ComparisonRow, MateTurn
from ..signals import Signals, Slots
from .calc import moim_rate, savings_vs_loan

CATALOG_PATH = Path(__file__).with_name("catalog.yaml")


@lru_cache
def load_products() -> dict[str, Any]:
    with CATALOG_PATH.open(encoding="utf-8") as f:
        return yaml.safe_load(f)


def won(n: int) -> str:
    return f"{n:,}원"


def man(n: int) -> str:
    """1800000 → '180만 원' (만 원 단위로 떨어질 때만)."""
    return f"{n // 10000:,}만 원" if n % 10000 == 0 else won(n)


def pct(x: float) -> str:
    return f"{x:.2f}".rstrip("0").rstrip(".") + "%"


# ---------- 상황 감지 (신호 → 비교표 종류) ----------

DEFAULTS = {"balance": 1_800_000, "need": 1_000_000, "days": 14}   # 기준표 실전 예시


def detect_kind(signals: Signals, character_id: str) -> str | None:
    for kind, spec in load_products()["comparisons"].items():
        if spec["intent"] in signals.intents and spec.get("owner") in (None, character_id):
            return kind
    return None


def build(kind: str, signals: Signals) -> Comparison:
    p = load_products()
    if kind == "savings_vs_loan":
        return _savings(p, signals.slots)
    if kind == "moim_rate":
        return _moim(p, signals.slots)
    if kind == "jeonse_options":
        return _jeonse(p)
    raise KeyError(kind)


def _savings(p: dict, slots: Slots) -> Comparison:
    s, loan = p["savings"]["seven"], p["deposit_loan"]
    balance = slots.balance or DEFAULTS["balance"]
    need = slots.need or DEFAULTS["need"]
    days = slots.days or DEFAULTS["days"]
    r = savings_vs_loan(balance=balance, need=need, days=days, term_months=s["term_months"], rate=s["rate"],
                        cancel_rate=s["cancel_rate"], monthly_max=s["monthly_max"],
                        ltv=loan["ltv"], spread_app=loan["spread_app"])
    loan_cost = f"이자 약 {won(r.loan_interest)}" if r.within_limit else f"한도 {man(r.loan_limit)}까지만 가능"
    facts = [
        f"{s['name']}에 {man(r.balance)} 모은 기준({s['term_months']}개월 중 {r.months_paid}개월째)으로 계산했어.",
        f"지금 깨면 만기 때 받을 이자 {won(r.maturity_interest)} 중 {won(r.cancel_interest)}만 받아서 "
        f"약 {won(r.loss_if_cancel)}이 줄어.",
        f"{man(r.need)}을 {r.days}일 동안 예적금담보대출(앱, 연 {pct(r.loan_rate)})로 쓰면 이자는 약 {won(r.loan_interest)}이야.",
    ]
    if not r.within_limit:
        facts[2] = f"예적금담보대출은 적금 잔액의 95%인 {man(r.loan_limit)}까지만 빌릴 수 있어."
    return Comparison(
        kind="savings_vs_loan",
        title=f"급전 {man(r.need)} · {r.days}일, 어떻게 막을까",
        columns=["비상금박스·여유분", "적금 중도해지", "예적금담보대출(앱)"],
        rows=[
            ComparisonRow(label="이번에 드는 비용", values=["0원", f"이자 약 {won(r.loss_if_cancel)} 줄어듦", loan_cost]),
            ComparisonRow(label="적금 이자(세전)", values=[f"{won(r.maturity_interest)} 그대로",
                                                       f"{won(r.cancel_interest)}만 받음", f"{won(r.maturity_interest)} 그대로"]),
            ComparisonRow(label="조건", values=["여유분이 있을 때만",
                                              f"우대금리 소멸, 중도해지이율 연 {pct(r.cancel_rate)}",
                                              f"연 {pct(r.loan_rate)} (약정 {pct(r.rate)} + {pct(loan['spread_app'])}p), "
                                              f"중도상환수수료 {won(loan['prepay_fee'])}"]),
            ComparisonRow(label="주의할 점", values=["-", "되돌릴 수 없음", "못 갚으면 만기 때 적금에서 상계"]),
        ],
        facts=facts,
        ask="그 전에, 비상금박스나 다른 통장에 여유분은 없어? 있으면 그게 제일 부담이 적어.",
        notices=[f"세전 기준이에요. 이자소득세 {pct(p['tax_rate'])}는 별도예요",
                 f"적금은 월 {man(r.monthly)}씩 넣은 것으로 가정했어요",
                 "실제 대출 금리·한도는 은행 심사에서 확정돼요", p["basis_note"]],
        basis=f"팀 공통 기준표 {p['basis_date']} · 단리 계산",
    )


def _moim(p: dict, slots: Slots) -> Comparison:
    m = p["moim"]
    members = slots.members
    cap = m["member_bonus_max_count"]
    r = moim_rate(auto_members=min(members or cap, cap), base_rate=m["base_rate"], balance_bonus=m["balance_bonus"],
                  member_bonus=m["member_bonus"], member_bonus_max_count=cap)
    band = f"{m['balance_min'] // 10000}~{man(m['balance_max'])}"
    facts = [
        f"{m['name']}은 기본 연 {pct(r.base)}이고, 잔액이 {band} 구간이면 연 {pct(m['balance_bonus'])}p가 더해져.",
        f"회비를 iM 계좌에서 자동이체하는 멤버 1명당 연 {pct(m['member_bonus'])}p씩, 최대 {cap}명까지 올라가서 "
        f"다 채우면 최고 연 {pct(r.best)}야.",
    ]
    return Comparison(
        kind="moim_rate",
        title="모임통장 금리, 조건별로 보면",
        columns=["기본", f"잔액 {band}", f"+ 자동이체 멤버 {r.auto_members}명"],
        rows=[
            ComparisonRow(label="적용 금리(연)", values=[pct(r.base), pct(r.with_balance), pct(r.with_members)]),
            ComparisonRow(label="필요한 것", values=["없음", f"잔액 {band} 유지",
                                                  f"멤버 {r.auto_members}명이 iM 계좌로 회비 자동이체"]),
        ],
        facts=facts,
        ask="총무 통장을 이걸로 열어볼래? 조건은 카드에 다 적어뒀어.",
        notices=[f"잔액 우대는 {band} 구간에만 적용돼요",
                 f"자동이체 우대는 멤버 {cap}명(+{pct(m['member_bonus'] * cap)}p)까지예요",
                 f"모임원은 최대 {m['max_members']}명까지 초대할 수 있어요", p["basis_note"]],
        basis=f"팀 공통 기준표 {p['basis_date']}",
    )


def _jeonse(p: dict) -> Comparison:
    opts = p["jeonse"]["options"]
    rows = [ComparisonRow(label=label, values=[o[key] for o in opts])
            for label, key in (("금리", "rate"), ("진행 방식", "process"), ("한도(공시)", "limit"), ("대상", "who"))]
    return Comparison(
        kind="jeonse_options",
        title="전월세 자금, 길은 크게 두 갈래",
        columns=[o["name"] for o in opts],
        rows=rows,
        facts=["요건이 되면 정책자금인 청년전용 버팀목이 금리가 가장 낮은 편이라 먼저 확인하는 게 순서야.",
               "다만 버팀목은 기금e든든 신청 뒤 영업점 방문이 필요하고, 무방문전세는 앱에서 끝나는 대신 은행 금리야."],
        ask="최저금리랑 빠른 진행 중에 뭐가 더 급해? 확정 금리·한도는 은행 심사에서 나와.",
        notices=[*p["jeonse"]["extras"], "확정 금리·한도는 은행 심사에서 정해져요", p["basis_note"]],
        basis=f"팀 공통 기준표 {p['basis_date']}",
    )


# ---------- 답변 숫자 검증 ----------

_NUM_RE = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*(만\s*원|만원|원|%p|%)")


def _values(text: str) -> list[tuple[str, float]]:
    out = []
    for m in _NUM_RE.finditer(text):
        n = float(m.group(1).replace(",", ""))
        unit = m.group(2).replace(" ", "")
        if unit.startswith("만"):
            out.append(("won", n * 10_000))
        elif unit == "원":
            out.append(("won", n))
        else:
            out.append(("pct", n))
    return out


def allowed_values(c: Comparison) -> list[tuple[str, float]]:
    texts = [*c.facts, c.ask, c.title, *c.notices, *c.columns,
             *(v for row in c.rows for v in (row.label, *row.values))]
    return _values(" ".join(texts))


def _matches(v: tuple[str, float], allowed: list[tuple[str, float]]) -> bool:
    unit, x = v
    for u, a in allowed:
        if u != unit:
            continue
        tol = max(abs(a) * 0.03, 0.005 if unit == "pct" else 1)   # '약 2,100원' 같은 반올림은 허용
        if abs(x - a) <= tol:
            return True
    return False


def enforce_numbers(turn: MateTurn, c: Comparison) -> list[str]:
    """계산 결과에 없는 금액·금리를 말한 말풍선은 계산 결과 문장으로 바꾼다."""
    allowed = allowed_values(c)
    notes: list[str] = []
    fixed = False
    for i, bubble in enumerate(turn.reply_bubbles):
        if any(not _matches(v, allowed) for v in _values(bubble)):
            turn.reply_bubbles[i] = c.ask if fixed else " ".join(c.facts[1:])
            fixed = True
    if fixed:
        notes.append("계산 결과와 다른 숫자가 있어 계산값으로 바로잡음")
    return notes
