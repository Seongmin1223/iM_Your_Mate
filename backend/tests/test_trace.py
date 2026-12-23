"""개발자 모드 AI 처리 과정 시각화(trace) 및 실제 토큰 사용량 추출 테스트."""
from __future__ import annotations

from fastapi.testclient import TestClient

from app.config import Settings
from app.llm.base import extract_usage
from app.llm.demo import DemoGenerator
from app.main import create_app
from app.schemas import BridgeLine, Domain, MateTurn


class _FakeLiveGenerator:
    is_live = True
    mode = "fake-live:test-model"

    def __init__(self, usage: tuple[int, int] | None) -> None:
        self._usage = usage
        self.last_usage: tuple[int, int] | None = None

    async def classify(self, text: str, context: str = "") -> tuple[Domain, float]:
        self.last_usage = self._usage
        return Domain.CREDIT, 0.92

    async def generate_bridge(self, frm, to, user_text: str) -> BridgeLine:
        self.last_usage = self._usage
        return BridgeLine(action_narration="안내함", bubble="넘겨줄게!", sticker_id=frm.default_sticker)

    async def generate_turn(self, ctx) -> MateTurn:
        self.last_usage = self._usage
        return MateTurn(
            action_narration="",
            sticker_id=ctx.character.default_sticker,
            reply_bubbles=["전세대출 절차 안내해 줄게."],
            suggested_replies=["다음 단계 보기"],
        )


def test_extract_usage_openai_gemini_and_missing():
    assert extract_usage({"usage": {"prompt_tokens": 120, "completion_tokens": 45}}) == (120, 45)
    assert extract_usage({"usageMetadata": {"promptTokenCount": 90, "candidatesTokenCount": 30}}) == (90, 30)
    assert extract_usage({}) is None
    assert extract_usage({"usage": {"prompt_tokens": True, "completion_tokens": 10}}) is None


def test_trace_disabled_by_default():
    app = create_app(settings=Settings(llm_provider="demo", session_backend="memory"), generator=DemoGenerator())
    client = TestClient(app)
    res = client.post("/api/chat", json={"daily_mate": "dandi", "message": "안녕"}).json()
    assert res["trace"] is None


def test_trace_masks_pii_and_reports_unmeasurable_tokens_on_demo():
    raw_phone = "010-1234-5678"
    app = create_app(settings=Settings(llm_provider="demo", session_backend="memory"), generator=DemoGenerator())
    client = TestClient(app)
    res = client.post("/api/chat", json={
        "daily_mate": "dandi",
        "message": f"전세대출 궁금해 내 번호는 {raw_phone}",
        "debug": True,
    }).json()
    tr = res["trace"]
    assert tr is not None
    assert raw_phone not in str(tr)
    assert "[전화번호]" in tr["masked_input"]
    assert tr["pii_detected"]
    assert tr["llm_calls"] == 0
    assert tr["input_tokens"] is None and tr["output_tokens"] is None
    assert tr["latency_ms"] >= 0
    assert tr["knowledge_cards"]


def test_trace_counts_real_llm_calls_and_sums_real_usage():
    gen = _FakeLiveGenerator(usage=(100, 40))
    app = create_app(settings=Settings(llm_provider="demo", session_backend="memory", classify_mode="always"),
                     generator=gen)
    client = TestClient(app)
    res = client.post("/api/chat", json={
        "daily_mate": "dandi",
        "message": "전세대출 알아보고 있어",
        "debug": True,
    }).json()
    tr = res["trace"]
    assert tr is not None
    # classify 1회 + generate_turn 1회 = 2회
    assert tr["llm_calls"] == 2
    assert tr["input_tokens"] == 200
    assert tr["output_tokens"] == 80
    assert tr["engine"] == "fake-live:test-model"
    assert "system_prompt" not in tr and "api_key" not in str(tr)
