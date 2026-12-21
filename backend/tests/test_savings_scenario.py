"""시나리오 ② 청년 적금 해지 방어: 계산 엔진 비교표 · 숫자 검증 · 기억 노트 · 만기 D-7 알림."""
from fastapi.testclient import TestClient

from app.config import Settings
from app.llm.demo import DemoGenerator
from app.main import create_app
from app.products.compare import build_savings, enforce_numbers, parse_savings_slots
from app.schemas import MateTurn

FAST = dict(llm_provider="demo", typing_min_ms=0, typing_ms_per_char=0, typing_max_ms=0, session_backend="memory")
MSG = "세븐적금 180만 원 모았는데 100만 원 2주 급해, 깰까?"


def _client():
    return TestClient(create_app(Settings(**FAST), generator=DemoGenerator(), serve_frontend=False))


def test_parse_and_calc_match_team_baseline():
    slots = parse_savings_slots(MSG)
    assert (slots.balance, slots.need, slots.days) == (1_800_000, 1_000_000, 14)
    facts = " ".join(build_savings(slots).facts)
    for n in ("30,375원", "2,100원", "28,275원", "2,110원"):
        assert n in facts


def test_wrong_number_in_reply_is_replaced_by_calc():
    c = build_savings(parse_savings_slots(MSG))
    turn = MateTurn(sticker_id="woody_calm", reply_bubbles=["깨면 5만 원 손해야", "대출 이자는 2,110원 정도"])
    notes = enforce_numbers(turn, c)
    assert notes and "28,275원" in turn.reply_bubbles[0] and turn.reply_bubbles[1] == "대출 이자는 2,110원 정도"


def test_woody_gets_comparison_memory_and_maturity_offer():
    c = _client()
    r = c.post("/api/chat", json={"daily_mate": "dandi", "target_character": "woody", "message": MSG}).json()
    assert r["active_character"] == "woody"
    assert r["comparison"]["kind"] == "savings_vs_loan" and len(r["comparison"]["columns"]) == 3
    assert r["turn"]["subscription_offer"]["kind"] == "savings_maturity"
    notes = c.get(f"/api/sessions/{r['session_id']}/memory").json()
    keep = [n for n in notes if n["key"] == "goal.savings_keep"]
    assert keep and "원" not in keep[0]["summary"]          # 금액은 기억하지 않는다


def test_other_mates_do_not_show_comparison():
    r = _client().post("/api/chat", json={"daily_mate": "dandi", "message": MSG}).json()
    assert r["active_character"] == "dandi" and r["comparison"] is None and r["offer"]["to_character"] == "woody"


def test_maturity_d7_notification_has_one_tap_goal_action():
    c = _client()
    sid = c.post("/api/chat", json={"daily_mate": "woody", "message": MSG}).json()["session_id"]
    assert c.post(f"/api/sessions/{sid}/subscriptions/accept").json()["owner"] == "woody"
    n = c.post(f"/api/sessions/{sid}/simulate/savings_d7").json()["notifications"][0]
    assert n["owner"] == "woody" and "세븐적금" in n["text"]
    go = c.post("/api/chat", json={"session_id": sid, "notification_id": n["id"], "notification_action": "proceed"}).json()
    tc = go["turn"]["tool_call"]
    assert tc and tc["name"] == "set_goal" and tc["prefill"] is not None


def test_maturity_notification_numbers_match_calc_engine():
    # 만기 알림 문구의 숫자도 계산 엔진 기본값(180만·100만·14일)과 같아야 한다
    from app.products.compare import SavingsSlots, compute, won
    from app.triggers.engine import load_catalog
    r = compute(SavingsSlots())
    slots = load_catalog()[0]["savings_maturity"].event_slots
    assert slots["interest"] == won(r.maturity_interest)
    assert slots["cancel"] == won(r.cancel_interest)
    assert slots["kept"] == won(r.loss_if_cancel)
