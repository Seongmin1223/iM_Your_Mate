"""Gemini REST 클라이언트. responseSchema 로 구조화 출력을 강제한다.

SDK 대신 REST 를 직접 쓰는 이유: 의존성을 줄이고, 요청 형태를 코드에서 그대로 확인하기 위해서.
"""
from __future__ import annotations

import json
from typing import Any, get_args

import httpx

from ..characters.registry import Character
from ..orchestration.prompts import CLASSIFY_PROMPT, build_bridge_prompt, build_history, build_system_prompt
from ..schemas import BridgeLine, Domain, MateTurn, ToolName
from .base import TurnContext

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
                    "name": {"type": "STRING", "enum": list(get_args(ToolName))},
                    "summary": {"type": "STRING"},
                },
                "required": ["name"],
            },
            "checklist_add": {"type": "STRING", "nullable": True},
            "chemi_delta": {"type": "INTEGER"},
            "handoff_cta": {"type": "STRING", "enum": ["none", "oneshot", "legal_aid", "report_112"]},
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
    pass


class GeminiGenerator:
    is_live = True

    def __init__(self, api_key: str, model: str, timeout: float = 25.0,
                 client: httpx.AsyncClient | None = None) -> None:
        if not api_key:
            raise ValueError("GEMINI_API_KEY 가 비어 있음")
        self.api_key = api_key
        self.model = model
        self.mode = f"gemini:{model}"
        self._client = client or httpx.AsyncClient(timeout=timeout)

    async def _call(self, system: str, contents: list[dict], schema: dict, temperature: float,
                    max_tokens: int = 700) -> dict:
        payload = {
            "system_instruction": {"parts": [{"text": system}]},
            "contents": contents,
            "generationConfig": {
                "temperature": temperature,
                "maxOutputTokens": max_tokens,
                "responseMimeType": "application/json",
                "responseSchema": schema,
            },
        }
        resp = await self._client.post(
            API_URL.format(model=self.model),
            headers={"x-goog-api-key": self.api_key, "Content-Type": "application/json"},
            json=payload,
        )
        if resp.status_code != 200:
            raise GeminiError(f"HTTP {resp.status_code}: {resp.text[:200]}")
        data = resp.json()
        try:
            text = data["candidates"][0]["content"]["parts"][0]["text"]
            return json.loads(text)
        except (KeyError, IndexError, json.JSONDecodeError) as e:
            raise GeminiError(f"응답 파싱 실패: {str(data)[:200]}") from e

    async def generate_turn(self, ctx: TurnContext) -> MateTurn:
        c = ctx.character
        raw = await self._call(build_system_prompt(ctx), build_history(ctx),
                               turn_schema(list(c.stickers)), c.temperature)
        tc = raw.get("tool_call")
        if not tc or tc.get("name") in (None, "none"):
            raw["tool_call"] = None
        raw["reply_bubbles"] = [b for b in raw.get("reply_bubbles", []) if b.strip()][:2] or ["..."]
        raw["suggested_replies"] = raw.get("suggested_replies", [])[:3]
        raw["chemi_delta"] = max(-2, min(3, int(raw.get("chemi_delta", 0))))
        return MateTurn.model_validate(raw)

    async def generate_bridge(self, frm: Character, to: Character, user_text: str) -> BridgeLine:
        raw = await self._call(
            build_bridge_prompt(frm, to, user_text),
            [{"role": "user", "parts": [{"text": user_text}]}],
            bridge_schema(list(frm.stickers)), frm.temperature + 0.2, max_tokens=200,
        )
        return BridgeLine.model_validate(raw)

    async def classify(self, text: str) -> tuple[Domain, float] | None:
        raw = await self._call(CLASSIFY_PROMPT, [{"role": "user", "parts": [{"text": text}]}],
                               CLASSIFY_SCHEMA, 0.0, max_tokens=60)
        return Domain(raw["domain"]), max(0.0, min(1.0, float(raw["confidence"])))
