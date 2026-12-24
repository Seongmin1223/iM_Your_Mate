"""API·LLM 공용 스키마.

MateTurn 은 아키텍처 L3 의 'Structured Output JSON 강제 스키마'에 해당한다.
LLM 은 자유 텍스트 대신 이 형태로만 답하고, 프론트는 필드별로 렌더링한다.
"""
from __future__ import annotations

from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

CharacterId = Literal["woody", "dandi", "ttokdi", "kkeokjeong"]
CHARACTER_IDS: tuple[str, ...] = ("dandi", "ttokdi", "woody", "kkeokjeong")

ToolName = Literal[
    "none",
    "quick_transfer",          # 축의금 등 원탭 퀵이체 (금액·문구 채워서)
    "money_request",           # 나에게 송금 요청: 먼저 낸 돈을 N빵으로 돌려받기 (링크 1번)
    "moim_account",            # AI 모임통장 개설·초대 / 정기 회비
    "emergency_box_save",      # 참았음 저축 → 비상금박스
    "balance_fill",            # 오픈뱅킹 타행 잔액 채우기
    "set_goal",                # 목표 적금 설정
    "oneshot_limit_check",     # 원샷 한도조회 (A)
    "jeonse_loan_apply",       # 무방문전세대출 사전 입력 초안 (A)
    "deposit_collateral_loan", # 예적금담보대출 사전 입력 초안 (C)
    "fx_exchange",             # 비대면 외화 환전 (트리거 레이어)
]
CtaName = Literal["none", "oneshot", "legal_aid", "report_112"]
ChatMode = Literal["daily", "specialist"]
MemoryCategory = Literal["profile", "housing", "goal", "spending", "schedule", "preference"]
PrefillSource = Literal["memory_note", "mock_bank", "chat_context", "trigger_slot"]


class Domain(str, Enum):
    """대화 분야. 'A~D 전문 영역'과 '공통 일상 메이트'가 다루는 영역으로 나뉜다."""
    SMALLTALK = "smalltalk"      # 순수 수다·공감·금융 용어 통역 → 일상 메이트, 금융 버튼 없음
    DAILY_MONEY = "daily_money"  # 축의금·회비·충동소비·고정비 체크 → 일상 메이트가 직접
    CREDIT = "credit"            # A 대출·신용·주거자금
    SPENDING = "spending"        # B 소비·청년혜택·여행
    ASSET = "asset"              # C 자산·저축·보험
    SECURITY = "security"        # D 계약 검증·사기 방어·보안


SPECIALIST_DOMAINS = (Domain.CREDIT, Domain.SPENDING, Domain.ASSET, Domain.SECURITY)
AREA_CODE = {Domain.CREDIT: "A", Domain.SPENDING: "B", Domain.ASSET: "C", Domain.SECURITY: "D"}


# ---------- L3 구조화 출력 ----------

class PrefillSuggestion(BaseModel):
    """빈칸 포커스·수정 시 자동완성 팝오버에 띄우는 선택 후보 1개."""
    value: str
    hint: str = ""
    source: PrefillSource = "mock_bank"
    source_label: str = ""


class PrefillField(BaseModel):
    """실행 전 사전 입력(Pre-fill) 항목 1개. 출처를 밝혀 사용자가 확인·수정할 수 있게 한다."""
    key: str
    label: str
    value: str = ""
    source: PrefillSource = "mock_bank"
    source_label: str = ""
    placeholder: str = ""
    editable: bool = True
    required: bool = True
    suggestions: list[PrefillSuggestion] = Field(default_factory=list)


class PrefillPayload(BaseModel):
    title: str
    fields: list[PrefillField] = Field(default_factory=list)
    disclaimer: str = "사전 입력된 초안이에요. 모든 항목을 직접 확인·수정한 뒤 본인 확인으로 공식 화면에 넘겨요."
    scope_ai: str = "대화·기억·보유 계좌 기반 초안 채움 (클릭해 수정 · 빈칸 자동완성)"
    scope_user: str = "최종 조건 선택 · 약관 동의 · 본인 인증 및 은행 공식 심사 실행"
    confirm_label: str = "본인 확인 후 공식 화면으로 (데모)"
    consent_text: str = "위 입력 내용을 직접 확인했고, 공식 확인 단계로 진행할게요."


class MemoryNoteDraft(BaseModel):
    """대화 원문이 아닌 추상화된 특징 1줄만 기억 노트에 저장하기 위한 초안."""
    category: MemoryCategory
    key: str = Field(min_length=2, max_length=40)
    summary: str = Field(min_length=2, max_length=60)
    value: str = Field("", max_length=40)


class MemoryNote(BaseModel):
    id: str
    category: MemoryCategory
    key: str
    summary: str
    value: str = ""
    source_character: CharacterId
    updated_turn: int = 0


