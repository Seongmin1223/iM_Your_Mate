"""L2 일일(KST) 과업 보호형 토큰 한도 제어.

설계 원칙:
1. 대화 횟수가 아니라 작업 무게별 모의 토큰으로 차감한다 (기본 하루 600토큰 ≈ 핵심 과업 6건).
2. 전문 상담 진행 중(mode == 'specialist'), 제안 수락·거절, 알림 1탭 마무리, 사기 긴급 대응 중에는
   토큰이 0에 도달해도 대화를 중간에 끊지 않고 과업을 끝까지 마치게 보장한다(task_grace).
3. KST 자정이 지나면 자동 충전되며, 친구 공유 보상 API(/share)로 +200토큰 추가 가능하다.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Sequence

from ..config import Settings
from ..schemas import ChatRequest, Domain
from ..session import SessionState
from .router import rule_route, wants_daily

KST = timezone(timedelta(hours=9))


def today_kst() -> str:
    return datetime.now(KST).date().isoformat()


def quota_limit(state: SessionState, settings: Settings, *, today: str | None = None) -> int | None:
    if not settings.quota_enabled:
        return None
    state.sync_quota_day(today or today_kst())
    perk = settings.im_perk_enabled and state.im_perk_active
    base = settings.quota_daily_tokens * (2 if perk else 1)
    return base + state.daily_shares * settings.quota_share_tokens


def quota_left(state: SessionState, settings: Settings, *, today: str | None = None) -> int | None:
    limit = quota_limit(state, settings, today=today)
    if limit is None:
        return None
    return max(0, limit - state.daily_tokens_used)


def is_task_in_progress(state: SessionState, req: ChatRequest | None = None) -> bool:
    """진행 중인 금융 과업·알림 마무리·긴급 사기 대응은 중간에 끊지 않는다."""
    if state.mode == "specialist":
        return True
    if req is None:
        return False
    if req.accept_offer or req.decline_offer:
        return True
    if req.notification_id and req.notification_action:
        return True
    if req.target_character == state.daily_mate:
        return True
    msg = req.message.strip()
    if msg:
        if wants_daily(msg):
            return True
        tags = rule_route(msg).risk_tags
        if "fraud_damage" in tags or "imminent" in tags:
            return True
    return False


def can_chat(state: SessionState, settings: Settings, req: ChatRequest | None = None,
             *, today: str | None = None) -> bool:
    left = quota_left(state, settings, today=today)
    if left is None or left > 0:
        return True
    # 토큰이 0이어도 진행 중인 과업·긴급 안전 대응은 끝까지 완료할 수 있게 허용
    return is_task_in_progress(state, req)


def estimate_turn_tokens(
    *,
    domain: Domain,
    situation: str,
    risk_tags: Sequence[str] = (),
    has_tool: bool = False,
    handoff_cta: str = "none",
    has_knowledge: bool = False,
    notification_action: str | None = None,
    task_step: int = 0,
) -> tuple[int, str]:
    """작업 무게와 과업 진행 단계에 따라 모의 토큰을 점진 차감한다.

    멀티턴 전문 과업 1건 기준: 제안(15) + 첫 상담(45~60) + 후속 2턴(20×2) + 실행 확인(10) ≈ 100~115토큰
    → 하루 기본 600토큰으로 실제 과업 약 5~6건을 중간 끊김 없이 수행.
    """
    if "fraud_damage" in risk_tags:
        return 0, "긴급 사기 대응 (무료 보호)"
    if notification_action:
        if notification_action == "proceed":
            return 15, "알림 1탭 실행"
        return 0, "알림 응답 (무료)"
    if situation in ("entry", "welcome_back", "mate_greeting"):
        return 0, "대화 전환 · 인사 (무료)"
    if situation == "offer":
        return 15, "전문 메이트 연결 제안"

    if domain == Domain.SMALLTALK:
        if "term_explain" in risk_tags:
            return 15, "금융 용어 통역"
        if task_step > 0:
            return 10, "과업 마무리 인사"
        return 10, "일상 수다 · 공감"

    if domain == Domain.DAILY_MONEY:
        if has_tool:
            return 40, "생활 금융 · 프리필 준비"
        return 25, "생활 금융 상담"

    # 전문 영역 (A~D): 첫 상담은 45~60토큰, 과업 진행 중 후속 턴은 20~30토큰씩 조금씩 추가 소모
    has_exec = has_tool or (handoff_cta and handoff_cta != "none")
    if task_step == 0:
        if has_exec:
            return 60, "전문 과업 시작 · 지식팩 + 실행 준비"
        if has_knowledge:
            return 45, "전문 과업 시작 · 검증 금융지식"
        return 35, "전문 과업 시작"

    if has_exec:
        return 30, "과업 진행 중 · 추가 확인 + 실행 준비"
    return 20, "과업 진행 중 · 후속 상담"


PREFILL_CONFIRM_TOKENS = 10
PREFILL_CONFIRM_LABEL = "사전 입력 실행 확인"
