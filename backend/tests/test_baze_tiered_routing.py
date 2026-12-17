"""BAZE 티어드 라우팅(Tier 1 경량 ↔ Tier 2 고성능 + 자동 폴백) 단위 테스트."""
from __future__ import annotations

import json

import httpx
import pytest

from app.characters.registry import load_registry
from app.config import DEFAULT_BAZE_LIGHT_MODELS, Settings
from app.llm.base import TurnContext
from app.llm.baze import BazeGenerator, DEFAULT_BAZE_MODELS
from app.schemas import Domain, RouteDecision


@pytest.mark.anyio
async def test_baze_default_tier1_uses_same_six_model_chain_and_splits_tier_budget():
    assert DEFAULT_BAZE_LIGHT_MODELS == DEFAULT_BAZE_MODELS
    assert Settings().baze_light_models == DEFAULT_BAZE_MODELS

    seen = []

    def handler(req: httpx.Request) -> httpx.Response:
        body = json.loads(req.content)
        seen.append((body["model"], body.get("reasoning_effort"), body["max_tokens"]))
        turn_payload = {
            "action_narration": "미소 지으며",
            "sticker_id": "dandi_proud" if body["messages"][0]["content"].startswith("[캐릭터] 단디") else "ttokdi_scan",
            "reply_bubbles": ["응답 완료!"],
            "suggested_replies": ["더 알려줘"],
            "tool_call": {"name": "none", "summary": ""},
            "checklist_add": None,
            "memory_note": None,
            "chemi_delta": 1,
            "handoff_cta": "none",
        }
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(turn_payload, ensure_ascii=False)}}]})

    reg = load_registry()
    gen = BazeGenerator(
        "bz-key",
        models=DEFAULT_BAZE_MODELS,
        light_models=DEFAULT_BAZE_LIGHT_MODELS,
        client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
    )
    names = {c.id: c.name for c in reg.all()}

    # 1) 기본 설정에서도 순수 일상 수다는 tier1 경로로 분기하되 동일 6종 체인(1순위 hydrogen) + low/4096 사용
    ctx_light = TurnContext(
        character=reg["dandi"], user_text="오늘 야근 힘들어", history=[],
        route=RouteDecision(domain=Domain.SMALLTALK, confidence=0.95),
        names=names, mode="daily",
    )
    await gen.generate_turn(ctx_light)
    assert gen.last_tier == "tier1" and gen.mode == "baze:gemini-4-hydrogen"

    # 2) 전문 A(대출/DSR) 상담은 tier2 경로 + 8192 토큰 예산
    ctx_heavy = TurnContext(
        character=reg["ttokdi"], user_text="안 쓰는 마통 있는데 DSR 줄어?", history=[],
        route=RouteDecision(domain=Domain.CREDIT, confidence=0.95),
        names=names, mode="specialist",
    )
    await gen.generate_turn(ctx_heavy)
    assert gen.last_tier == "tier2" and gen.mode == "baze:gemini-4-hydrogen"

    assert seen[0] == ("gemini-4-hydrogen", "low", 4096)
    assert seen[1] == ("gemini-4-hydrogen", "low", 8192)


@pytest.mark.anyio
async def test_baze_tiered_routing_splits_light_smalltalk_and_heavy_specialist():
    seen = []

    def handler(req: httpx.Request) -> httpx.Response:
        body = json.loads(req.content)
        seen.append((body["model"], "reasoning_effort" in body, body["max_tokens"]))
        turn_payload = {
            "action_narration": "미소 지으며",
            "sticker_id": "dandi_proud" if body["messages"][0]["content"].startswith("[캐릭터] 단디") else "ttokdi_scan",
            "reply_bubbles": ["응답 완료!"],
            "suggested_replies": ["더 알려줘"],
            "tool_call": {"name": "none", "summary": ""},
            "checklist_add": None,
            "memory_note": None,
            "chemi_delta": 1,
            "handoff_cta": "none",
        }
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(turn_payload, ensure_ascii=False)}}]})

    reg = load_registry()
    gen = BazeGenerator(
        "bz-key",
        models=DEFAULT_BAZE_MODELS,
        light_models=("gemini-3.5-flash-lite", "gpt-5.4-mini"),
        client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
    )
    names = {c.id: c.name for c in reg.all()}

    # 1) 순수 일상 수다 → Tier 1 경량 모델(gemini-3.5-flash-lite), reasoning_effort 미전달
    ctx_light = TurnContext(
        character=reg["dandi"], user_text="오늘 야근 힘들어", history=[],
        route=RouteDecision(domain=Domain.SMALLTALK, confidence=0.95),
        names=names, mode="daily",
    )
    await gen.generate_turn(ctx_light)
    assert gen.last_tier == "tier1" and gen.mode == "baze:gemini-3.5-flash-lite"

    # 2) 전문 A(대출/DSR) 상담 → Tier 2 고성능 모델(gemini-4-hydrogen), reasoning_effort=low + 8192 토큰
    ctx_heavy = TurnContext(
        character=reg["ttokdi"], user_text="안 쓰는 마통 있는데 DSR 줄어?", history=[],
        route=RouteDecision(domain=Domain.CREDIT, confidence=0.95),
        names=names, mode="specialist",
    )
    await gen.generate_turn(ctx_heavy)
    assert gen.last_tier == "tier2" and gen.mode == "baze:gemini-4-hydrogen"

    assert seen[0] == ("gemini-3.5-flash-lite", False, 2048)
    assert seen[1] == ("gemini-4-hydrogen", True, 8192)

    # 3) Tier 1 경량 체인이 전부 503 실패하면 Tier 2 로 자동 폴백되며 reasoning + 출력 한도(4096) 복구
    fb_seen = []

    def fb_handler(req: httpx.Request) -> httpx.Response:
        body = json.loads(req.content)
        fb_seen.append((body["model"], "reasoning_effort" in body, body["max_tokens"]))
        if body["model"] == "gemini-3.5-flash-lite":
            return httpx.Response(503, text="busy")
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"domain":"smalltalk","confidence":0.9}'}}]})

    gen_fb = BazeGenerator(
        "bz-key",
        models=("gemini-4-hydrogen",),
        light_models=("gemini-3.5-flash-lite",),
        client=httpx.AsyncClient(transport=httpx.MockTransport(fb_handler)),
    )
    dom, conf = await gen_fb.classify("안녕")
    assert dom == Domain.SMALLTALK and conf == 0.9
    assert gen_fb.last_model == "gemini-4-hydrogen" and gen_fb.last_tier == "tier2"
    assert fb_seen == [("gemini-3.5-flash-lite", False, 512), ("gemini-4-hydrogen", True, 4096)]
