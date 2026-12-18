"""실제 LLM 연결 모드의 라우팅: 매 턴 LLM 판단 + 룰은 안전장치."""
import pytest

from tests.helpers import card, kinds, link
from app.gateway.router import route, rule_route
from app.schemas import Domain

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


def fake(domain, conf=0.9, calls=None):
    async def classify(text, context=""):
        if calls is not None:
            calls.append((text, context))
        return domain, conf
    return classify


async def test_llm_decides_even_without_keywords():
    # 룰은 키워드가 없어 잡담으로 보지만, LLM 이 맥락으로 B 영역이라 판단
    d = await route("이번달 너무 많이 긁었나봐", classifier=fake(Domain.SPENDING, 0.8))
    assert d.domain == Domain.SPENDING and d.source == "llm"


async def test_llm_overrides_wrong_keyword_guess():
    assert rule_route("카드값 빠져나갔어").domain == Domain.SPENDING
    d = await route("카드값 빠져나갔어", classifier=fake(Domain.DAILY_MONEY, 0.7))
    assert d.domain == Domain.DAILY_MONEY


async def test_rule_safety_wins_over_llm():
    calls = []
    d = await route("택배 문자 링크 눌렀어", classifier=fake(Domain.SMALLTALK, 0.9, calls))
    assert d.domain == Domain.SECURITY and "fraud_damage" in d.risk_tags
    assert calls == []                      # 위험 신호면 LLM 을 부르지도 않음


async def test_llm_failure_falls_back_to_rule():
    async def broken(text, context=""):
        raise TimeoutError
    d = await route("전세대출 한도 얼마나 나와?", classifier=broken)
    assert d.domain == Domain.CREDIT and d.source == "rule"


async def test_context_is_passed_to_classifier():
    calls = []
    await route("응 그거", classifier=fake(Domain.SMALLTALK, calls=calls), context="우디: 적금 만기 얘기할까?")
    assert calls == [("응 그거", "우디: 적금 만기 얘기할까?")]


async def test_fallback_mode_skips_llm_when_rule_is_confident():
    calls = []
    d = await route("전세대출 한도 얼마나 나와?", classifier=fake(Domain.SMALLTALK, calls=calls), mode="fallback")
    assert d.domain == Domain.CREDIT and calls == []


async def test_fraud_signal_kept_when_llm_agrees_security():
    d = await route("이 문자 사기인지 봐줘", classifier=fake(Domain.SECURITY, 0.9))
    assert "fraud_signal" in d.risk_tags


@pytest.mark.parametrize("text", ["사기 당햇어", "링크 눌럿어", "문자 보고 돈 보냇어", "피씽 당한거 같아"])
def test_common_typos_still_detect_damage(text):
    d = rule_route(text)
    assert d.domain == Domain.SECURITY and "fraud_damage" in d.risk_tags


def test_imminent_typo():
    assert "imminent" in rule_route("가계약금 보내도 되?").risk_tags


# ---------- 오케스트레이터: 실연결 모드 동작 ----------

from fastapi.testclient import TestClient  # noqa: E402

from app.config import Settings  # noqa: E402
from app.llm.demo import DemoGenerator  # noqa: E402
from app.main import create_app  # noqa: E402
from app.schemas import BridgeLine  # noqa: E402


class FakeLive(DemoGenerator):
    """네트워크 없이 '실제 LLM 연결' 경로를 타게 하는 가짜 생성기."""
    is_live = True
    mode = "fake-live"

    def __init__(self):
        self.contexts = []

    async def classify(self, text, context=""):
        self.contexts.append(context)
        if "긁었" in text:
            return Domain.SPENDING, 0.85
        return None  # 나머지는 룰 결과 사용

    async def generate_bridge(self, frm, to, user_text):
        return BridgeLine(action_narration="맥락에 맞게", bubble=f"LLM이 만든 전환 대사 → {to.name}",
                          sticker_id=frm.default_sticker)


