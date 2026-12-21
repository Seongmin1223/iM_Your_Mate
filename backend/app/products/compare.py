"""적금 해지 고민 순간을 찾아 비교표 카드를 만든다 (시나리오 ②).

- 숫자는 catalog.yaml(팀 공통 기준표)과 calc.py 에서만 나온다.
- 모델에는 facts(말로 옮길 사실)만 넘기고, 답변에 계산과 다른 숫자가 있으면 계산값 문장으로 바꾼다.
- 추천 표시 없이 선택지를 나란히 두고 고르는 건 사용자 몫이다 (금소법 적합성·설명의무).
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from ..schemas import Comparison, ComparisonRow, MateTurn
from .calc import SavingsVsLoan, savings_vs_loan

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


# ---------- 상황 감지 ----------

_SAVINGS_RE = re.compile(r"적금|세븐|예금")
_CANCEL_RE = re.compile(r"깰까|깨야|깨면|깨도|깰래|해지|중도\s*해지|빼야|빼서|급전|급해|급하게|당장\s*필요")
_AMOUNT_RE = re.compile(r"(\d{1,4})\s*만\s*원?|(\d)\s*천\s*만?\s*원?")
_HAVE_RE = re.compile(r"모았|모은|넣었|넣은|있어|있는|들어\s*있")
_NEED_RE = re.compile(r"급|필요|빌려|써야|모자|부족")
_DAYS_RE = re.compile(r"(\d{1,2})\s*(주|일|개월|달)")


@dataclass
class SavingsSlots:
    balance: int | None = None
    need: int | None = None
    days: int | None = None


def is_savings_cancel(text: str) -> bool:
    return bool(text and _SAVINGS_RE.search(text) and _CANCEL_RE.search(text))


def parse_savings_slots(text: str) -> SavingsSlots:
    """'세븐적금 180만 원 모았는데 100만 원 2주 급해' → 잔액 180만, 필요 100만, 14일."""
    slots = SavingsSlots()
    amounts: list[tuple[int, int, int]] = []   # (금액, 시작, 끝)
    for m in _AMOUNT_RE.finditer(text or ""):
        val = int(m.group(1)) * 10_000 if m.group(1) else int(m.group(2)) * 10_000_000
        amounts.append((val, m.start(), m.end()))
    for val, _s, end in amounts:
        after = text[end:end + 10]
        if slots.balance is None and _HAVE_RE.search(after):
            slots.balance = val
        elif slots.need is None and _NEED_RE.search(after):
            slots.need = val
    rest = [v for v, _s, _e in amounts if v not in (slots.balance, slots.need)]
    if slots.balance is None and slots.need is None and len(rest) >= 2:
        slots.balance, slots.need = max(rest[:2]), min(rest[:2])
    elif slots.balance is None and rest and slots.need is not None:
        slots.balance = rest[0]
    elif slots.need is None and rest:
        slots.need = rest[0]
    if m := _DAYS_RE.search(text or ""):
        n, unit = int(m.group(1)), m.group(2)
        slots.days = n * 7 if unit == "주" else n * 30 if unit in ("개월", "달") else n
    return slots


def detect(text: str, character_id: str) -> Comparison | None:
    """적금 담당(우디)이 해지 고민을 들었을 때만 비교표를 만든다."""
    if character_id != "woody" or not is_savings_cancel(text):
        return None
    return build_savings(parse_savings_slots(text))


def compute(slots: SavingsSlots) -> SavingsVsLoan:
    p = load_products()
    s, loan, d = p["savings"]["seven"], p["deposit_loan"], p["defaults"]
    return savings_vs_loan(
        balance=slots.balance or d["balance"], need=slots.need or d["need"], days=slots.days or d["days"],
        term_months=s["term_months"], rate=s["rate"], cancel_rate=s["cancel_rate"],
        monthly_max=s["monthly_max"], ltv=loan["ltv"], spread_app=loan["spread_app"],
    )


def build_savings(slots: SavingsSlots) -> Comparison:
    p = load_products()
    s, loan = p["savings"]["seven"], p["deposit_loan"]
    r = compute(slots)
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


def facts_block(c: Comparison) -> str:
    """모델 프롬프트에 넣는 계산 결과. 이 숫자 밖의 금액·금리는 말하지 않게 한다."""
    return ("[계산 엔진 결과 — 금액·금리는 아래 숫자만 써라. 추천하지 말고 선택은 사용자에게 돌려라]\n"
            + "\n".join(f"- {f}" for f in c.facts) + f"\n- 마무리 질문: {c.ask}")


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
    fixed = False
    for i, bubble in enumerate(turn.reply_bubbles):
        if any(not _matches(v, allowed) for v in _values(bubble)):
            turn.reply_bubbles[i] = c.ask if fixed else " ".join(c.facts[1:])
            fixed = True
    return ["계산 결과와 다른 숫자가 있어 계산값으로 바로잡음"] if fixed else []
