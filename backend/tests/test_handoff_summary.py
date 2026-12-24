"""전문 상담 인수인계 요약(HandoffOffer reason/context_items 및 수정·제외 전달) 테스트."""
from __future__ import annotations

from fastapi.testclient import TestClient

from app.config import Settings
from app.llm.demo import DemoGenerator
from app.main import create_app
from app.schemas import MateTurn


class _CapturingDemo(DemoGenerator):
    def __init__(self) -> None:
        super().__init__()
        self.last_handoff_summary: str | None = None

    async def generate_turn(self, ctx) -> MateTurn:
        if ctx.handoff_from is not None:
            self.last_handoff_summary = ctx.handoff_summary
        return await super().generate_turn(ctx)


def test_offer_includes_reason_and_separates_ephemeral_income_from_memory():
    app = create_app(settings=Settings(llm_provider="demo", session_backend="memory"), generator=DemoGenerator())
    client = TestClient(app)
    res = client.post("/api/chat", json={
        "daily_mate": "dandi",
        "message": "대구 살고 연봉 4천인데 보증금 2억 전세대출 알아보고 있어",
    }).json()
    sid = res["session_id"]
    offer = res["offer"]
    assert offer is not None
    assert offer["to_character"] == "ttokdi"
    assert offer["reason"]

    by_key = {it["key"]: it for it in offer["context_items"]}
    assert by_key["chat.income"]["ephemeral"] is True
    assert by_key["chat.income"]["source"] == "chat_context"
    assert "4천" in by_key["chat.income"]["value"]
    assert by_key["housing.deposit"]["ephemeral"] is False
    assert by_key["housing.deposit"]["source"] == "memory_note"

    # 소득은 장기 기억 노트에 저장되지 않음
    notes = client.get(f"/api/sessions/{sid}/memory").json()
    assert not any("4천" in n["value"] or "income" in n["key"] for n in notes)


def test_accept_offer_with_edited_handoff_context_masks_pii_and_keeps_income_unsaved():
    gen = _CapturingDemo()
    app = create_app(settings=Settings(llm_provider="demo", session_backend="memory"), generator=gen)
    client = TestClient(app)
    r1 = client.post("/api/chat", json={
        "daily_mate": "dandi",
        "message": "대구 살고 보증금 2억 전세대출 알아보고 있어",
    }).json()
    sid = r1["session_id"]
    assert r1["offer"] is not None

    r2 = client.post("/api/chat", json={
        "session_id": sid,
        "accept_offer": True,
        "handoff_context": ["목표 보증금: 1억 8천만 원", "연 소득: 4천만 원", "연락처: 010-9999-8888"],
    }).json()
    assert r2["active_character"] == "ttokdi"
    assert gen.last_handoff_summary is not None
    assert "1억 8천만 원" in gen.last_handoff_summary
    assert "010-9999-8888" not in gen.last_handoff_summary
    assert "[전화번호]" in gen.last_handoff_summary

    notes = client.get(f"/api/sessions/{sid}/memory").json()
    assert not any("4천" in n["value"] or "010-9999-8888" in str(n) for n in notes)


def test_smalltalk_skips_handoff_offer():
    app = create_app(settings=Settings(llm_provider="demo", session_backend="memory"), generator=DemoGenerator())
    client = TestClient(app)
    res = client.post("/api/chat", json={"daily_mate": "dandi", "message": "오늘 점심 뭐 먹지"}).json()
    assert res["offer"] is None
