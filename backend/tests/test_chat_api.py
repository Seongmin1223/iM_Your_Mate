import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app.characters.registry import josa, load_registry
from app.config import Settings
from app.llm.base import TurnContext
from app.llm.demo import DemoGenerator
from app.llm.gemini import GeminiGenerator
from app.main import create_app, typing_ms
from app.schemas import Domain, RouteDecision

FAST = dict(llm_provider="demo", typing_min_ms=0, typing_ms_per_char=0, typing_max_ms=0,
            session_backend="memory")


@pytest.fixture
def client():
    return TestClient(create_app(Settings(**FAST), generator=DemoGenerator(), serve_frontend=False))


class Chat:
    def __init__(self, client, daily_mate="woody"):
        self.c, self.sid, self.daily = client, None, daily_mate

    def __call__(self, message="", **kw):
        r = self.c.post("/api/chat", json={"message": message, "session_id": self.sid,
                                           "daily_mate": self.daily, **kw})
        assert r.status_code == 200, r.text
        body = r.json()
        self.sid = body["session_id"]
        return body


# ---------- 설정 ----------

def test_josa():
    assert josa("iM꺽정", "이가") == "iM꺽정이"
    assert josa("단디 선배", "이랑") == "단디 선배랑"
    assert josa("iM꺽정", "이랑") == "iM꺽정이랑"


def test_areas_follow_role_plan():
    reg = load_registry()
    assert reg.owner_of(Domain.CREDIT) == "ttokdi"      # A
    assert reg.owner_of(Domain.SPENDING) == "dandi"     # B
    assert reg.owner_of(Domain.ASSET) == "woody"        # C
    assert reg.owner_of(Domain.SECURITY) == "kkeokjeong"  # D
    assert reg.owner_of(Domain.SMALLTALK) is None and reg.owner_of(Domain.DAILY_MONEY) is None


# ---------- 일상 메이트 ----------

def test_any_character_can_be_daily_mate(client):
    for cid in ("dandi", "ttokdi", "woody", "kkeokjeong"):
        body = Chat(client, cid)("오늘 야근 힘들어")
        assert body["active_character"] == cid and body["mode"] == "daily"
        assert body["turn"]["tool_call"] is None and body["offer"] is None


def test_daily_money_handled_by_daily_mate_with_tool(client):
    body = Chat(client, "dandi")("분기 1번 보는 친구 축의금 얼마가 적당해?")
    assert body["active_character"] == "dandi" and body["offer"] is None
    assert body["turn"]["tool_call"]["name"] == "quick_transfer"
    assert body["turn"]["tool_call"]["requires_confirmation"] is True


# ---------- opt-in 제안 ----------

def test_specialist_topic_offers_instead_of_switching(client):
    body = Chat(client, "kkeokjeong")("자취방 만기인데 이사 갈까?")
    assert body["active_character"] == "kkeokjeong" and body["handoff"] is None
    assert body["offer"]["to_character"] == "ttokdi" and body["offer"]["area"] == "A"
    assert body["offer"]["label"] == "똑디 선배랑 같이 보기"


def test_accept_offer_switches_with_bridge_and_answers_original_question(client):
    chat = Chat(client, "kkeokjeong")
    chat("다음 달 오사카 3박 4일 얼마 들까?")
    body = chat(accept_offer=True)
    h = body["handoff"]
    assert (h["from_character"], h["to_character"], h["reason"]) == ("kkeokjeong", "dandi", "accepted")
    assert h["bridge"]["sticker_id"].startswith("kkeokjeong_")     # 나가는 쪽 말투·스티커
    assert body["mode"] == "specialist" and body["active_character"] == "dandi"
    assert len(body["turn"]["reply_bubbles"]) == 2                  # 받는 쪽 인사 + 본론
    assert "DCC" in body["turn"]["reply_bubbles"][1]                # 제안 당시 질문(여행)에 답함


