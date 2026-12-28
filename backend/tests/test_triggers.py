"""트리거 레이어 1단계: 대화 내 구독 → 결정 순간 → 캐릭터 대화창 직행 → 1탭 실행."""
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.llm.demo import DemoGenerator
from app.main import create_app
from app.triggers.engine import load_catalog

FAST = dict(llm_provider="demo", typing_min_ms=0, typing_ms_per_char=0, typing_max_ms=0, session_backend="memory")


@pytest.fixture
def client():
    return TestClient(create_app(Settings(**FAST), generator=DemoGenerator(), serve_frontend=False))


class Chat:
    def __init__(self, client, daily="dandi"):
        self.c, self.sid, self.daily = client, None, daily

    def __call__(self, message="", **kw):
        r = self.c.post("/api/chat", json={"message": message, "session_id": self.sid, "daily_mate": self.daily, **kw})
        assert r.status_code == 200, r.text
        body = r.json()
        self.sid = body["session_id"]
        return body

    def api(self, method, path, **kw):
        r = self.c.request(method, f"/api/sessions/{self.sid}{path}", **kw)
        assert r.status_code == 200, r.text
        return r.json()


def test_every_kind_has_a_one_tap_action():
    kinds, _ = load_catalog()
    assert len(kinds) == 6
    assert all(k.action_tool and k.action_summary for k in kinds.values())   # No Action, No Push


def test_full_loop_fx_target(client):
    chat = Chat(client, "dandi")
    body = chat("다음 달 일본 여행 가는데 환전 언제 하지?")
    offer = body["turn"]["subscription_offer"]
    assert offer["kind"] == "fx_target" and offer["owner"] == "dandi" and "찔러줄까" in offer["question"]

    accepted = chat.api("POST", "/subscriptions/accept")
    assert accepted["subscription"]["kind"] == "fx_target" and "찔러줄게" in accepted["reply"]

    made = chat.api("POST", "/simulate/fx_drop")["notifications"]
    assert len(made) == 1 and made[0]["owner"] == "dandi" and made[0]["tone"] == "good"
    assert "889" not in made[0]["text"]                       # 좋은 소식은 수치를 숨겨 궁금증 유발

    opened = chat.api("POST", f"/notifications/{made[0]['id']}/open")
    assert opened["active_character"] == "dandi" and opened["notification"]["status"] == "opened"
    assert opened["turn"]["reply_bubbles"] == [made[0]["text"]]   # 알림 문구가 첫 말풍선

    done = chat(notification_id=made[0]["id"], notification_action="proceed")
    assert done["turn"]["tool_call"]["name"] == "fx_exchange"
    assert "889" in done["turn"]["tool_call"]["summary"]       # Pre-fill
    assert "889" in done["turn"]["reply_bubbles"][1]           # 열어본 뒤엔 수치 공개


def test_no_subscription_no_push(client):
    chat = Chat(client)
    chat("오늘 날씨 좋다")
    assert chat.api("POST", "/simulate/fx_drop")["notifications"] == []


def test_risk_alert_is_transparent_and_owner_is_offering_character(client):
    chat = Chat(client, "woody")
    body = chat("이번 주 월세랑 카드값 나가는데 통장 괜찮아?")
    assert body["turn"]["subscription_offer"]["kind"] == "balance_guard"
    chat.api("POST", "/subscriptions/accept")
    n = chat.api("POST", "/simulate/rent_eve")["notifications"][0]
    assert n["owner"] == "woody" and n["tone"] == "risk"
    assert "50만 원" in n["text"] and "12만 원" in n["text"]   # 위험 알림은 핵심 수치를 한 줄에 공개


def test_specialist_owner_switches_chat_on_open(client):
    chat = Chat(client, "dandi")
    chat(target_character="ttokdi")
    body = chat("신용점수 올리는 방법 알려줘")
    assert body["turn"]["subscription_offer"]["owner"] == "ttokdi"
    chat.api("POST", "/subscriptions/accept")
    chat(target_character="dandi")                             # 일상으로 돌아가 있어도
    n = chat.api("POST", "/simulate/credit_up")["notifications"][0]
    opened = chat.api("POST", f"/notifications/{n['id']}/open")
    assert opened["active_character"] == "ttokdi" and opened["mode"] == "specialist"


def test_declined_kind_is_not_offered_again(client):
    chat = Chat(client)
    assert chat("친구 결혼식 축의금 얼마 해?")["turn"]["subscription_offer"]
    chat.api("POST", "/subscriptions/decline")
    assert chat("결혼식 또 있네")["turn"]["subscription_offer"] is None


