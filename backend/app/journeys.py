"""금융 과업(여정) 단계 추적 엔진 — AI 사전 준비 ↔ 공공 검증 ↔ 은행 내부 심사 진행도(n/N).

단순 수동 체크리스트가 아니라, 대화·사전입력(Pre-fill 중간 저장/확정)·알림 구독·은행 내부 심사 단계에 따라
'전체 N단계 중 현재 몇 단계이고 AI 구간인지 은행 내부 심사 구간인지'를 자동 추적하고 상세 팝업 데이터를 제공한다.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Literal

from .schemas import Domain

ActorKind = Literal["ai", "public", "bank"]


@dataclass(frozen=True)
class JourneyStep:
    short_label: str
    label: str
    actor: str
    actor_kind: ActorKind
    detail: str
    checks: tuple[str, ...]
    eta: str
    tool: str = ""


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
            JourneyStep(
                short_label="조건 정리",
                label="조건 · DSR 사전 정리",
                actor="똑디 · AI 준비",
                actor_kind="ai",
                detail="연소득·보증금·기존 부채를 바탕으로 청년 버팀목/은행 전세대출 후보와 DSR 여유를 사전 정리해요.",
                checks=("기억 노트 기반 보증금 자동 반영 (소득 비저장)", "미사용 마통·할부 정리 체크", "원샷 한도조회 초안 준비"),
                eta="즉시 (AI 메이트)",
                tool="oneshot_limit_check",
            ),
            JourneyStep(
                short_label="공공 검증",
                label="계약서 · 등기부 공공검증",
                actor="iM꺽정 · 공공검증",
                actor_kind="public",
                detail="임대차 계약서 표준 체크리스트를 점검하고 HUG 안심전세앱·인터넷등기소에서 권리관계를 확인해요.",
                checks=("근저당·압류 등기부등본 열람", "HUG 보증보험 가입 가능 여부 확인", "특약 누락·사기 징후 체크리스트"),
                eta="5~10분 (공공기관)",
            ),
            JourneyStep(
                short_label="초안 작성",
                label="전세대출 사전입력(Pre-fill)",
                actor="AI 초안 · 본인확인",
                actor_kind="ai",
                detail="상품 경로·보증금·희망 대출액을 초안으로 미리 채우고, 닫더라도 중간 저장해 언제든 이어서 작성할 수 있어요.",
                checks=("상품 경로(버팀목/일반) 본인 선택", "보증금·대출액·잔금일 초안 확인", "작성 중 닫기 시 자동 중간 저장"),
                eta="2분 내 (중간 저장 지원)",
                tool="jeonse_loan_apply",
            ),
            JourneyStep(
                short_label="은행 심사",
                label="신용 · 소득 · 계약서 내부심사",
                actor="iM뱅크 내부심사",
                actor_kind="bank",
                detail="AI 초안이 iM뱅크 공식 여신 코어로 전달되어 신용평가·DSR 정밀 산출 및 임대차계약서 진위 심사가 진행돼요.",
                checks=("NICE/KCB 신용·DSR 정밀 산출", "재직·소득 스크래핑 서류 확인", "임대차계약서·확정일자 진위 검증"),
                eta="영업일 1~2일 (은행 코어)",
            ),
            JourneyStep(
                short_label="보증·실행",
                label="보증기관(HF·SGI) 승인 · 대출 실행",
                actor="iM뱅크 본심사",
                actor_kind="bank",
                detail="보증기관 최종 승인 및 확정 금리·한도 통보 후, 잔금일에 맞춰 임대인 계좌로 대출금이 안전하게 실행돼요.",
                checks=("HF/SGI 보증서 발급 승인", "확정 금리·한도 전자약정 서명", "잔금일 임대인 계좌 송금 실행"),
                eta="잔금일 D-3 확정",
            ),
        ),
    ),
    JourneyDef(
        id="collateral",
        title="급전 · 예적금 담보 비교",
        icon="💰",
        lead_character="woody",
        steps=(
            JourneyStep(
                short_label="손실 비교",
                label="중도해지 손실 vs 예담대 비교",
                actor="우디 · AI 준비",
                actor_kind="ai",
                detail="적금을 깼을 때 잃는 만기 이자와 예적금담보대출(예담대) 단기 이자를 비교해 유리한 선택지를 정리해요.",
                checks=("세븐적금 중도해지 손실 계산", "예담대 예상 이자(보유금리+가산) 비교", "상환 기간별 부담 점검"),
                eta="즉시 (AI 메이트)",
            ),
            JourneyStep(
                short_label="초안 작성",
                label="담보 · 상환방식 사전입력(Pre-fill)",
                actor="AI 초안 · 본인확인",
                actor_kind="ai",
                detail="담보 예적금 계좌와 희망 금액·상환방식을 미리 채우고, 중간에 닫아도 입력 상태가 그대로 저장돼요.",
                checks=("담보 대상 계좌 확인", "만기일시/마통 상환방식 직접 선택", "작성 중 닫기 시 자동 중간 저장"),
                eta="1분 내 (중간 저장 지원)",
                tool="deposit_collateral_loan",
            ),
            JourneyStep(
                short_label="담보 심사",
                label="질권 설정 · 담보 가능액 심사",
                actor="iM뱅크 내부심사",
                actor_kind="bank",
                detail="iM뱅크 여신 코어에서 담보 계좌의 압류·질권 여부와 납입액 기준 대출 가능 한도(최대 90~95%)를 검증해요.",
                checks=("예적금 계좌 질권·사고 여부 확인", "담보 인정비율·확정 금리 산출", "비대면 본인인증 검증"),
                eta="수 분 내 (자동 심사)",
            ),
            JourneyStep(
                short_label="약정·입금",
                label="전자약정 · 즉시 입금 실행",
                actor="iM뱅크 본심사·실행",
                actor_kind="bank",
                detail="대출 약정서 전자서명 완료 즉시 지정한 iM뱅크 입출금 계좌로 자금이 입금돼요.",
                checks=("대출거래약정서 전자서명", "입출금 계좌 즉시 송금", "만기·상환 일정 알림 연동"),
                eta="즉시 실행",
            ),
        ),
    ),
    JourneyDef(
        id="travel",
        title="해외여행 · 환전 준비",
        icon="✈️",
        lead_character="dandi",
        steps=(
            JourneyStep(
                short_label="예산 점검",
                label="여행 예산 · DCC 주의 점검",
                actor="단디 · AI 준비",
                actor_kind="ai",
                detail="여행 일정과 예산을 정리하고 해외 원화결제(DCC) 수수료 주의사항과 환전 전략을 안내해요.",
                checks=("여행 예산·통화 정리", "현지 통화 결제(DCC 차단) 안내", "목표 환율 알림 구독 제안"),
                eta="즉시 (AI 메이트)",
            ),
            JourneyStep(
                short_label="환전 초안",
                label="목표 환율 · 환전 사전입력(Pre-fill)",
                actor="AI 초안 · 트리거",
                actor_kind="ai",
                detail="목표 환율 도달 시 알림을 보내고 통화·환전 금액·수령 지점 초안을 미리 채워둬요.",
                checks=("목표 환율 도달 트리거 감지", "환전 금액·출금 계좌 초안 입력", "작성 중 닫기 시 자동 중간 저장"),
                eta="1분 내 (중간 저장 지원)",
                tool="fx_exchange",
            ),
            JourneyStep(
                short_label="외환 확인",
                label="우대 환율 · 일일 한도 검증",
                actor="iM뱅크 외환심사",
                actor_kind="bank",
                detail="iM뱅크 외환 시스템에서 실시간 고시환율, 우대율 적용 여부, 비대면 환전 한도를 최종 확인해요.",
                checks=("실시간 고시환율·우대율 확정", "외화 환전 한도·출금 잔액 확인", "수령 지점/공항 재고 확인"),
                eta="즉시 (외환 코어)",
            ),
            JourneyStep(
                short_label="환전 실행",
                label="환전 완료 · 해외결제 보안 설정",
                actor="iM뱅크 실행",
                actor_kind="bank",
                detail="환전 출금이 완료되고 여행 기간에 맞춘 해외결제 안심 보안 설정까지 마무리돼요.",
                checks=("원화 출금 및 외화 환전 확정", "외화 수령 바코드/교환권 발급", "해외결제 알림·차단 프리셋"),
                eta="즉시 완료",
            ),
        ),
    ),
    JourneyDef(
        id="contract",
        title="계약 · 사기 안전 점검",
        icon="🛡️",
        lead_character="kkeokjeong",
        steps=(
            JourneyStep(
                short_label="체크 점검",
                label="표준 체크리스트 누락 점검",
                actor="iM꺽정 · AI 점검",
                actor_kind="ai",
                detail="임대차·근로계약서 필수 확인 항목과 스미싱·사기 의심 패턴을 표준 체크리스트로 점검해요.",
                checks=("계약 당사자·금액·기간 누락 점검", "고위험 특약·의심 링크 패턴 점검", "법률 판단 경계 안내"),
                eta="즉시 (AI 메이트)",
            ),
            JourneyStep(
                short_label="공공 검증",
                label="등기소 · HUG · 132/1350 검증",
                actor="공공기관 검증",
                actor_kind="public",
                detail="인터넷등기소·HUG 안심전세앱·대한법률구조공단(132)·고용노동부(1350) 공식 검증 경로로 교차 확인해요.",
                checks=("대법원 인터넷등기소 등기부 열람", "HUG 안심전세앱 임대인·시세 조회", "필요 시 132/1350 무료 공식 상담"),
                eta="5~15분 (공공기관)",
            ),
            JourneyStep(
                short_label="이상탐지",
                label="계좌 이상거래(FDS) · 사기계좌 확인",
                actor="iM뱅크 보안심사",
                actor_kind="bank",
                detail="iM뱅크 FDS(이상거래탐지) 시스템에서 송금 대상 계좌 위험도와 최근 보안 이상 징후를 점검해요.",
                checks=("보이스피싱·사기 신고 이력 점검", "고액 이체 이상패턴 FDS 확인", "단말기·로그인 보안 상태 검증"),
                eta="실시간 (은행 보안코어)",
            ),
            JourneyStep(
                short_label="보안 적용",
                label="안심 보안 프리셋(지연이체·한도)",
                actor="iM뱅크 보안 실행",
                actor_kind="bank",
                detail="지연이체 서비스, 입금계좌 지정, 이체 한도 하향 등 은행 공식 보안 설정을 계좌에 적용해요.",
                checks=("지연이체(3시간) 서비스 적용", "비대면 이체 한도 안전 조정", "의심 거래 실시간 푸시 활성화"),
                eta="즉시 적용",
            ),
        ),
    ),
)

JOURNEYS_BY_ID: dict[str, JourneyDef] = {j.id: j for j in JOURNEYS}

TOOL_TO_JOURNEY: dict[str, tuple[str, int]] = {
    # tool_name -> (journey_id, step_index_0_based)
    "oneshot_limit_check": ("jeonse", 0),
    "jeonse_loan_apply": ("jeonse", 2),
    "deposit_collateral_loan": ("collateral", 1),
    "fx_exchange": ("travel", 1),
}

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


def track_journey_from_prefill_draft(journeys: dict[str, int], tool_name: str = "") -> str | None:
    """사전 입력을 작성하다 닫았을 때 해당 과업을 보드에 등록/유지해 중간 저장 지점을 추적한다."""
    mapped = TOOL_TO_JOURNEY.get(tool_name)
    if not mapped:
        return None
    jid, step_idx = mapped
    # 해당 Pre-fill 단계 직전까지는 준비된 것으로 기록 (이미 더 진행됐으면 유지)
    if jid not in journeys:
        journeys[jid] = step_idx
    else:
        _bump(journeys, jid, step_idx)
    return jid


def track_journey_from_prefill_confirm(journeys: dict[str, int], tool_name: str = "") -> None:
    """사전 입력 확인 완료 시 AI 초안 단계를 마치고 은행 내부 심사 단계로 자동 전진."""
    if tool_name == "jeonse_loan_apply":
        _bump(journeys, "jeonse", 3)   # 3/5 완료 → 4단계 은행 내부심사 진입!
    elif tool_name == "oneshot_limit_check":
        _bump(journeys, "jeonse", 3)   # 3/5 완료 → 4단계 은행 내부심사 진입!
    elif tool_name == "deposit_collateral_loan":
        _bump(journeys, "collateral", 2)  # 2/4 완료 → 3단계 은행 담보심사 진입!
    elif tool_name == "fx_exchange":
        _bump(journeys, "travel", 2)      # 2/4 완료 → 3단계 은행 외환심사 진입!


def track_journey_from_subscription(journeys: dict[str, int], kind: str) -> None:
    if kind == "fx_target":
        _bump(journeys, "travel", 2)
    elif kind == "credit_up":
        _bump(journeys, "jeonse", 2)


def serialize_journeys(
    journeys: dict[str, int],
    prefill_drafts: dict[str, dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """진행 중인 금융 과업만 정렬해 가로 점선 스테퍼 + 상세 팝업용 구조로 직렬화한다."""
    drafts = prefill_drafts or {}
    # journey_id -> 최신 draft 매핑
    draft_by_journey: dict[str, dict[str, Any]] = {}
    for tool_name, d in drafts.items():
        mapped = TOOL_TO_JOURNEY.get(tool_name)
        if mapped:
            jid, step_idx = mapped
            draft_by_journey[jid] = {**d, "tool": tool_name, "step_index": step_idx}

    out: list[dict[str, Any]] = []
    for j in JOURNEYS:
        if j.id not in journeys and j.id not in draft_by_journey:
            continue
        total = len(j.steps)
        completed = max(0, min(total, int(journeys.get(j.id, 0))))
        active_idx = min(completed, total - 1)
        is_done = completed >= total
        cur_step = j.steps[active_idx]
        j_draft = draft_by_journey.get(j.id)

        if is_done:
            status_text = "모든 단계 완료"
            bank_stage = "🏦 은행 심사·실행 완료 (목업)"
        elif j_draft and j_draft["step_index"] == active_idx:
            status_text = f"{completed + 1}/{total}단계 중간 저장 ({j_draft.get('filled', 0)}/{j_draft.get('total', 0)}칸)"
            bank_stage = f"💾 {cur_step.actor} · 이어서 작성 가능"
        else:
            status_text = f"{completed + 1}/{total}단계 진행 중 · {cur_step.label}"
            bank_stage = (
                f"🏦 {cur_step.actor} ({cur_step.label})"
                if cur_step.actor_kind == "bank"
                else f"{'🏛️' if cur_step.actor_kind == 'public' else '🤖'} {cur_step.actor}"
            )

        steps_out = []
        for idx, st in enumerate(j.steps):
            has_draft = bool(j_draft and j_draft["step_index"] == idx and idx >= completed)
            if idx < completed:
                state = "done"
            elif has_draft:
                state = "draft"
            elif idx == completed:
                state = "active"
            else:
                state = "pending"
            steps_out.append({
                "step": idx + 1,
                "short_label": st.short_label,
                "label": st.label,
                "actor": st.actor,
                "actor_kind": st.actor_kind,
                "detail": st.detail,
                "checks": list(st.checks),
                "eta": st.eta,
                "tool": st.tool,
                "state": state,
                "has_draft": has_draft,
                "draft_summary": (
                    f"{j_draft.get('filled', 0)}/{j_draft.get('total', 0)}칸 중간 저장"
                    if has_draft and j_draft else ""
                ),
            })
        confirmed_steps = [st.label for idx, st in enumerate(j.steps) if idx < completed]
        next_step = (
            j.steps[completed + 1].label
            if not is_done and (completed + 1) < total
            else ("" if is_done else "최종 완료")
        )
        missing_inputs: list[str] = []
        if not is_done:
            if j_draft and j_draft["step_index"] == active_idx:
                rem = max(0, int(j_draft.get("total", 0)) - int(j_draft.get("filled", 0)))
                if rem:
                    missing_inputs.append(f"중간 저장 초안 미입력 {rem}칸")
            missing_inputs.extend(cur_step.checks[:2])
        out.append({
            "id": j.id,
            "title": j.title,
            "icon": j.icon,
            "lead_character": j.lead_character,
            "completed": completed,
            "total": total,
            "current_step": total if is_done else completed + 1,
            "current_actor_kind": "bank" if is_done else cur_step.actor_kind,
            "is_done": is_done,
            "status_text": status_text,
            "bank_stage": bank_stage,
            "status_scope": "prototype_simulation",
            "status_badge": "시연 상태 (실제 은행 심사 미연동)",
            "confirmed_steps": confirmed_steps,
            "missing_inputs": missing_inputs,
            "next_step": next_step,
            "draft": j_draft,
            "steps": steps_out,
        })
    return out
