"""BAZE API Gateway 어댑터 (OpenAI 호환 /v1/gateway/chat/completions/).

하나의 BAZE_API_KEY 로 여러 모델을 우선순위대로 시도한다:
1. gemini-4-hydrogen
2. gemini-4-neon
3. gpt-6-luna
4. gpt-6.1-terra
5. gpt-6-sol
6. gpt-6.1-sol

- 401(인증 오류)은 키 문제이므로 즉시 중단한다.
- 403/404/429/5xx/타임아웃/파싱 실패 시 다음 우선순위 모델로 자동 페일오버한다.
- 400 시 같은 모델에서 json_object(추론·temperature 제거)로 1회 재시도 후 실패하면 다음 모델로 넘어간다.
"""
from __future__ import annotations

import json
import logging
import time
from typing import Any, Sequence

import httpx

from ..characters.registry import Character
from ..orchestration.prompts import CLASSIFY_PROMPT, build_bridge_prompt, build_messages
from ..schemas import BridgeLine, Domain, MateTurn
from .base import TurnContext
from .solar import CLASSIFY_JSON_SCHEMA, _parse_json_content, bridge_json_schema, turn_json_schema

log = logging.getLogger("app.llm")

DEFAULT_BAZE_MODELS: tuple[str, ...] = (
    "gemini-4-hydrogen",
    "gemini-4-neon",
    "gpt-6-luna",
    "gpt-6.1-terra",
    "gpt-6-sol",
    "gpt-6.1-sol",
)


class BazeError(RuntimeError):
    def __init__(self, message: str, status: int | None = None, model: str | None = None) -> None:
        super().__init__(message)
        self.status = status
        self.model = model


def _omit_temperature(model: str) -> bool:
    """BAZE 게이트웨이 문서 기준: Gemini 4.x 및 GPT-5/6 계열은 비기본 temperature 전달 시 400 가능."""
    m = model.lower()
    return m.startswith(("gemini-4", "gpt-5", "gpt-6", "o1", "o3", "o4"))