def test_subscribed_kind_is_not_offered_again(client):
    chat = Chat(client)
    chat("축구 동호회 회비 얼마로 해?")
    chat.api("POST", "/subscriptions/accept")
    assert chat("동호회 회비 또 걷어야 해")["turn"]["subscription_offer"] is None


def test_later_counts_ignore_and_stop_unsubscribes(client):
    chat = Chat(client)
    chat("축구 동호회 회비 얼마로 해?")
    sub = chat.api("POST", "/subscriptions/accept")["subscription"]
    n1 = chat.api("POST", "/simulate/dues_day")["notifications"][0]
    chat(notification_id=n1["id"], notification_action="later")
    assert chat.api("GET", "/subscriptions")[0]["ignored"] == 1

    n2 = chat.api("POST", "/simulate/dues_day")["notifications"][0]
    stop = chat(notification_id=n2["id"], notification_action="stop")
    assert "안 보낼게" in stop["turn"]["reply_bubbles"][0]
    assert chat.api("GET", "/subscriptions") == []
    assert chat.api("POST", "/simulate/dues_day")["notifications"] == []
    assert sub["id"] == n1["subscription_id"]


def test_memory_control_reset_all(client):
    chat = Chat(client)
    chat("축구 동호회 회비 얼마로 해?")
    chat.api("POST", "/subscriptions/accept")
    chat("결혼식 축의금 얼마 해?")
    chat.api("POST", "/subscriptions/decline")
    assert chat.api("DELETE", "/subscriptions")["removed"] == 1
    assert chat("결혼식 또 있네")["turn"]["subscription_offer"]   # 거절 기록도 지워져 다시 제안 가능


def test_no_offer_on_fraud_damage(client):
    body = Chat(client)("문자 링크 눌러서 환전 앱 깔았어")
    assert body["turn"]["subscription_offer"] is None


def test_accept_without_offer_is_conflict(client):
    chat = Chat(client)
    chat("안녕")
    r = client.post(f"/api/sessions/{chat.sid}/subscriptions/accept")
    assert r.status_code == 409


def test_events_listed(client):
    ids = [e["id"] for e in client.get("/api/triggers/events").json()]
    assert ids == ["fx_drop", "rent_eve", "credit_up", "wedding_eve", "dues_day", "savings_d7"]


def test_decline_cooldown_blocks_then_reoffers_without_auto_subscribe():
    # 유예기간(3턴) 동안 재제안 차단, 종료 후에도 자동 구독·발송 없이 관련 상황 재발생 시에만 재제안
    c = TestClient(create_app(
        Settings(**FAST, trigger_reoffer_cooldown_turns=3, offer_cooldown_turns=10),
        generator=DemoGenerator(), serve_frontend=False,
    ))
    chat = Chat(c)
    assert chat("친구 결혼식 축의금 얼마 해?")["turn"]["subscription_offer"]["kind"] == "event_reminder"
    chat.api("POST", "/subscriptions/decline")

    for _ in range(3):
        assert chat("결혼식 축의금 또 고민이야")["turn"]["subscription_offer"] is None
    # 유예 종료 직전·직후에도 자동 구독/발송 없음
    assert chat.api("GET", "/subscriptions") == []
    assert chat.api("POST", "/simulate/wedding_eve")["notifications"] == []
    # 유예기간 종료 후 관련 상황 재발생 시 구독 의사 재확인 가능
    reoffer = chat("친구 결혼식 축의금 얼마 낼까?")["turn"]["subscription_offer"]
    assert reoffer is not None and reoffer["kind"] == "event_reminder"


def test_stop_unsubscribes_blocks_push_and_applies_reoffer_cooldown():
    c = TestClient(create_app(
        Settings(**FAST, trigger_reoffer_cooldown_turns=2),
        generator=DemoGenerator(), serve_frontend=False,
    ))
    chat = Chat(c)
    chat("축구 동호회 회비 얼마로 해?")
    chat.api("POST", "/subscriptions/accept")
    n = chat.api("POST", "/simulate/dues_day")["notifications"][0]
    chat(notification_id=n["id"], notification_action="stop")

    # 구독 중단 직후 발송 차단 + 유예기간(2턴) 내 동일 제안 차단
    assert chat.api("GET", "/subscriptions") == []
    assert chat.api("POST", "/simulate/dues_day")["notifications"] == []
    assert chat("동호회 회비 또 걷어야 해")["turn"]["subscription_offer"] is None
    assert chat("회비 정산해야 하는데")["turn"]["subscription_offer"] is None
    # 유예 종료 후 관련 상황 재발생 시 재제안 가능 (자동 구독 아님)
    assert chat.api("GET", "/subscriptions") == []
    reoffer = chat("이번 달 동호회 회비 어떻게 걷지?")["turn"]["subscription_offer"]
    assert reoffer is not None and reoffer["kind"] == "dues_day"


