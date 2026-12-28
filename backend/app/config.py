"""런타임 설정. 환경변수(.env)에서 읽는다."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv

load_dotenv()

Provider = Literal["auto", "baze", "solar", "gemini", "demo"]
BridgeMode = Literal["auto", "template", "llm"]
ClassifyMode = Literal["always", "fallback"]
SessionBackend = Literal["sqlite", "memory"]

DEFAULT_BAZE_MODELS: tuple[str, ...] = (
    "gemini-4-hydrogen",
    "gemini-4-neon",
    "gpt-6-luna",
    "gpt-6.1-terra",
    "gpt-6-sol",
    "gpt-6.1-sol",
)
# Tier 1 라우팅 체인(분류·순수 일상 수다·짧은 전환 대사): 개념상 Tier 2와 분리하되 기본값은 동일 6종 체인 연결
# 경량 모델 분리 운영 시 BAZE_LIGHT_MODELS 만 교체하면 즉시 전환 (예: gemini-3.5-flash-lite,gemini-3.5-flash,gpt-5.4-mini)
DEFAULT_BAZE_LIGHT_MODELS: tuple[str, ...] = DEFAULT_BAZE_MODELS

DEFAULT_SESSION_DB = str(Path(__file__).resolve().parents[1] / "data" / "sessions.db")


def _bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _csv(raw: str | None, default: tuple[str, ...]) -> tuple[str, ...]:
    if not raw or not raw.strip():
        return default
    items = tuple(x.strip() for x in raw.split(",") if x.strip())
    return items or default


@dataclass(frozen=True)
class Settings:
    llm_provider: Provider = "auto"
    # BAZE API Gateway (Tier 1 경량 ↔ Tier 2 고성능 6종 티어드 라우팅 + 자동 폴백)
    baze_api_key: str = ""
    baze_base_url: str = "https://api.baze.co/v1/gateway"
    baze_models: tuple[str, ...] = DEFAULT_BAZE_MODELS
    baze_light_models: tuple[str, ...] = DEFAULT_BAZE_LIGHT_MODELS
    baze_classify_models: tuple[str, ...] = DEFAULT_BAZE_LIGHT_MODELS
    baze_reasoning_effort: str = "low"
    # Upstage Solar (OpenAI 호환 REST)
    upstage_api_key: str = ""
    solar_model: str = "solar-pro-4"
    solar_classify_model: str = "solar-mini-4-5"
    solar_base_url: str = "https://api.upstage.ai/v1"
    solar_reasoning_effort: str = "low"
    # Gemini
    gemini_api_key: str = ""
    gemini_model: str = "gemini-4-hydrogen"
    # 매 턴 돌리는 분야 분류용 모델 (Gemini 용)
    classify_model: str = "gemini-4-hydrogen"
    llm_timeout_sec: float = 25.0

    # L2 라우팅: 이 신뢰도 이상일 때만 담당 캐릭터로 자동 전환
    handoff_threshold: float = 0.6
    # 제안을 거절·무시한 영역은 이 턴 수 동안 다시 권하지 않음 (전문 메이트 전환 전용)
    offer_cooldown_turns: int = 10
    # 알림 구독 제안 거절·구독 중단 후 동일 알림 유형 재제안을 유예하는 대화 턴 수 (전환 쿨다운과 별도)
    trigger_reoffer_cooldown_turns: int = 6
    # 실제 LLM일 때 분류 방식: always(매 턴 LLM, 룰은 안전장치) | fallback(룰이 애매할 때만 LLM)
    classify_mode: ClassifyMode = "always"
    # fallback 모드에서 룰 신뢰도가 이보다 낮으면 LLM 분류기로 보정
    llm_classify_below: float = 0.55
    # 전환 대사: auto(실제 LLM이면 llm, 아니면 template) | template(캐릭터별 대사 풀) | llm(나가는 캐릭터 말투로 생성)
    bridge_mode: BridgeMode = "auto"

    # 입력 중(...) 표시: 응답이 아무리 빨라도 이 정도는 '치는 중'으로 보이게 함
    typing_min_ms: int = 700
    typing_ms_per_char: int = 25
    typing_max_ms: int = 2200

    # L1 영구 대화: 프롬프트에 넣는 최근 턴 수 (사용자+메이트 한 쌍 = 1턴)
    history_turns: int = 10

    # L5 세션 저장소: sqlite(재시작해도 유지) | memory(테스트용)
    session_backend: SessionBackend = "sqlite"
    session_db_path: str = DEFAULT_SESSION_DB
    session_ttl_days: int = 30
    # L5 보이는 기억 노트: 최대 슬롯 상한 (초과 시 가장 오래된 항목 교체)
    memory_max_notes: int = 12

    # 일일(KST) 무료 메이트 에너지 한도 (기본 800 ≈ 과업 7~8건, iM 주거래 우대 시 2배, 자정 초기화)
    quota_enabled: bool = True
    quota_daily_tokens: int = 800
    quota_share_tokens: int = 200
    # iM 주거래 우대 시 에너지 2배. 은행 거래 실적과 AI 이용량을 묶으면 거래 유도로 읽힐 수 있어 기본은 끈다
    im_perk_enabled: bool = False

    cors_origins: list[str] = field(default_factory=lambda: ["http://localhost:5173"])
    # 외부 공유(ngrok·배포) 시 화면·API 접속 코드. 비어 있으면 잠금 없음
    access_code: str = ""

    @property
    def resolved_provider(self) -> Literal["baze", "solar", "gemini", "demo"]:
        if self.llm_provider in ("baze", "solar", "gemini", "demo"):
            return self.llm_provider
        if self.baze_api_key:
            return "baze"
        if self.upstage_api_key:
            return "solar"
        if self.gemini_api_key:
            return "gemini"
        return "demo"

    @classmethod
    def from_env(cls) -> "Settings":
        e = os.environ
        baze_models = _csv(e.get("BAZE_MODELS"), DEFAULT_BAZE_MODELS)
        baze_light = _csv(e.get("BAZE_LIGHT_MODELS"), baze_models)
        return cls(
            llm_provider=e.get("LLM_PROVIDER", "auto"),  # type: ignore[arg-type]
            baze_api_key=e.get("BAZE_API_KEY", ""),
            baze_base_url=e.get("BAZE_BASE_URL", "https://api.baze.co/v1/gateway"),
            baze_models=baze_models,
            baze_light_models=baze_light,
            baze_classify_models=_csv(e.get("BAZE_CLASSIFY_MODELS"), baze_light),
            baze_reasoning_effort=e.get("BAZE_REASONING_EFFORT", "low"),
            upstage_api_key=e.get("UPSTAGE_API_KEY") or e.get("SOLAR_API_KEY", ""),
            solar_model=e.get("SOLAR_MODEL", "solar-pro-4"),
            solar_classify_model=e.get("SOLAR_CLASSIFY_MODEL", "solar-mini-4-5"),
            solar_base_url=e.get("SOLAR_BASE_URL", "https://api.upstage.ai/v1"),
            solar_reasoning_effort=e.get("SOLAR_REASONING_EFFORT", "low"),
            gemini_api_key=e.get("GEMINI_API_KEY", ""),
            gemini_model=e.get("GEMINI_MODEL", "gemini-4-hydrogen"),
            classify_model=e.get("CLASSIFY_MODEL", "gemini-4-hydrogen"),
            classify_mode=e.get("CLASSIFY_MODE", "always"),  # type: ignore[arg-type]
            llm_timeout_sec=float(e.get("LLM_TIMEOUT_SEC", "25")),
            handoff_threshold=float(e.get("HANDOFF_THRESHOLD", "0.6")),
            offer_cooldown_turns=int(e.get("OFFER_COOLDOWN_TURNS", "10")),
            trigger_reoffer_cooldown_turns=max(0, int(e.get("TRIGGER_REOFFER_COOLDOWN_TURNS", "6"))),
            typing_min_ms=int(e.get("TYPING_MIN_MS", "700")),
            typing_ms_per_char=int(e.get("TYPING_MS_PER_CHAR", "25")),
            typing_max_ms=int(e.get("TYPING_MAX_MS", "2200")),
            llm_classify_below=float(e.get("LLM_CLASSIFY_BELOW", "0.55")),
            bridge_mode=e.get("BRIDGE_MODE", "auto"),  # type: ignore[arg-type]
            history_turns=int(e.get("HISTORY_TURNS", "10")),
            session_backend=e.get("SESSION_BACKEND", "sqlite"),  # type: ignore[arg-type]
            session_db_path=e.get("SESSION_DB_PATH", DEFAULT_SESSION_DB),
            session_ttl_days=int(e.get("SESSION_TTL_DAYS", "30")),
            memory_max_notes=int(e.get("MEMORY_MAX_NOTES", "12")),
            quota_enabled=_bool("QUOTA_ENABLED", True),
            quota_daily_tokens=int(e.get("QUOTA_DAILY_TOKENS", "800")),
            quota_share_tokens=int(e.get("QUOTA_SHARE_TOKENS", "200")),
            im_perk_enabled=_bool("IM_PERK_ENABLED", False),
            cors_origins=[o.strip() for o in e.get("CORS_ORIGINS", "http://localhost:5173").split(",") if o.strip()],
            access_code=e.get("ACCESS_CODE", "").strip(),
        )
