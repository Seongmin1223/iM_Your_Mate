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
