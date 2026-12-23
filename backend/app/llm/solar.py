"""Upstage Solar REST 어댑터 (OpenAI 호환 /chat/completions).

- Structured Outputs(json_schema)로 MateTurn·BridgeLine·Classify JSON을 강제한다.
- 구버전 모델이나 일부 스냅샷이 strict json_schema / reasoning_effort 를 거부(HTTP 400)하면
  자동으로 json_object 모드로 한 번 더 시도해 호환성을 지킨다.
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from typing import Any, get_args

import httpx

from ..characters.registry import Character
from ..orchestration.prompts import CLASSIFY_PROMPT, build_bridge_prompt, build_messages, build_system_prompt
from ..schemas import SPECIALIST_DOMAINS, BridgeLine, Domain, MateTurn, MemoryCategory, ToolName
from .base import TurnContext, extract_usage

log = logging.getLogger("app.llm")

RETRYABLE = {429, 500, 502, 503, 504}
RETRY_DELAY_SEC = 1.0
_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.DOTALL)


def turn_json_schema(stickers: list[str]) -> dict[str, Any]:
    """Upstage Structured Outputs 규칙: 모든 object에 additionalProperties=false, 전체 key를 required로."""
    return {
        "type": "object",
        "properties": {
            "action_narration": {"type": "string"},
            "sticker_id": {"type": "string", "enum": stickers},
            "reply_bubbles": {"type": "array", "items": {"type": "string"}},
            "suggested_replies": {"type": "array", "items": {"type": "string"}},
            "tool_call": {
                "anyOf": [
                    {"type": "null"},
                    {
                        "type": "object",
                        "properties": {
                            "name": {"type": "string", "enum": list(get_args(ToolName))},
                            "summary": {"type": "string"},
                        },
                        "required": ["name", "summary"],
                        "additionalProperties": False,
                    },
                ],
            },
            "checklist_add": {"type": ["string", "null"]},
            "memory_note": {
                "anyOf": [
                    {"type": "null"},
                    {
                        "type": "object",
                        "properties": {
                            "category": {"type": "string", "enum": list(get_args(MemoryCategory))},
                            "key": {"type": "string"},
                            "summary": {"type": "string"},
                            "value": {"type": "string"},
                        },
                        "required": ["category", "key", "summary", "value"],
                        "additionalProperties": False,
                    },
                ],
            },
            "chemi_delta": {"type": "integer"},
            "handoff_cta": {"type": "string", "enum": ["none", "oneshot", "legal_aid", "report_112"]},
        },
        "required": [
            "action_narration", "sticker_id", "reply_bubbles", "suggested_replies",
            "tool_call", "checklist_add", "memory_note", "chemi_delta", "handoff_cta",
        ],
        "additionalProperties": False,
    }


def bridge_json_schema(stickers: list[str]) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "action_narration": {"type": "string"},
            "bubble": {"type": "string"},
            "sticker_id": {"type": "string", "enum": stickers},
        },
        "required": ["action_narration", "bubble", "sticker_id"],
        "additionalProperties": False,
    }


CLASSIFY_JSON_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "domain": {"type": "string", "enum": [d.value for d in Domain]},
        "confidence": {"type": "number"},
    },
    "required": ["domain", "confidence"],
    "additionalProperties": False,
}


class SolarError(RuntimeError):
    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


def supports_reasoning(model: str) -> bool:
    m = model.lower()
    return m.startswith(("solar-pro-4", "solar-pro4", "solar-mini-4", "solar-pro2", "solar-pro3"))


def reasoning_for(ctx: TurnContext, configured: str) -> str | None:
    """일상 잡담은 추론 off(minimal), 전문 상담·제안·전환처럼 따져볼 때만 configured 수준 사용."""
    if not configured or configured == "none":
        return "minimal"
    if ctx.situation != "chat" or ctx.handoff_from or ctx.mode == "specialist":
        return configured
    if ctx.route.domain in SPECIALIST_DOMAINS or ctx.route.risk_tags:
        return configured
    return "minimal"


def _parse_json_content(text: str) -> dict[str, Any]:
    cleaned = _FENCE_RE.sub("", text.strip())
    return json.loads(cleaned)


class SolarGenerator:
    is_live = True

    def __init__(
        self,
        api_key: str,
        model: str = "solar-pro-4",
        timeout: float = 25.0,
        *,
        base_url: str = "https://api.upstage.ai/v1",
        classify_model: str | None = None,
        reasoning_effort: str = "low",
        client: httpx.AsyncClient | None = None,
    ) -> None:
        if not api_key:
            raise ValueError("UPSTAGE_API_KEY 가 비어 있음")
        self.api_key = api_key
        self.model = model
        self.classify_model = classify_model or model
        self.base_url = base_url.rstrip("/")
        self.reasoning_effort = reasoning_effort
        self.mode = f"solar:{model}"
        self.last_usage: tuple[int, int] | None = None
        self._client = client or httpx.AsyncClient(timeout=timeout)

    @property
    def _url(self) -> str:
        return f"{self.base_url}/chat/completions"

    async def _post(self, payload: dict[str, Any], model: str, label: str) -> httpx.Response:
        headers = {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}
        for attempt in range(2):
            started = time.perf_counter()
            resp = await self._client.post(self._url, headers=headers, json=payload)
            log.info("solar %s (%s) → HTTP %s, %.1fs%s", model, label, resp.status_code,
                     time.perf_counter() - started, " (재시도)" if attempt else "")
            if resp.status_code in RETRYABLE and attempt == 0:
                await asyncio.sleep(RETRY_DELAY_SEC)
                continue
            return resp
        return resp  # pragma: no cover

    async def _call(
        self,
        messages: list[dict[str, str]],
        schema_name: str,
        schema: dict[str, Any],
        temperature: float,
        *,
        max_tokens: int = 1600,
        model: str | None = None,
        effort: str | None = None,
    ) -> dict[str, Any]:
        target_model = model or self.model
        self.last_usage = None
        payload: dict[str, Any] = {
            "model": target_model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": schema_name, "strict": True, "schema": schema},
            },
        }
        if effort and supports_reasoning(target_model):
            payload["reasoning_effort"] = effort

        resp = await self._post(payload, target_model, schema_name)
        # 구버전 모델/프록시가 json_schema 나 reasoning_effort 를 거부(400)하면 json_object 로 1회 폴백
        if resp.status_code == 400:
            fallback_payload = {
                "model": target_model,
                "messages": messages,
                "temperature": temperature,
                "max_tokens": max_tokens,
                "response_format": {"type": "json_object"},
            }
            resp = await self._post(fallback_payload, target_model, f"{schema_name}:json_object")

        if resp.status_code != 200:
            raise SolarError(f"HTTP {resp.status_code}: {resp.text[:200]}", status=resp.status_code)

        data = resp.json()
        self.last_usage = extract_usage(data)
        try:
            content = data["choices"][0]["message"]["content"]
            if not isinstance(content, str) or not content.strip():
                raise ValueError("빈 응답")
            return _parse_json_content(content)
        except (KeyError, IndexError, ValueError, json.JSONDecodeError) as e:
            reason = data.get("choices", [{}])[0].get("finish_reason", "?") if isinstance(data, dict) else "?"
            raise SolarError(f"응답 파싱 실패 (finish_reason={reason}): {str(data)[:200]}") from e

    async def generate_turn(self, ctx: TurnContext) -> MateTurn:
        c = ctx.character
        messages = build_messages(ctx)
        raw = await self._call(
            messages,
            "mate_turn",
            turn_json_schema(list(c.unlocked_stickers(ctx.chemi_score))),
            c.temperature,
            effort=reasoning_for(ctx, self.reasoning_effort),
        )
        tc = raw.get("tool_call")
        if not tc or tc.get("name") in (None, "none"):
            raw["tool_call"] = None
        mn = raw.get("memory_note")
        if not mn or not isinstance(mn, dict) or not str(mn.get("summary", "")).strip():
            raw["memory_note"] = None
        raw["reply_bubbles"] = [str(b) for b in raw.get("reply_bubbles", []) if str(b).strip()][:2] or ["..."]
        raw["suggested_replies"] = [str(s) for s in raw.get("suggested_replies", []) if str(s).strip()][:3]
        raw["chemi_delta"] = max(0, min(3, int(raw.get("chemi_delta", 0))))
        return MateTurn.model_validate(raw)

    async def generate_bridge(self, frm: Character, to: Character, user_text: str) -> BridgeLine:
        system = build_bridge_prompt(frm, to, user_text) + "\n반드시 JSON 형식으로만 답한다."
        raw = await self._call(
            [{"role": "system", "content": system}, {"role": "user", "content": user_text}],
            "bridge_line",
            bridge_json_schema(list(frm.stickers)),
            min(1.0, frm.temperature + 0.2),
            max_tokens=512,
            effort="minimal",
        )
        return BridgeLine.model_validate(raw)

    async def classify(self, text: str, context: str = "") -> tuple[Domain, float] | None:
        prompt = f"[직전 대화]\n{context}\n\n[이번 발화]\n{text}" if context else text
        system = CLASSIFY_PROMPT + "\n반드시 {\"domain\": ..., \"confidence\": ...} JSON 으로만 답한다."
        raw = await self._call(
            [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
            "route_classify",
            CLASSIFY_JSON_SCHEMA,
            0.0,
            max_tokens=256,
            model=self.classify_model,
            effort="minimal",
        )
        return Domain(raw["domain"]), max(0.0, min(1.0, float(raw["confidence"])))
