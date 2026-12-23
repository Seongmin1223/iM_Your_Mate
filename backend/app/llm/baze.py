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
from .base import TurnContext, extract_usage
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
# Tier 1 라우팅 구조는 분리 유지하되 기본값은 동일 6종 체인 연결 (경량 분리 시 BAZE_LIGHT_MODELS 로 교체)
DEFAULT_BAZE_LIGHT_MODELS: tuple[str, ...] = DEFAULT_BAZE_MODELS


def is_light_turn(ctx: TurnContext) -> bool:
    """티어드 라우팅 분기: 순수 일상 수다·인사만 Tier 1 경량 모델, 금융·전문·위험은 Tier 2 고성능 모델."""
    if ctx.mode != "daily" or ctx.handoff_from or ctx.route.risk_tags:
        return False
    return ctx.route.domain == Domain.SMALLTALK and ctx.situation in ("chat", "welcome_back", "mate_greeting")


def _dedupe_chain(primary: Sequence[str], fallback: Sequence[str]) -> tuple[str, ...]:
    return tuple(dict.fromkeys([*primary, *fallback]))


class BazeError(RuntimeError):
    def __init__(self, message: str, status: int | None = None, model: str | None = None) -> None:
        super().__init__(message)
        self.status = status
        self.model = model


def _omit_temperature(model: str) -> bool:
    """BAZE 게이트웨이 문서 기준: Gemini 4.x 및 GPT-5/6 계열은 비기본 temperature 전달 시 400 가능."""
    m = model.lower()
    return m.startswith(("gemini-4", "gpt-5", "gpt-6", "o1", "o3", "o4"))


def _is_reasoning_model(model: str) -> bool:
    """추론 기본 활성화 계열(Gemini 4 / GPT-6 / o-시리즈)은 low 지정 + 충분한 max_tokens 가 더 빠르고 안전하다."""
    return model.lower().startswith(("gemini-4", "gpt-6", "o1", "o3", "o4"))


class BazeGenerator:
    is_live = True

    def __init__(
        self,
        api_key: str,
        models: Sequence[str] = DEFAULT_BAZE_MODELS,
        timeout: float = 30.0,
        *,
        base_url: str = "https://api.baze.co/v1/gateway",
        light_models: Sequence[str] | None = None,
        classify_models: Sequence[str] | None = None,
        reasoning_effort: str = "low",
        client: httpx.AsyncClient | None = None,
    ) -> None:
        if not api_key:
            raise ValueError("BAZE_API_KEY 가 비어 있음")
        cleaned = tuple(m.strip() for m in models if m.strip())
        if not cleaned:
            raise ValueError("BAZE_MODELS 가 비어 있음")
        light_cleaned = tuple(m.strip() for m in (light_models or ()) if m.strip())
        cls_cleaned = tuple(m.strip() for m in (classify_models or ()) if m.strip())
        self.api_key = api_key
        self.models = cleaned
        # light_models 를 명시하면 Tier 1 체인(실패 시 Tier 2 자동 폴백), 미지정이면 Tier 2 단독
        self._light_len = len(light_cleaned)
        self.light_models = _dedupe_chain(light_cleaned, cleaned) if light_cleaned else cleaned
        self._classify_len = len(cls_cleaned) if cls_cleaned else self._light_len
        self.classify_models = (
            _dedupe_chain(cls_cleaned, cleaned) if cls_cleaned
            else self.light_models
        )
        self.base_url = base_url.rstrip("/")
        self.reasoning_effort = reasoning_effort
        self.last_model = cleaned[0]
        self.last_tier = "tier2"
        self.last_usage: tuple[int, int] | None = None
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
        *,
        use_reasoning: bool = True,
    ) -> dict[str, Any]:
        payload = self._build_payload(
            model, messages, schema_name, schema, temperature, max_tokens,
            strict_schema=True, use_reasoning=use_reasoning,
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
        self.last_usage = extract_usage(data)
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
        tier: str = "tier2",
        use_reasoning: bool = True,
        primary_len: int | None = None,
    ) -> dict[str, Any]:
        errors: list[str] = []
        last_status: int | None = None
        self.last_usage = None
        for idx, model in enumerate(models):
            try:
                fell_back = tier == "tier1" and primary_len is not None and idx >= primary_len
                is_reasoning = _is_reasoning_model(model)
                model_reasoning = use_reasoning or is_reasoning or fell_back
                model_max_tokens = max(max_tokens, 4096) if (is_reasoning or fell_back) else max_tokens
                out = await self._try_model(
                    model, messages, schema_name, schema, temperature, model_max_tokens,
                    use_reasoning=model_reasoning,
                )
                self.last_model = model
                self.last_tier = "tier2" if fell_back else tier
                if idx > 0:
                    log.warning("baze 페일오버 성공 (%s): %s → %s", self.last_tier, models[0], model)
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
        light = is_light_turn(ctx)
        raw = await self._call_chain(
            build_messages(ctx),
            "mate_turn",
            turn_json_schema(list(c.unlocked_stickers(ctx.chemi_score))),
            c.temperature,
            # Tier 1 경량은 추론 없이 빠르게, Tier 2 전문 상담은 사고 토큰 여유(8192) 부여
            max_tokens=2048 if light else 8192,
            models=self.light_models if light else self.models,
            tier="tier1" if light else "tier2",
            use_reasoning=not light,
            primary_len=self._light_len if light else len(self.models),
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
        raw = await self._call_chain(
            [{"role": "system", "content": system}, {"role": "user", "content": user_text}],
            "bridge_line",
            bridge_json_schema(list(frm.stickers)),
            min(1.0, frm.temperature + 0.2),
            max_tokens=1024,
            models=self.light_models,
            tier="tier1",
            use_reasoning=False,
            primary_len=self._light_len,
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
            max_tokens=512 if self.classify_models != self.models else 4096,
            models=self.classify_models,
            tier="tier1",
            use_reasoning=False,
            primary_len=self._classify_len,
        )
        return Domain(raw["domain"]), max(0.0, min(1.0, float(raw["confidence"])))