def test_decline_stops_reoffering_same_area(client):
    chat = Chat(client, "woody")
    assert chat("자취방 만기인데 이사 갈까?")["offer"]
    body = chat(decline_offer=True)
    assert body["offer"] is None and any("재권유 안 함" in n for n in body["guardrail_notes"])
    again = chat("신용점수 괜찮나?")
    assert again["offer"] is None and again["active_character"] == "woody"
    # 다른 영역은 여전히 제안 가능
    assert chat("자취방 계약서 괜찮나?")["offer"]["area"] == "D"


def test_ignoring_offer_counts_as_decline(client):
    chat = Chat(client, "woody")
    chat("카드값이 왜 이래?")
    body = chat("아 몰라 오늘 날씨 좋다")
    assert any("넘김" in n for n in body["guardrail_notes"])
    assert chat("카드값 또 많이 나왔네")["offer"] is None


def test_imminent_signal_is_urgent_even_if_suppressed(client):
    chat = Chat(client, "dandi")
    chat("자취방 계약서 괜찮나?")
    chat(decline_offer=True)
    body = chat("이 택배 링크 눌러도 돼?")
    assert body["offer"]["urgent"] is True and body["offer"]["to_character"] == "kkeokjeong"


def test_smalltalk_in_specialist_mode_stays(client):
    chat = Chat(client, "woody")
    chat(target_character="ttokdi")
    body = chat("고마워!")
    assert body["active_character"] == "ttokdi" and body["handoff"] is None and body["offer"] is None


# ---------- 모아보기·바톤터치 ----------

def test_lounge_direct_entry_greets_with_quick_tasks(client):
    body = Chat(client, "woody")(target_character="ttokdi")
    assert body["handoff"]["reason"] == "direct" and body["mode"] == "specialist"
    assert body["turn"]["suggested_replies"][0] == load_registry()["ttokdi"].quick_tasks[0]
    assert body["turn"]["handoff_cta"] == "none"


def test_baton_touch_a_to_d_and_back(client):
    chat = Chat(client, "woody")
    chat(target_character="ttokdi")
    offered = chat("전세대출 받으려는데 집주인이 계약서 사인해도 되냐고 재촉해")
    assert offered["offer"]["to_character"] == "kkeokjeong" and offered["offer"]["urgent"]
    at_d = chat(accept_offer=True)
    assert at_d["active_character"] == "kkeokjeong" and at_d["return_to"] == "ttokdi"
    back = chat(target_character="ttokdi")
    assert back["handoff"]["reason"] == "return" and back["return_to"] is None
    assert "마저" in back["handoff"]["bridge"]["bubble"]
    assert back["turn"]["handoff_cta"] == "oneshot"


def test_back_to_daily_chat(client):
    chat = Chat(client, "dandi")
    chat(target_character="kkeokjeong")
    body = chat(target_character="dandi")
    assert body["mode"] == "daily" and body["handoff"]["reason"] == "daily"
    assert body["handoff"]["bridge"] is None


def test_fraud_damage_forces_d_without_offer(client):
    body = Chat(client, "dandi")("택배 문자 링크 눌렀어")
    assert body["active_character"] == "kkeokjeong" and body["handoff"]["reason"] == "risk"
    assert body["turn"]["handoff_cta"] == "report_112"


# ---------- 보안·한도 ----------

def test_pii_never_stored_or_echoed(client):
    chat = Chat(client)
    body = chat("내 계좌 110-123-456789 잔액 확인해줘")
    assert "456789" not in json.dumps(body, ensure_ascii=False)
    assert "pii:account" in body["route"]["risk_tags"]


def test_request_needs_content(client):
    assert client.post("/api/chat", json={"message": ""}).status_code == 422


def test_quota_blocks_then_share_unlocks():
    app = create_app(Settings(**FAST, quota_enabled=True, quota_daily_tokens=10, quota_share_tokens=20),
                     generator=DemoGenerator(), serve_frontend=False)
    c = TestClient(app)
    chat = Chat(c)
    first = chat("안녕")
    assert first["token_cost"] == 10 and first["quota_left"] == 0 and first["quota_limit"] == 10
    assert c.post("/api/chat", json={"message": "또 안녕", "session_id": chat.sid}).status_code == 429
    assert c.post(f"/api/sessions/{chat.sid}/share").json()["quota_left"] == 20
    assert chat("또 안녕")["quota_left"] == 10