class ToolCall(BaseModel):
    name: ToolName = "none"
    summary: str = ""
    # 전금법·'Agent 2단계 승인': 자금 이동·개설은 항상 본인 확인 후 실행
    requires_confirmation: bool = True
    # 목 계좌 데이터 + 저장된 기억 노트 기반 사전 입력(Pre-fill)
    prefill: PrefillPayload | None = None


class MateTurn(BaseModel):
    action_narration: str = ""
    sticker_id: str
    reply_bubbles: list[str] = Field(min_length=1, max_length=2)
    suggested_replies: list[str] = Field(default_factory=list, max_length=3)
    tool_call: ToolCall | None = None
    checklist_add: str | None = None
    memory_note: MemoryNoteDraft | None = None
    chemi_delta: int = Field(0, ge=0, le=3)
    handoff_cta: CtaName = "none"
    # 트리거 레이어: 이 턴에 붙는 알림 구독 제안 (LLM 이 아니라 엔진이 붙인다)
    subscription_offer: SubscriptionOffer | None = None


# ---------- 트리거 레이어 (대화 내 구독 → 결정 순간 → 1탭 행동) ----------

class SubscriptionOffer(BaseModel):
    """대화 중 캐릭터가 '때 되면 알려줄까?' 하고 제안하는 구독."""
    kind: str
    title: str
    question: str           # 캐릭터 말투의 제안 문장
    owner: CharacterId      # 제안한(=나중에 알림을 보낼) 캐릭터


class Subscription(BaseModel):
    id: str
    kind: str
    title: str
    owner: CharacterId
    memo: str = ""          # 구독을 만든 대화 맥락 (넘겨받기 메모)
    created_turn: int = 0
    ignored: int = 0        # '나중에'·미열람 누적 (3회 무시 학습용)


class Notification(BaseModel):
    id: str
    subscription_id: str
    kind: str
    title: str
    owner: CharacterId
    tone: Literal["good", "risk"]
    text: str               # 푸시·첫 말풍선 문구
    slots: dict[str, str] = Field(default_factory=dict)
    status: Literal["unread", "opened", "done", "later", "stopped"] = "unread"
    created_at: float = 0.0


class TriggerEvent(BaseModel):
    id: str
    label: str
    kind: str
    title: str


class BridgeLine(BaseModel):
    """다른 캐릭터에게 넘길 때, 나가는 캐릭터가 하는 한마디."""
    action_narration: str = ""
    bubble: str
    sticker_id: str


# ---------- L2 라우팅 결과 ----------

class RouteDecision(BaseModel):
    domain: Domain
    confidence: float = Field(ge=0.0, le=1.0)
    source: Literal["rule", "llm", "forced", "carry"] = "rule"
    scores: dict[str, float] = Field(default_factory=dict)
    risk_tags: list[str] = Field(default_factory=list)


# ---------- API ----------

class ChatRequest(BaseModel):
    message: str = Field("", max_length=2000)
    session_id: str | None = None
    # 새 세션일 때 사용자가 고른 일상 메이트
    daily_mate: CharacterId = "woody"
    # 직전 브릿지 제안에 대한 응답
    accept_offer: bool = False
    decline_offer: bool = False
    # '전문 영역 모아보기' 1탭 직행 / 바톤터치 복귀 / 일상 대화창 복귀
    target_character: CharacterId | None = None
    # 일상 메이트 변경 (어느 화면에서든). 변경 후엔 새 메이트가 맞이하는 일상 대화창으로 간다
    change_daily_mate: CharacterId | None = None
    # 알림에서 이어진 대화의 칩 ([바로 진행] / [나중에] / [그만 알려줘])
    notification_id: str | None = None
    notification_action: Literal["proceed", "later", "stop"] | None = None
    # 전환 수락 시 고객이 검토·수정·제외한 인수인계 요약 항목 (일시 전달용, 장기 기억에 저장하지 않음)
    handoff_context: list[str] | None = None
    # 개발자 모드: true 일 때만 구조화된 AI 처리 과정(trace)을 반환한다
    debug: bool = False
    # 실험 비교 모드: specialist(Mode B 기본) | unified(Mode A: 동일 LLM·지식·도구로 역할 전환 없이 처리)
    experiment_mode: Literal["specialist", "unified"] = "specialist"

    @model_validator(mode="after")
    def _need_something(self) -> "ChatRequest":
        if not (self.message.strip() or self.accept_offer or self.decline_offer or self.target_character
                or self.change_daily_mate or (self.notification_id and self.notification_action)):
            raise ValueError("message, accept_offer, decline_offer, target_character, change_daily_mate 중 하나는 필요함")
        if self.accept_offer and self.decline_offer:
            raise ValueError("accept_offer 와 decline_offer 는 동시에 보낼 수 없음")
        return self


class HandoffContextItem(BaseModel):
    """전환 제안 카드에 표시할 인수인계 조건 항목. ephemeral=True 는 이번 대화에서만 전달하고 저장하지 않음."""
    key: str
    label: str
    value: str
    source: Literal["memory_note", "chat_context"] = "memory_note"
    ephemeral: bool = False