def test_live_mode_uses_llm_routing_and_llm_bridge():
    gen = FakeLive()
    app = create_app(Settings(llm_provider="demo", session_backend="memory", typing_min_ms=0,
                              typing_ms_per_char=0, typing_max_ms=0), generator=gen, serve_frontend=False)
    c = TestClient(app)

    def post(**b):
        r = c.post("/api/chat", json={"daily_mate": "woody", **b})
        assert r.status_code == 200, r.text
        return r.json()

    first = post(message="요즘 너무 많이 긁었어")          # 키워드 없음 → LLM 이 B 로 판단
    assert first["route"]["source"] == "llm" and card(first, "offer")["to_character"] == "dandi"
    sid = first["session_id"]

    accepted = post(session_id=sid, accept_offer=True)
    assert accepted["handoff"]["bridge"]["bubble"].startswith("LLM이 만든 전환 대사")   # auto → llm

    back = post(session_id=sid, message="일상 대화로 돌아갈래")
    assert "LLM이 만든" not in back["handoff"]["bridge"]["bubble"]                  # 복귀는 템플릿
    assert gen.contexts[-1].splitlines()[-1].startswith("단디 선배: ")              # 직전 대화가 화자 이름과 함께 전달됨


# ---------- 일시 오류 재시도 / 실패 시 캐릭터 말투로 재전송 요청 ----------

import json as _json  # noqa: E402

import httpx  # noqa: E402

from app.characters.registry import load_registry  # noqa: E402
from app.llm import gemini as gemini_mod  # noqa: E402
from app.llm.base import TurnContext  # noqa: E402
from app.llm.gemini import GeminiError, GeminiGenerator  # noqa: E402
from app.schemas import RouteDecision  # noqa: E402


async def test_gemini_retries_once_on_503(monkeypatch):
    monkeypatch.setattr(gemini_mod, "RETRY_DELAY_SEC", 0)
    statuses = iter([503, 200])

    def handler(req):
        st = next(statuses)
        if st != 200:
            return httpx.Response(st, json={"error": {"code": st, "message": "high demand"}})
        body = {"domain": "smalltalk", "confidence": 0.9}
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": _json.dumps(body)}]}}]})

    gen = GeminiGenerator("k", "gemini-3.5-flash-lite", client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    assert await gen.classify("안녕") == (Domain.SMALLTALK, 0.9)


async def test_gemini_gives_up_after_second_503(monkeypatch):
    monkeypatch.setattr(gemini_mod, "RETRY_DELAY_SEC", 0)
    gen = GeminiGenerator("k", "gemini-3.5-flash-lite", client=httpx.AsyncClient(
        transport=httpx.MockTransport(lambda r: httpx.Response(503, json={}))))
    with pytest.raises(GeminiError) as e:
        await gen.classify("안녕")
    assert e.value.status == 503


class FailingLive(DemoGenerator):
    is_live = True
    mode = "fail-live"

    async def classify(self, text, context=""):
        return None

    async def generate_turn(self, ctx):
        raise GeminiError("HTTP 503: high demand", status=503)


def test_live_failure_asks_to_resend_in_character():
    app = create_app(Settings(llm_provider="demo", session_backend="memory", typing_min_ms=0,
                              typing_ms_per_char=0, typing_max_ms=0), generator=FailingLive(), serve_frontend=False)
    body = TestClient(app).post("/api/chat", json={"daily_mate": "kkeokjeong", "message": "지급정지 신청 완료했어"}).json()
    assert body["engine"].endswith("(fallback)")
    assert "다시" in body["turn"]["reply_bubbles"][0]                 # 엉뚱한 목업 대신 재전송 요청
    assert body["turn"]["suggested_replies"] == ["지급정지 신청 완료했어"]  # 같은 말 다시 보내기 칩
    assert any("503" in n for n in body["guardrail_notes"])
