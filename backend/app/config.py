"""런타임 설정. 환경변수(.env)에서 읽는다."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv

load_dotenv()

Provider = Literal["auto", "gemini", "demo"]
BridgeMode = Literal["auto", "template", "llm"]
ClassifyMode = Literal["always", "fallback"]
SessionBackend = Literal["sqlite", "memory"]

DEFAULT_SESSION_DB = str(Path(__file__).resolve().parents[1] / "data" / "sessions.db")


def _bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    llm_provider: Provider = "auto"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    # 매 턴 돌리는 분야 분류는 가볍고 빠른 모델로
    classify_model: str = "gemini-3.5-flash-lite"
    llm_timeout_sec: float = 25.0

    # L2 라우팅: 이 신뢰도 이상일 때만 담당 캐릭터로 자동 전환
    handoff_threshold: float = 0.6
    # 제안을 거절·무시한 영역은 이 턴 수 동안 다시 권하지 않음
    offer_cooldown_turns: int = 10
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

    # 외부 맛보기 웹용 대화 한도 (인앱에서는 끔)
    quota_enabled: bool = False
    quota_base: int = 3
    quota_share_bonus: int = 2

    cors_origins: list[str] = field(default_factory=lambda: ["http://localhost:5173"])

    @property
    def resolved_provider(self) -> Literal["gemini", "demo"]:
        if self.llm_provider == "gemini":
            return "gemini"
        if self.llm_provider == "demo":
            return "demo"
        return "gemini" if self.gemini_api_key else "demo"

    @classmethod
    def from_env(cls) -> "Settings":
        e = os.environ
        return cls(
            llm_provider=e.get("LLM_PROVIDER", "auto"),  # type: ignore[arg-type]
            gemini_api_key=e.get("GEMINI_API_KEY", ""),
            gemini_model=e.get("GEMINI_MODEL", "gemini-3.5-flash-lite"),
            classify_model=e.get("CLASSIFY_MODEL", "gemini-3.5-flash-lite"),
            classify_mode=e.get("CLASSIFY_MODE", "always"),  # type: ignore[arg-type]
            llm_timeout_sec=float(e.get("LLM_TIMEOUT_SEC", "25")),
            handoff_threshold=float(e.get("HANDOFF_THRESHOLD", "0.6")),
            offer_cooldown_turns=int(e.get("OFFER_COOLDOWN_TURNS", "10")),
            typing_min_ms=int(e.get("TYPING_MIN_MS", "700")),
            typing_ms_per_char=int(e.get("TYPING_MS_PER_CHAR", "25")),
            typing_max_ms=int(e.get("TYPING_MAX_MS", "2200")),
            llm_classify_below=float(e.get("LLM_CLASSIFY_BELOW", "0.55")),
            bridge_mode=e.get("BRIDGE_MODE", "auto"),  # type: ignore[arg-type]
            history_turns=int(e.get("HISTORY_TURNS", "10")),
            session_backend=e.get("SESSION_BACKEND", "sqlite"),  # type: ignore[arg-type]
            session_db_path=e.get("SESSION_DB_PATH", DEFAULT_SESSION_DB),
            session_ttl_days=int(e.get("SESSION_TTL_DAYS", "30")),
            quota_enabled=_bool("QUOTA_ENABLED", False),
            quota_base=int(e.get("QUOTA_BASE", "3")),
            quota_share_bonus=int(e.get("QUOTA_SHARE_BONUS", "2")),
            cors_origins=[o.strip() for o in e.get("CORS_ORIGINS", "http://localhost:5173").split(",") if o.strip()],
        )