# ---------- 입력 중(...) 스트림 ----------

def _events(raw: str) -> list[tuple[str, dict]]:
    out = []
    for block in raw.strip().split("\n\n"):
        lines = dict(line.split(": ", 1) for line in block.split("\n"))
        out.append((lines["event"], json.loads(lines["data"])))
    return out


def test_stream_typing_order_on_handoff(client):
    with client.stream("POST", "/api/chat/stream",
                       json={"message": "택배 문자 링크 눌렀어", "daily_mate": "woody"}) as r:
        events = _events(r.read().decode())
    names = [e for e, _ in events]
    assert names == ["session", "typing", "bridge", "typing", "turn", "done"]
    assert events[1][1]["character"] == "woody"          # 나가는 메이트가 먼저 입력 중
    assert events[3][1]["character"] == "kkeokjeong"     # 받는 메이트가 이어서 입력 중
    assert events[4][1]["active_character"] == "kkeokjeong"


def test_stream_plain_turn(client):
    with client.stream("POST", "/api/chat/stream", json={"message": "오늘 야근 힘들어"}) as r:
        names = [e for e, _ in _events(r.read().decode())]
    assert names == ["session", "typing", "turn", "done"]


def test_typing_duration_bounds():
    s = Settings()
    assert typing_ms("짧", s) == s.typing_min_ms
    assert typing_ms("길" * 1000, s) == s.typing_max_ms


# ---------- Gemini 요청 형태 (네트워크 없이 MockTransport) ----------