def test_explicit_resubscribe_allowed_during_cooldown_and_rejects_negative():
    c = TestClient(create_app(
        Settings(**FAST, trigger_reoffer_cooldown_turns=6),
        generator=DemoGenerator(), serve_frontend=False,
    ))
    chat = Chat(c, "woody")
    chat("세븐적금 180만 원 모았는데 100만 원 2주 급해, 깰까?")
    chat.api("POST", "/subscriptions/decline")
    assert chat("세븐적금 만기 고민이야")["turn"]["subscription_offer"] is None
    # 부정 표현은 재구독으로 오판하지 않음
    assert chat("세븐적금 만기 알림 다시 안 받을래")["turn"]["subscription_offer"] is None
    # 명시적 재구독 요청은 유예 중에도 제안 → 수락으로 재구독 가능
    offer = chat("세븐적금 만기 알림 다시 알려줘")["turn"]["subscription_offer"]
    assert offer is not None and offer["kind"] == "savings_maturity"
    accepted = chat.api("POST", "/subscriptions/accept")
    assert accepted["subscription"]["kind"] == "savings_maturity"
    assert len(chat.api("POST", "/simulate/savings_d7")["notifications"]) == 1


def test_other_kinds_independent_and_later_keeps_subscription_without_repush_promise(client):
    chat = Chat(client)
    chat("친구 결혼식 축의금 얼마 해?")
    chat.api("POST", "/subscriptions/decline")
    # 다른 알림 유형(fx_target)은 독립적으로 정상 제안
    fx = chat("일본 여행 환전 언제 하지?")["turn"]["subscription_offer"]
    assert fx is not None and fx["kind"] == "fx_target"
    chat.api("POST", "/subscriptions/accept")
    n = chat.api("POST", "/simulate/fx_drop")["notifications"][0]
    later = chat(notification_id=n["id"], notification_action="later")
    reply = later["turn"]["reply_bubbles"][0]
    # 구독 유지 + 미구현 자동 재알림 약속 문구 미포함
    assert len(chat.api("GET", "/subscriptions")) == 1
    assert "보류" in reply or "미뤄" in reply
    assert "다시 알려" not in reply and "다시 찔러" not in reply


def test_cooldown_persists_across_sqlite_reload_and_legacy_schema(tmp_path):
    from app.session import SessionState, SqliteSessionStore

    db_path = tmp_path / "sessions.db"
    cfg = Settings(
        llm_provider="demo", typing_min_ms=0, typing_ms_per_char=0, typing_max_ms=0,
        session_backend="sqlite", session_db_path=str(db_path), trigger_reoffer_cooldown_turns=4,
    )
    app1 = create_app(cfg, generator=DemoGenerator(), serve_frontend=False)
    chat1 = Chat(TestClient(app1))
    chat1("친구 결혼식 축의금 얼마 해?")
    chat1.api("POST", "/subscriptions/decline")
    sid = chat1.sid

    # 새 앱 인스턴스로 SQLite 세션 복원 후에도 유예 정책 유지 확인
    app2 = create_app(cfg, generator=DemoGenerator(), serve_frontend=False)
    r = TestClient(app2).post("/api/chat", json={"session_id": sid, "daily_mate": "dandi", "message": "결혼식 또 있네"})
    assert r.status_code == 200 and r.json()["turn"]["subscription_offer"] is None

    # 구 세션 JSON(trigger_cooldown_until 없음, declined_kinds 만 존재) 하위 호환 확인
    legacy = {
        "id": "legacy-1", "daily_mate": "dandi", "active_character": "dandi",
        "turns_used": 3, "declined_kinds": ["event_reminder"],
    }
    restored = SessionState.from_dict(legacy)
    assert restored.trigger_suppressed("event_reminder") is True
    assert restored.trigger_suppressed("fx_target") is False
    # SQLite 저장·복원 왕복 검증
    store = SqliteSessionStore(db_path)
    store.save(restored)
    reloaded = store.get("legacy-1")
    assert reloaded is not None and reloaded.trigger_suppressed("event_reminder") is True
    store.close()


def test_savings_maturity_templates_are_neutral():
    kinds, replies = load_catalog()
    sm = kinds["savings_maturity"]
    all_texts = list(sm.offer.values()) + list(sm.push.values()) + [sm.reveal]
    for bad in ("안 깨길 잘했지", "끝까지 버텼다", "안 깨고 버티면", "지킨 거야"):
        assert all(bad not in t for t in all_texts), f"비중립 표현 잔존: {bad}"
    assert "지금까지 쌓인 이자와 만기 수령액" in sm.push["woody"]
    assert all("다시 알려" not in t and "다시 찔러" not in t for t in replies["later"].values())
