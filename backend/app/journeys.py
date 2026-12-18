"""금융 과업(여정) 단계 추적 엔진 — AI 사전 준비 ↔ 공공 검증 ↔ 은행 코어 심사 진행도(n/N).

단순 수동 체크리스트가 아니라, 대화·사전입력(Pre-fill)·알림 구독·은행 심사 단계에 따라
'전체 N단계 중 현재 몇 단계이고 은행에서 어떤 심사/실행 단계인지'를 자동 추적한다.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Literal

from .schemas import Domain

ActorKind = Literal["ai", "public", "bank"]


@dataclass(frozen=True)
class JourneyStep:
    label: str
    actor: str
    actor_kind: ActorKind


@dataclass(frozen=True)
class JourneyDef:
    id: str
    title: str
    icon: str
    lead_character: str
    steps: tuple[JourneyStep, ...]


JOURNEYS: tuple[JourneyDef, ...] = (
    JourneyDef(
        id="jeonse",
        title="전세자금 준비",
        icon="🏠",
        lead_character="ttokdi",
        steps=(
            JourneyStep("조건 · DSR 사전 정리", "똑디 · AI 준비", "ai"),
            JourneyStep("계약서 · 등기부 공공검증", "iM꺽정 · 공공검증", "public"),
            JourneyStep("원샷 한도 · 전세대출 사전심사", "iM뱅크 심사", "bank"),
            JourneyStep("보증기관(HF·SGI) 확인 · 대출 실행", "iM뱅크 본심사", "bank"),
        ),
    ),
    JourneyDef(
        id="collateral",
        title="급전 · 예적금 담보 비교",
        icon="💰",
        lead_character="woody",
        steps=(
            JourneyStep("중도해지 손실 vs 예담대 비교", "우디 · AI 준비", "ai"),
            JourneyStep("담보 · 상환방식 사전 입력 확인", "AI 초안 · 본인확인", "ai"),
            JourneyStep("은행 담보 설정 · 즉시 입금", "iM뱅크 심사·실행", "bank"),
        ),
    ),
    JourneyDef(
        id="travel",
        title="해외여행 · 환전 준비",
        icon="✈️",
        lead_character="dandi",
        steps=(
            JourneyStep("여행 예산 · DCC 주의 점검", "단디 · AI 준비", "ai"),
            JourneyStep("목표 환율 알림 구독 · 감지", "트리거 감지", "ai"),
            JourneyStep("비대면 우대 환전 · 해외결제 보안", "iM뱅크 실행", "bank"),
        ),
    ),
    JourneyDef(
        id="contract",
        title="계약 · 사기 안전 점검",
        icon="🛡️",
        lead_character="kkeokjeong",
        steps=(
            JourneyStep("표준 체크리스트 누락 점검", "iM꺽정 · AI 점검", "ai"),
            JourneyStep("인터넷등기소 · HUG · 132/1350 검증", "공공기관 검증", "public"),
            JourneyStep("안심 보안 프리셋(지연이체·한도)", "iM뱅크 보안 설정", "bank"),
        ),
    ),
)

JOURNEYS_BY_ID: dict[str, JourneyDef] = {j.id: j for j in JOURNEYS}

_JEONSE_RE = re.compile(r"(전세|보증금|버팀목|디딤돌|마통|마이너스|dsr|한도|대출|이사|자취방)", re.I)
_COLLATERAL_RE = re.compile(r"(예담대|예적금담보|담보대출|중도해지|깰|깨|급전|급해|세븐적금)")
_TRAVEL_RE = re.compile(r"(여행|오사카|도쿄|일본|환전|엔화|환율|dcc|항공권)", re.I)
_CONTRACT_RE = re.compile(r"(계약서|임대차|근로계약|등기부|특약|보증보험|사기|피싱|스미싱|지연이체|보안)")


def _bump(journeys: dict[str, int], jid: str, completed: int) -> None:
    j = JOURNEYS_BY_ID.get(jid)
    if not j:
        return
    val = max(0, min(len(j.steps), completed))
    if val > journeys.get(jid, 0):
        journeys[jid] = val


def track_journey_from_turn(
    journeys: dict[str, int],
    *,
    domain: Domain,
    user_text: str,
    tool_name: str | None = None,
    cta: str = "none",
) -> None:
    """대화·도구·CTA 신호에 맞춰 해당 금융 과업의 현재 진행 단계를 자동 전진한다."""
    txt = user_text or ""
    if domain == Domain.CREDIT or _JEONSE_RE.search(txt) or tool_name in ("jeonse_loan_apply", "oneshot_limit_check") or cta == "oneshot":
        _bump(journeys, "jeonse", 1)
    if domain == Domain.SECURITY and _CONTRACT_RE.search(txt):
        _bump(journeys, "contract", 1)
        if "jeonse" in journeys:
            _bump(journeys, "jeonse", 2)
    if _COLLATERAL_RE.search(txt) or tool_name == "deposit_collateral_loan":
        _bump(journeys, "collateral", 1)
    if _TRAVEL_RE.search(txt) or tool_name == "fx_exchange":
        _bump(journeys, "travel", 1)
    if "지연이체" in txt or "보안 프리셋" in txt or "안심 보안" in txt:
        _bump(journeys, "contract", 2)


def track_journey_from_prefill_confirm(journeys: dict[str, int], tool_name: str = "") -> None:
    """사전 입력 확인 완료 시 은행 심사/실행 직전 단계로 자동 전진."""
    if tool_name in ("jeonse_loan_apply", "oneshot_limit_check"):
        _bump(journeys, "jeonse", 3)
    elif tool_name == "deposit_collateral_loan":
        _bump(journeys, "collateral", 2)
    elif tool_name == "fx_exchange":
        _bump(journeys, "travel", 3)


def track_journey_from_subscription(journeys: dict[str, int], kind: str) -> None:
    if kind == "fx_target":
        _bump(journeys, "travel", 2)
    elif kind == "credit_up":
        _bump(journeys, "jeonse", 2)


def serialize_journeys(journeys: dict[str, int]) -> list[dict[str, Any]]:
    """진행 중인 금융 과업만 정렬해 프론트 추적 보드용 구조로 직렬화한다."""
    out: list[dict[str, Any]] = []
    for j in JOURNEYS:
        if j.id not in journeys:
            continue
        total = len(j.steps)
        completed = max(0, min(total, int(journeys[j.id])))
        active_idx = min(completed, total - 1)
        is_done = completed >= total
        cur_step = j.steps[active_idx]
        if is_done:
            status_text = "모든 단계 완료"
            bank_stage = "은행 실행 완료 (목업)"
        else:
            status_text = f"{completed + 1}/{total}단계 진행 중 · {cur_step.label}"
            bank_stage = (
                f"🏦 {cur_step.actor} 단계 ({cur_step.label})"
                if cur_step.actor_kind == "bank"
                else f"{'🏛️' if cur_step.actor_kind == 'public' else '🤖'} {cur_step.actor} 단계"
            )
        steps_out = []
        for idx, st in enumerate(j.steps):
            state = "done" if idx < completed else ("active" if idx == completed else "pending")
            steps_out.append({
                "step": idx + 1,
                "label": st.label,
                "actor": st.actor,
                "actor_kind": st.actor_kind,
                "state": state,
            })
        out.append({
            "id": j.id,
            "title": j.title,
            "icon": j.icon,
            "lead_character": j.lead_character,
            "completed": completed,
            "total": total,
            "current_step": total if is_done else completed + 1,
            "is_done": is_done,
            "status_text": status_text,
            "bank_stage": bank_stage,
            "steps": steps_out,
        })
    return out