class BazeGenerator:
    is_live = True

    def __init__(
        self,
        api_key: str,
        models: Sequence[str] = DEFAULT_BAZE_MODELS,
        timeout: float = 30.0,
        *,
        base_url: str = "https://api.baze.co/v1/gateway",
        classify_models: Sequence[str] | None = None,
        reasoning_effort: str = "low",
        client: httpx.AsyncClient | None = None,
    ) -> None:
        if not api_key:
            raise ValueError("BAZE_API_KEY 가 비어 있음")
        cleaned = tuple(m.strip() for m in models if m.strip())
        if not cleaned:
            raise ValueError("BAZE_MODELS 가 비어 있음")
        self.api_key = api_key
        self.models = cleaned
        self.classify_models = tuple(m.strip() for m in (classify_models or cleaned) if m.strip()) or cleaned
        self.base_url = base_url.rstrip("/")
        self.reasoning_effort = reasoning_effort
        self.last_model = cleaned[0]
        # BAZE 게이트웨이의 trailing slash 리다이렉트(301/307)에서도 POST 본문을 잃지 않도록 follow_redirects=True
        self._client = client or httpx.AsyncClient(timeout=timeout, follow_redirects=True)

    @property
    def mode(self) -> str:
        return f"baze:{self.last_model}"

    @property
    def _chat_url(self) -> str:
        return f"{self.base_url}/chat/completions/"

    @property
    def _models_url(self) -> str:
        return f"{self.base_url}/models/"

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}

    async def list_available_models(self) -> list[str]:
        """GET /v1/gateway/models/ 로 키에 허용된 모델 ID 목록을 조회한다 (점검 스크립트용)."""
        resp = await self._client.get(self._models_url, headers={"Authorization": f"Bearer {self.api_key}"})
        if resp.status_code != 200:
            raise BazeError(f"HTTP {resp.status_code}: {resp.text[:200]}", status=resp.status_code)
        data = resp.json()
        items = data.get("data", []) if isinstance(data, dict) else []
        return [str(it["id"]) for it in items if isinstance(it, dict) and it.get("id")]

    def _build_payload(
        self,
        model: str,
        messages: list[dict[str, str]],
        schema_name: str,
        schema: dict[str, Any],
        temperature: float,
        max_tokens: int,
        *,
        strict_schema: bool,
        use_reasoning: bool,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "max_tokens": max_tokens,
            "response_format": (
                {"type": "json_schema", "json_schema": {"name": schema_name, "strict": True, "schema": schema}}
                if strict_schema else {"type": "json_object"}
            ),
        }
        if not _omit_temperature(model):
            payload["temperature"] = temperature
        if use_reasoning and self.reasoning_effort and self.reasoning_effort != "none":
            payload["reasoning_effort"] = self.reasoning_effort
        return payload

    async def _try_model(
        self,
        model: str,
        messages: list[dict[str, str]],
        schema_name: str,
        schema: dict[str, Any],
        temperature: float,
        max_tokens: int,
    ) -> dict[str, Any]:
        payload = self._build_payload(
            model, messages, schema_name, schema, temperature, max_tokens,
            strict_schema=True, use_reasoning=True,
        )
        started = time.perf_counter()
        resp = await self._client.post(self._chat_url, headers=self._headers(), json=payload)
        log.info("baze %s (%s) → HTTP %s, %.1fs", model, schema_name, resp.status_code, time.perf_counter() - started)

        # 400 이면 strict json_schema / reasoning_effort 호환 이슈일 수 있어 json_object 로 1회 재시도
        if resp.status_code == 400:
            fb = self._build_payload(
                model, messages, schema_name, schema, temperature, max_tokens,
                strict_schema=False, use_reasoning=False,
            )
            started = time.perf_counter()
            resp = await self._client.post(self._chat_url, headers=self._headers(), json=fb)
            log.info("baze %s (%s:json_object) → HTTP %s, %.1fs",
                     model, schema_name, resp.status_code, time.perf_counter() - started)

        if resp.status_code != 200:
            raise BazeError(f"HTTP {resp.status_code}: {resp.text[:200]}", status=resp.status_code, model=model)

        data = resp.json()
        try:
            content = data["choices"][0]["message"]["content"]
            if not isinstance(content, str) or not content.strip():
                raise ValueError("빈 응답 (추론 토큰으로 출력 한도 소진 가능)")
            return _parse_json_content(content)
        except (KeyError, IndexError, ValueError, json.JSONDecodeError) as e:
            reason = data.get("choices", [{}])[0].get("finish_reason", "?") if isinstance(data, dict) else "?"
            raise BazeError(f"응답 파싱 실패 (finish_reason={reason}): {str(data)[:200]}", model=model) from e

    async def _call_chain(
        self,
        messages: list[dict[str, str]],
        schema_name: str,
        schema: dict[str, Any],
        temperature: float,
        *,
        max_tokens: int,
        models: Sequence[str],
    ) -> dict[str, Any]:
        errors: list[str] = []
        last_status: int | None = None
        for idx, model in enumerate(models):
            try:
                out = await self._try_model(model, messages, schema_name, schema, temperature, max_tokens)
                self.last_model = model
                if idx > 0:
                    log.warning("baze 페일오버 성공: %s → %s", models[0], model)
                return out
            except BazeError as e:
                last_status = e.status
                if e.status == 401:
                    raise  # 잘못된 키는 다른 모델을 시도해도 동일하므로 즉시 중단
                errors.append(f"{model}({e})")
                log.warning("baze %s 실패, 다음 모델 시도: %s", model, e)
            except Exception as e:
                errors.append(f"{model}({type(e).__name__}: {e})")
                log.warning("baze %s 예외, 다음 모델 시도: %s", model, e)
        raise BazeError(f"모든 BAZE 모델 실패: {' | '.join(errors)[:300]}", status=last_status)

    async def generate_turn(self, ctx: TurnContext) -> MateTurn:
        c = ctx.character
        raw = await self._call_chain(
            build_messages(ctx),
            "mate_turn",
            turn_json_schema(list(c.stickers)),
            c.temperature,
            # BAZE 문서 권고: 추론 모델은 사고 토큰이 max_tokens 에 포함되므로 넉넉히 부여
            max_tokens=8192,
            models=self.models,
        )
        tc = raw.get("tool_call")
        if not tc or tc.get("name") in (None, "none"):
            raw["tool_call"] = None
        mn = raw.get("memory_note")
        if not mn or not isinstance(mn, dict) or not str(mn.get("summary", "")).strip():
            raw["memory_note"] = None
        raw["reply_bubbles"] = [str(b) for b in raw.get("reply_bubbles", []) if str(b).strip()][:2] or ["..."]
        raw["suggested_replies"] = [str(s) for s in raw.get("suggested_replies", []) if str(s).strip()][:3]
        raw["chemi_delta"] = max(-2, min(3, int(raw.get("chemi_delta", 0))))
        return MateTurn.model_validate(raw)

    async def generate_bridge(self, frm: Character, to: Character, user_text: str) -> BridgeLine:
        system = build_bridge_prompt(frm, to, user_text) + "\n반드시 JSON 형식으로만 답한다."
        raw = await self._call_chain(
            [{"role": "system", "content": system}, {"role": "user", "content": user_text}],
            "bridge_line",
            bridge_json_schema(list(frm.stickers)),
            min(1.0, frm.temperature + 0.2),
            max_tokens=4096,
            models=self.models,
        )
        return BridgeLine.model_validate(raw)

    async def classify(self, text: str, context: str = "") -> tuple[Domain, float] | None:
        prompt = f"[직전 대화]\n{context}\n\n[이번 발화]\n{text}" if context else text
        system = CLASSIFY_PROMPT + "\n반드시 {\"domain\": ..., \"confidence\": ...} JSON 으로만 답한다."
        raw = await self._call_chain(
            [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
            "route_classify",
            CLASSIFY_JSON_SCHEMA,
            0.0,
            max_tokens=4096,
            models=self.classify_models,
        )
        return Domain(raw["domain"]), max(0.0, min(1.0, float(raw["confidence"])))