class HandoffOffer(BaseModel):
    """'필요하면 같이 볼까?' 수준의 opt-in 제안. 사용자가 수락해야 전환된다."""
    to_character: CharacterId
    area: str               # A~D
    area_name: str
    label: str              # 수락 버튼 문구
    urgent: bool = False    # D 영역 위험 신호 (서명·클릭 직전)
    reason: str = ""
    context_items: list[HandoffContextItem] = Field(default_factory=list)


class HandoffEvent(BaseModel):
    from_character: CharacterId
    to_character: CharacterId
    reason: Literal["accepted", "direct", "return", "daily", "risk", "mate_change"]
    bridge: BridgeLine | None = None   # 일상 대화창 복귀 등은 대사 없이 전환


class ComparisonRow(BaseModel):
    label: str
    values: list[str]       # columns 순서와 같은 길이


class Comparison(BaseModel):
    """계산 엔진이 만든 비교표 (숫자는 모델이 아니라 상품 기준표·계산식에서 나온다)."""
    kind: str               # savings_vs_loan
    title: str
    columns: list[str]      # 선택지 (추천 표시 없이 나란히 둔다. 고르는 건 사용자)
    rows: list[ComparisonRow]
    facts: list[str]        # 말풍선으로 옮길 계산 결과 문장
    ask: str                # 선택을 사용자에게 돌려주는 한마디
    notices: list[str] = Field(default_factory=list)   # 금소법 고지 (세전, 심사 확정 등)
    basis: str = ""


class TraceKnowledgeItem(BaseModel):
    id: str
    title: str
    domain: str


class KnowledgeSource(BaseModel):
    """답변에 참고된 금융 지식 카드 메타데이터 (미확인 링크는 빈 값 유지)."""
    id: str
    title: str
    as_of: str = ""
    source_name: str = ""
    source_url: str = ""
    review_status: str = "internal_draft"
    applicable_conditions: list[str] = Field(default_factory=list)
    caution: str = ""
    memory_inputs: list[str] = Field(default_factory=list)


class ProcessingTrace(BaseModel):
    """개발자 모드(debug=true) 전용 처리 과정 요약. 원문 PII·API 키·시스템 프롬프트 미포함."""
    masked_input: str = ""
    pii_detected: list[str] = Field(default_factory=list)
    route: RouteDecision
    from_character: CharacterId
    to_character: CharacterId
    mode: ChatMode
    switch_reason: str | None = None
    situation: str = "chat"
    knowledge_cards: list[TraceKnowledgeItem] = Field(default_factory=list)
    guardrail_notes: list[str] = Field(default_factory=list)
    engine: str
    llm_calls: int = 0
    input_tokens: int | None = None
    output_tokens: int | None = None
    latency_ms: int = 0


class ChatResponse(BaseModel):
    session_id: str
    mode: ChatMode
    active_character: CharacterId
    daily_mate: CharacterId
    handoff: HandoffEvent | None = None
    turn: MateTurn
    offer: HandoffOffer | None = None
    return_to: CharacterId | None = None   # 바톤터치 복귀 대상 (A→D→A)
    route: RouteDecision
    guardrail_notes: list[str] = Field(default_factory=list)
    quota_left: int | None = None
    quota_limit: int | None = None
    token_cost: int = 0
    token_label: str = ""
    task_grace: bool = False
    engine: str
    # 알림에서 이어진 대화라면 그 알림 (화면이 [바로 진행/나중에/그만 알려줘] 칩을 띄움)
    notification: Notification | None = None
    # 이번 턴에 기억 노트에 신규/갱신 저장된 추상화 항목 및 참조한 금융 지식 카드 id
    memory_saved: list[MemoryNote] = Field(default_factory=list)
    knowledge_refs: list[str] = Field(default_factory=list)
    knowledge_sources: list[KnowledgeSource] = Field(default_factory=list)
    comparison: Comparison | None = None
    chemi_stage: str = ""
    newly_unlocked: list[str] = Field(default_factory=list)
    trace: ProcessingTrace | None = None


class CharacterPublic(BaseModel):
    id: CharacterId
    name: str
    title: str
    tone: str
    area: str
    area_name: str
    domains: list[Domain]
    quick_tasks: list[str]   # 모아보기 카드에 노출할 대표 과업
    stickers: list[str]
    default_sticker: str     # 평상시 표정 (화면에선 이 경우 스티커를 생략)


class SessionMessage(BaseModel):
    role: Literal["user", "mate", "divider"]
    text: str
    character: CharacterId | None = None


class SessionView(BaseModel):
    session_id: str
    mode: ChatMode
    daily_mate: CharacterId
    active_character: CharacterId
    return_stack: list[str]
    checklist: list[str]
    completed_checklist: list[str] = Field(default_factory=list)
    journeys: list[dict[str, Any]] = Field(default_factory=list)
    memory_notes: list[MemoryNote] = Field(default_factory=list)
    memory_limit: int = 12
    chemi: dict[str, int]
    quota_left: int | None
    quota_limit: int | None = None