@pytest.mark.anyio
async def test_gemini_request_uses_structured_output():
    seen = {}

    def handler(req: httpx.Request) -> httpx.Response:
        seen["url"] = str(req.url)
        seen["key"] = req.headers.get("x-goog-api-key")
        seen["body"] = json.loads(req.content)
        out = {"action_narration": "캐리어를 끌며", "sticker_id": "dandi_alert",
               "reply_bubbles": ["DCC 꺼!"], "suggested_replies": ["다음"],
               "tool_call": {"name": "none"}, "checklist_add": None, "chemi_delta": 1, "handoff_cta": "none"}
        parts = [{"text": "(생각 요약)", "thought": True}, {"text": json.dumps(out)}]
        return httpx.Response(200, json={"candidates": [{"content": {"parts": parts}}]})

    gen = GeminiGenerator("test-key", "gemini-3.5-flash",
                          client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    reg = load_registry()
    ctx = TurnContext(character=reg["dandi"], user_text="오사카 환전", history=[],
                      route=RouteDecision(domain=Domain.SPENDING, confidence=1.0),
                      names={c.id: c.name for c in reg.all()}, mode="specialist")
    turn = await gen.generate_turn(ctx)

    assert "gemini-3.5-flash:generateContent" in seen["url"]
    assert seen["key"] == "test-key" and "key=" not in seen["url"]   # 키는 URL 이 아니라 헤더로
    cfg = seen["body"]["generationConfig"]
    assert cfg["responseMimeType"] == "application/json"
    assert cfg["thinkingConfig"] == {"thinkingLevel": "low"} and "temperature" not in cfg   # 3.x 권고
    assert set(cfg["responseSchema"]["properties"]["sticker_id"]["enum"]) == set(reg["dandi"].unlocked_stickers(0))
    assert "quick_transfer" in cfg["responseSchema"]["properties"]["tool_call"]["properties"]["name"]["enum"]
    assert "전문 역할" in seen["body"]["system_instruction"]["parts"][0]["text"]
    assert turn.sticker_id == "dandi_alert" and turn.tool_call is None


@pytest.fixture
def anyio_backend():
    return "asyncio"


def test_fraud_report_after_declining_security_still_goes_to_d(client):
    # 화면에서 나온 버그: D 제안을 넘긴 뒤 '사기를 당했어'에 엉뚱한 일반 답이 나옴
    chat = Chat(client, "dandi")
    chat("자취방 계약서 괜찮나?")
    chat("다른 얘기 할래")                      # 제안 무시 → D 쉬는 중
    body = chat("사기를 당했어")
    assert body["active_character"] == "kkeokjeong" and body["handoff"]["reason"] == "risk"
    assert body["turn"]["handoff_cta"] == "report_112"


def test_fraud_question_reoffers_urgently_even_if_paused(client):
    chat = Chat(client, "woody")
    chat("자취방 계약서 괜찮나?")
    chat(decline_offer=True)
    body = chat("이 문자 사기야?")
    assert body["offer"]["to_character"] == "kkeokjeong" and body["offer"]["urgent"] is True


def test_neutral_smalltalk_does_not_assume_tired(client):
    body = Chat(client, "dandi")("다른 얘기 할래")
    assert "고생" not in body["turn"]["reply_bubbles"][0]


# ---------- 일상 메이트 변경 ----------

def test_change_daily_mate_in_daily_mode(client):
    chat = Chat(client, "woody")
    chat("오늘 야근 힘들어")
    body = chat(change_daily_mate="dandi")
    h = body["handoff"]
    assert (h["from_character"], h["to_character"], h["reason"]) == ("woody", "dandi", "mate_change")
    assert "단디 선배가" in h["bridge"]["bubble"]                 # 우디가 자기 말투로 인수인계
    assert body["daily_mate"] == "dandi" and body["active_character"] == "dandi" and body["mode"] == "daily"
    assert "골라줘서" in body["turn"]["reply_bubbles"][0]         # 새 메이트 첫 인사
    # 이후 일상 대화는 새 메이트가 받는다
    assert chat("오늘 날씨 좋다")["active_character"] == "dandi"


def test_change_daily_mate_without_any_talk_just_greets(client):
    # 아무 말도 안 한 상태(첫 화면·새 대화 직후)에서 메이트를 바꾸면 인수인계 없이 새 메이트 인사만
    chat = Chat(client, "woody")
    body = chat(change_daily_mate="dandi")
    assert body["handoff"]["bridge"] is None
    assert body["daily_mate"] == "dandi" and "골라줘서" in body["turn"]["reply_bubbles"][0]
    assert "우디" not in " ".join(body["turn"]["reply_bubbles"])

    # 대화 후 '새 대화'(구분선)를 누른 뒤에도 마찬가지
    chat("오늘 야근 힘들어")
    client.post(f"/api/sessions/{chat.sid}/reset-context")
    assert chat(change_daily_mate="kkeokjeong")["handoff"]["bridge"] is None


def test_change_daily_mate_from_specialist_returns_to_daily(client):
    chat = Chat(client, "woody")
    chat(target_character="ttokdi")
    chat("전세대출 받으려는데 집주인이 계약서 사인해도 되냐고 재촉해")
    chat(accept_offer=True)                                     # ttokdi → kkeokjeong (복귀 스택 쌓임)
    body = chat(change_daily_mate="dandi")
    assert body["mode"] == "daily" and body["active_character"] == "dandi" and body["return_to"] is None
    assert body["handoff"]["from_character"] == "kkeokjeong"
    view = client.get(f"/api/sessions/{chat.sid}").json()
    assert view["daily_mate"] == "dandi" and view["return_stack"] == []


def test_change_to_current_specialist_skips_bridge(client):
    chat = Chat(client, "woody")
    chat(target_character="dandi")
    body = chat(change_daily_mate="dandi")
    assert body["handoff"]["bridge"] is None and body["mode"] == "daily" and body["daily_mate"] == "dandi"


def test_back_to_daily_goes_to_new_mate(client):
    chat = Chat(client, "woody")
    chat(change_daily_mate="kkeokjeong")
    chat(target_character="ttokdi")
    body = chat(target_character="kkeokjeong")
    assert body["mode"] == "daily" and body["active_character"] == "kkeokjeong"


def test_mate_change_does_not_count_as_ignoring_offer(client):
    chat = Chat(client, "woody")
    chat("카드값이 왜 이래?")
    body = chat(change_daily_mate="kkeokjeong")
    assert not any("재권유" in n for n in body["guardrail_notes"])


# ---------- 전문 상담 종료 → 일상 메이트 복귀 ----------

def _into_d(client, daily="woody"):
    chat = Chat(client, daily)
    chat(target_character="kkeokjeong")
    chat("자취방 계약서 괜찮나?")
    return chat


def test_return_phrase_goes_back_to_daily_mate(client):
    # 화면에서 나온 버그: '일상 대화로 돌아갈래' 칩을 눌러도 iM꺽정이 계속 답함
    chat = _into_d(client)
    body = chat("일상 대화로 돌아갈래")
    assert body["mode"] == "daily" and body["active_character"] == "woody"
    assert body["handoff"]["reason"] == "daily" and body["handoff"]["bridge"]["sticker_id"].startswith("kkeokjeong_")
    assert "다시 왔네" in body["turn"]["reply_bubbles"][0]          # 우디의 복귀 환영 인사


def test_daily_money_topic_in_specialist_returns_to_daily(client):
    # 화면에서 나온 버그: '이체를 할 예정이야'에 iM꺽정이 '고맙긴!'으로 답함
    chat = _into_d(client)
    body = chat("이체를 할 예정이야")
    assert body["mode"] == "daily" and body["active_character"] == "woody"
    assert body["turn"]["tool_call"]["name"] == "quick_transfer"
    assert len(body["turn"]["reply_bubbles"]) == 2              # 복귀 인사 + 이체 안내


def test_offtopic_smalltalk_in_specialist_returns_to_daily(client):
    chat = _into_d(client, daily="dandi")
    body = chat("오늘 날씨 좋다")
    assert body["mode"] == "daily" and body["active_character"] == "dandi"


def test_thanks_in_specialist_stays_with_chip(client):
    chat = _into_d(client)
    body = chat("고마워!")
    assert body["mode"] == "specialist" and body["active_character"] == "kkeokjeong"
    assert "일상 대화로 돌아갈래" in body["turn"]["suggested_replies"]


def test_term_question_in_specialist_stays(client):
    chat = _into_d(client)
    assert chat("대항력이 뭐야?")["active_character"] == "kkeokjeong"


def test_direct_character_summon_switches_to_named_mate(client):
    # 화면에서 나온 버그: 똑디 선배(A) 대화 중 '우디 불러줘' 했을 때 단디(일상)가 아니라 우디(C)로 바로 바톤터치
    chat = Chat(client, "dandi")
    chat(target_character="ttokdi")
    body = chat("우디 불러줘")
    assert body["mode"] == "specialist" and body["active_character"] == "woody"
    assert body["handoff"] is not None
    assert (body["handoff"]["from_character"], body["handoff"]["to_character"]) == ("ttokdi", "woody")
    assert body["return_to"] == "ttokdi"

    # 이미 우디랑 얘기 중 '우디야'라고 불러도 일상 메이트로 튕기지 않고 유지
    stay = chat("우디야")
    assert stay["active_character"] == "woody"

    # 일상 메이트('단디 불러줘')를 직접 부르면 일상 대화창으로 복귀
    back = chat("단디 불러줘")
    assert back["mode"] == "daily" and back["active_character"] == "dandi"

    # 역할 질문('그거 우디 담당아니야?')은 소환 요청이 아니므로 단디가 그대로 유지되며 설명함
    ask = chat("그거 우디 담당아니야?")
    assert ask["active_character"] == "dandi"
    assert ask["handoff"] is None


def test_system_prompt_includes_all_four_teammates():
    from app.characters.registry import load_registry
    from app.llm.base import TurnContext
    from app.orchestration.prompts import build_system_prompt
    from app.schemas import RouteDecision

    reg = load_registry()
    prompt = build_system_prompt(TurnContext(
        character=reg["dandi"], user_text="우디 누구야?", history=[],
        route=RouteDecision(domain=Domain.SMALLTALK, confidence=0.9),
        names={c.id: c.name for c in reg.all()}, mode="daily",
    ))
    for mate in ("똑디 선배", "단디 선배", "우디", "iM꺽정"):
        assert mate in prompt
