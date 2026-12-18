"""Gemini REST 클라이언트. responseSchema 로 구조화 출력을 강제한다.

SDK 대신 REST 를 직접 쓰는 이유: 의존성을 줄이고, 요청 형태를 코드에서 그대로 확인하기 위해서.
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from typing import Any

import httpx

from ..characters.registry import Character
from ..orchestration.prompts import CLASSIFY_PROMPT, build_bridge_prompt, build_history, build_system_prompt
from ..schemas import BridgeLine, Domain, MateTurn
from ..tools import load_tools
from ..schemas import SPECIALIST_DOMAINS
from .base import TurnContext

log = logging.getLogger("app.llm")

API_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"


def turn_schema(stickers: list[str]) -> dict[str, Any]:
    return {
        "type": "OBJECT",
        "properties": {
            "action_narration": {"type": "STRING"},
            "sticker_id": {"type": "STRING", "enum": stickers},
            "reply_bubbles": {"type": "ARRAY", "items": {"type": "STRING"}, "minItems": 1, "maxItems": 2},
            "suggested_replies": {"type": "ARRAY", "items": {"type": "STRING"}, "maxItems": 3},
            "tool_call": {
                "type": "OBJECT",
                "properties": {
                    "name": {"type": "STRING", "enum": ["none", *load_tools().llm_tool_ids()]},
                    "summary": {"type": "STRING"},
                },
                "required": ["name"],
            },
            "checklist_add": {"type": "STRING", "nullable": True},
            "chemi_delta": {"type": "INTEGER"},
            "handoff_cta": {"type": "STRING", "enum": ["none", *load_tools().links]},
        },
        "required": ["action_narration", "sticker_id", "reply_bubbles", "suggested_replies",
                     "chemi_delta", "handoff_cta"],
        "propertyOrdering": ["action_narration", "sticker_id", "reply_bubbles", "suggested_replies",
                             "tool_call", "checklist_add", "chemi_delta", "handoff_cta"],
    }


def bridge_schema(stickers: list[str]) -> dict[str, Any]:
    return {
        "type": "OBJECT",
        "properties": {
            "action_narration": {"type": "STRING"},
            "bubble": {"type": "STRING"},
            "sticker_id": {"type": "STRING", "enum": stickers},
        },
        "required": ["action_narration", "bubble", "sticker_id"],
    }


CLASSIFY_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "domain": {"type": "STRING", "enum": [d.value for d in Domain]},
        "confidence": {"type": "NUMBER"},
    },
    "required": ["domain", "confidence"],
}


class GeminiError(RuntimeError):
    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


# 잠깐 기다리면 풀리는 오류 (붐빔·일시 장애·분당 한도). 시간 초과는 재시도하면 대기만 두 배라 제외
RETRYABLE = {429, 500, 502, 503, 504}
RETRY_DELAY_SEC = 1.0


def is_gemini3(model: str) -> bool:
    return model.startswith("gemini-3")


def thinking_for(ctx: TurnContext) -> str:
    """가벼운 일상 대화는 빠르게(minimal), 전문 상담·제안·전환처럼 따져볼 게 있을 때만 low."""
    if ctx.situation != "chat" or ctx.handoff_from or ctx.mode == "specialist":
        return "low"
    if ctx.route.domain in SPECIALIST_DOMAINS or ctx.route.risk_tags:
        return "low"
    return "minimal"


class GeminiGenerator:
    is_live = True

    def __init__(self, api_key: str, model: str, timeout: float = 25.0,
                 client: httpx.AsyncClient | None = None, classify_model: str | None = None) -> None:
        if not api_key:
            raise ValueError("GEMINI_API_KEY 가 비어 있음")
        self.api_key = api_key
        self.model = model
        self.classify_model = classify_model or model
        self.mode = f"gemini:{model}"
        self._client = client or httpx.AsyncClient(timeout=timeout)

    async def _call(self, system: str, contents: list[dict], schema: dict, temperature: float,
                    max_tokens: int = 2048, model: str | None = None, thinking: str = "low") -> dict:
        model = model or self.model
        config: dict[str, Any] = {
            "maxOutputTokens": max_tokens,
            "responseMimeType": "application/json",
            "responseSchema": schema,
        }
        if is_gemini3(model):
            # Gemini 3.x: temperature 등은 기본값 유지가 공식 권고. 대신 사고 수준으로 지연·품질을 조절한다.
            # 사고 토큰도 출력 한도를 쓰므로 max_tokens 를 넉넉히 둔다.
            config["thinkingConfig"] = {"thinkingLevel": thinking}
        else:
            config["temperature"] = temperature
        payload = {
            "system_instruction": {"parts": [{"text": system}]},
            "contents": contents,
            "generationConfig": config,
        }
        for attempt in range(2):
            started = time.perf_counter()
            resp = await self._client.post(
                API_URL.format(model=model),
                headers={"x-goog-api-key": self.api_key, "Content-Type": "application/json"},
                json=payload,
            )
            log.info("gemini %s thinking=%s → HTTP %s, %.1fs%s", model, thinking if is_gemini3(model) else "-",
                     resp.status_code, time.perf_counter() - started, " (재시도)" if attempt else "")
            if resp.status_code in RETRYABLE and attempt == 0:
                await asyncio.sleep(RETRY_DELAY_SEC)
                continue
            break
        if resp.status_code != 200:
            raise GeminiError(f"HTTP {resp.status_code}: {resp.text[:200]}", status=resp.status_code)
        data = resp.json()
        try:
            cand = data["candidates"][0]
            # 사고 요약(thought) 파트는 빼고 실제 답 텍스트만 모은다
            text = "".join(p.get("text", "") for p in cand["content"]["parts"] if not p.get("thought"))
            return json.loads(text)
        except (KeyError, IndexError, json.JSONDecodeError) as e:
            reason = data.get("candidates", [{}])[0].get("finishReason", "?") if isinstance(data, dict) else "?"
            raise GeminiError(f"응답 파싱 실패 (finishReason={reason}): {str(data)[:200]}") from e

    async def generate_turn(self, ctx: TurnContext) -> MateTurn:
        c = ctx.character
        raw = await self._call(build_system_prompt(ctx), build_history(ctx),
                               turn_schema(list(c.stickers)), c.temperature, thinking=thinking_for(ctx))
        tc = raw.get("tool_call")
        if not tc or tc.get("name") not in load_tools().llm_tool_ids():
            raw["tool_call"] = None   # 없음·모르는 이름은 버튼 없이
        if raw.get("handoff_cta") not in load_tools().links:
            raw["handoff_cta"] = "none"
        raw["reply_bubbles"] = [b for b in raw.get("reply_bubbles", []) if b.strip()][:2] or ["..."]
        raw["suggested_replies"] = raw.get("suggested_replies", [])[:3]
        raw["chemi_delta"] = max(-2, min(3, int(raw.get("chemi_delta", 0))))
        return MateTurn.model_validate(raw)

    async def generate_bridge(self, frm: Character, to: Character, user_text: str) -> BridgeLine:
        raw = await self._call(
            build_bridge_prompt(frm, to, user_text),
            [{"role": "user", "parts": [{"text": user_text}]}],
            bridge_schema(list(frm.stickers)), frm.temperature + 0.2, max_tokens=1024,
        )
        return BridgeLine.model_validate(raw)

    async def classify(self, text: str, context: str = "") -> tuple[Domain, float] | None:
        prompt = f"[직전 대화]\n{context}\n\n[이번 발화]\n{text}" if context else text
        raw = await self._call(CLASSIFY_PROMPT, [{"role": "user", "parts": [{"text": prompt}]}],
                               CLASSIFY_SCHEMA, 0.0, max_tokens=512, model=self.classify_model,
                               thinking="minimal")
        return Domain(raw["domain"]), max(0.0, min(1.0, float(raw["confidence"])))
