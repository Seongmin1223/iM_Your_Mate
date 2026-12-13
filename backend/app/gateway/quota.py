"""L2 한도·세션 제어. 외부 맛보기 웹에서만 켠다 (기본 대화 3회, 공유 1회당 +2회)."""
from __future__ import annotations

from ..config import Settings
from ..session import SessionState


def quota_left(state: SessionState, settings: Settings) -> int | None:
    if not settings.quota_enabled:
        return None
    limit = settings.quota_base + state.shares * settings.quota_share_bonus
    return max(0, limit - state.turns_used)


def can_chat(state: SessionState, settings: Settings) -> bool:
    left = quota_left(state, settings)
    return left is None or left > 0
