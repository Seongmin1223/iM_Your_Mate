"""비교표 카드: 상품 기준표 + 결정론적 계산 + LLM 숫자 검증."""
import pytest
from fastapi.testclient import TestClient

from tests.helpers import card, kinds, link
from app.config import Settings
from app.llm.demo import DemoGenerator
from app.main import create_app
from app.products import engine as products
from app.signals import extract
from app.products.calc import moim_rate, savings_vs_loan
from app.schemas import MateTurn

FAST = dict(llm_provider="demo", typing_min_ms=0, typing_ms_per_char=0, typing_max_ms=0, session_backend="memory")
SAVINGS_TEXT = "세븐적금에 180만 원 모았는데 만기 1개월 전에 급전 100만 원이 2주 필요해. 적금 깰까?"


# ---------- 계산 ----------

def test_savings_vs_loan_matches_hand_calculation():
    r = savings_vs_loan(balance=1_800_000, need=1_000_000, days=14, term_months=7, rate=4.5,
                        cancel_rate=0.4, monthly_max=300_000, ltv=0.95, spread_app=1.0)
    assert r.months_paid == 6 and r.monthly == 300_000
    assert r.maturity_interest == 30_375          # 30만 × 4.5% × (7+6+5+4+3+2)/12
    assert r.cancel_interest == 2_100             # 30만 × 0.4% × (6+5+4+3+2+1)/12
    assert r.loss_if_cancel == 28_275
    assert r.loan_rate == 5.5 and r.loan_interest == 2_110   # 100만 × 5.5% × 14/365
    assert r.within_limit and r.saving_by_loan == 26_165


def test_loan_over_limit_is_flagged():
    r = savings_vs_loan(balance=500_000, need=1_000_000, days=14, term_months=7, rate=4.5,
                        cancel_rate=0.4, monthly_max=300_000, ltv=0.95, spread_app=1.0)
    assert not r.within_limit and r.loan_limit == 475_000


def test_moim_rate_caps_member_bonus():
    kw = dict(base_rate=0.01, balance_bonus=1.0, member_bonus=0.2, member_bonus_max_count=5)
    assert moim_rate(auto_members=3, **kw).with_members == 1.61
    assert moim_rate(auto_members=15, **kw).with_members == 2.01
    assert moim_rate(auto_members=0, **kw).best == 2.01


# ---------- 의도 → 비교표 종류 ----------

def test_detect_kind_is_owner_only_for_specialist_tables():
    assert products.detect_kind(extract("적금 깰까 고민돼"), "woody") == "savings_vs_loan"
    assert products.detect_kind(extract("적금 깰까 고민돼"), "dandi") is None          # 우디에게 제안부터
    assert products.detect_kind(extract("전세 보증금이 모자라"), "ttokdi") == "jeonse_options"
    assert products.detect_kind(extract("동호회 총무 통장 뭐로 하지"), "dandi") == "moim_rate"   # 일상 메이트 누구나
    assert products.detect_kind(extract("축구 동호회 회비 얼마로 해?"), "dandi") is None          # 회비일 알림 제안 쪽


# ---------- 숫자 검증 ----------

def _turn(*bubbles):
    return MateTurn(sticker_id="x", reply_bubbles=list(bubbles))


def test_enforce_numbers_keeps_correct_and_rounded_numbers():
    comp = products.build("savings_vs_loan", extract(SAVINGS_TEXT))
    turn = _turn("지금 깨면 이자가 약 2만 8천 원 줄어.", "예담대로 쓰면 이자는 약 2,100원이야. 연 5.5%고.")
    assert products.enforce_numbers(turn, comp) == []
    assert "2,100원" in turn.reply_bubbles[1]


def test_enforce_numbers_replaces_made_up_numbers():
    comp = products.build("savings_vs_loan", extract(SAVINGS_TEXT))
    turn = _turn("지금 적금 깨면 4만 원 가까이 날아가!", "예담대 이자는 2,110원이야.")
    notes = products.enforce_numbers(turn, comp)
    assert notes and "28,275원" in turn.reply_bubbles[0]
    assert "4만" not in turn.reply_bubbles[0]


# ---------- API ----------

@pytest.fixture
def client():
    return TestClient(create_app(Settings(**FAST), generator=DemoGenerator(), serve_frontend=False))


def chat(client, sid=None, daily="woody", **kw):
    r = client.post("/api/chat", json={"session_id": sid, "daily_mate": daily, **kw})
    assert r.status_code == 200, r.text
    return r.json()


def test_woody_attaches_savings_table_with_options_side_by_side(client):
    body = chat(client, message=SAVINGS_TEXT)
    comp = card(body, "comparison")
    assert body["active_character"] == "woody" and comp["kind"] == "savings_vs_loan"
    assert comp["columns"][0].startswith("비상금박스")             # 대출 권유보다 여유분 확인이 먼저
    assert any("세전" in n for n in comp["notices"])
    assert "2,110원" in " ".join(body["turn"]["reply_bubbles"])
    assert card(body, "subscription") is None              # 카드는 한 번에 하나만


def test_savings_table_comes_after_accepting_offer(client):
    first = chat(client, daily="dandi", message=SAVINGS_TEXT)
    assert card(first, "offer")["to_character"] == "woody" and card(first, "comparison") is None
    second = chat(client, sid=first["session_id"], daily="dandi", accept_offer=True)
    assert second["active_character"] == "woody"
    assert card(second, "comparison")["kind"] == "savings_vs_loan"


def test_same_table_is_not_repeated_right_away(client):
    first = chat(client, message=SAVINGS_TEXT)
    again = chat(client, sid=first["session_id"], message=SAVINGS_TEXT)
    assert card(again, "comparison") is None
    changed = chat(client, sid=first["session_id"], message="적금 깨면 손해야? 50만 원만 3주 필요해")
    assert card(changed, "comparison")["title"].startswith("급전 50만 원 · 21일")


def test_moim_table_from_daily_mate_with_tool(client):
    body = chat(client, daily="dandi", message="격주 축구 동호회 15명인데 회비 걷을 총무 통장 뭐로 하지")
    comp = card(body, "comparison")
    assert comp["kind"] == "moim_rate" and comp["rows"][0]["values"][-1] == "2.01%"
    assert any("구간에만" in n for n in comp["notices"])            # 우대 구간 고지
    assert card(body, "tool")["tool"] == "moim_account"
