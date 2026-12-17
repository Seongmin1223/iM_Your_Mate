"""L2 일일(KST) 무료 대화 횟수 제어.

- 하루 치 무료 대화 한도(기본 15회/일)를 KST 자정 기준으로 매일 초기화한다.
- 친구 공유 보상 API(/share)는 그대로 유지해, 공유 시 당일 한도에 추가된다.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from ..config import Settings
from ..session import SessionState

KST = timezone(timedelta(hours=9))


def today_kst() -> str:
    return datetime.now(KST).date().isoformat()


def quota_left(state: SessionState, settings: Settings, *, today: str | None = None) -> int | None:
    if not settings.quota_enabled:
        return None
    state.sync_quota_day(today or today_kst())
    limit = settings.quota_base + state.daily_shares * settings.quota_share_bonus
    return max(0, limit - state.daily_turns_used)


def can_chat(state: SessionState, settings: Settings, *, today: str | None = None) -> bool:
    left = quota_left(state, settings, today=today)
    return left is None or left > 0
