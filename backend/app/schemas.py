"""API·LLM 공용 스키마.

MateTurn 은 아키텍처 L3 의 'Structured Output JSON 강제 스키마'에 해당한다.
LLM 은 자유 텍스트 대신 이 형태로만 답하고, 프론트는 필드별로 렌더링한다.
"""
from __future__ import annotations

from enum import Enum
from typing import Annotated, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from .tools import load_tools

CharacterId = Literal["woody", "dandi", "ttokdi", "kkeokjeong"]
CHARACTER_IDS: tuple[str, ...] = ("dandi", "ttokdi", "woody", "kkeokjeong")

# 실행 카드·공식 이관 버튼 이름은 tools/registry.yaml 에서만 정의한다
ToolName = str
CtaName = str
ChatMode = Literal["daily", "specialist"]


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

class ToolCall(BaseModel):
    name: ToolName = "none"
    summary: str = ""
    # 전금법·'Agent 2단계 승인': 자금 이동·개설은 항상 본인 확인 후 실행
    requires_confirmation: bool = True

    @field_validator("name")
    @classmethod
    def _known_tool(cls, v: str) -> str:
        if v != "none" and v not in load_tools().tools:
            raise ValueError(f"tools/registry.yaml 에 없는 실행 카드: {v}")
        return v


class MateTurn(BaseModel):
    """생성기(LLM·목업)가 돌려주는 한 턴. 카드는 아직 '후보'이고, 화면에 뭘 붙일지는 카드 정책이 정한다."""
    action_narration: str = ""
    sticker_id: str
    reply_bubbles: list[str] = Field(min_length=1, max_length=2)
    suggested_replies: list[str] = Field(default_factory=list, max_length=3)
    tool_call: ToolCall | None = None
    checklist_add: str | None = None
    chemi_delta: int = Field(0, ge=-2, le=3)
    handoff_cta: CtaName = "none"

    @field_validator("handoff_cta")
    @classmethod
    def _known_link(cls, v: str) -> str:
        if v != "none" and v not in load_tools().links:
            raise ValueError(f"tools/registry.yaml 에 없는 이관 버튼: {v}")
        return v


class TurnView(BaseModel):
    """화면에 보내는 말풍선 부분. 버튼·카드는 ChatResponse.cards 로 따로 간다."""
    action_narration: str = ""
    sticker_id: str
    reply_bubbles: list[str]
    suggested_replies: list[str] = Field(default_factory=list)
    checklist_add: str | None = None
    chemi_delta: int = 0


# ---------- 비교표 카드 (확률적 AI 와 결정론적 계산의 분리) ----------

class ComparisonRow(BaseModel):
    label: str
    values: list[str]       # columns 순서와 같은 길이


class Comparison(BaseModel):
    kind: str               # savings_vs_loan / moim_rate / jeonse_options
    title: str
    columns: list[str]      # 선택지 (추천 표시 없이 나란히 둔다. 고르는 건 사용자)
    rows: list[ComparisonRow]
    facts: list[str]        # 말풍선으로 옮길 계산 결과 문장 (LLM 은 이 숫자만 쓴다)
    ask: str                # 선택을 사용자에게 돌려주는 한마디
    notices: list[str] = Field(default_factory=list)   # 금소법 고지 (세전, 우대 구간, 심사 확정 등)
    basis: str = ""         # 근거 (기준표 기준일·계산 방식)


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

    @model_validator(mode="after")
    def _need_something(self) -> "ChatRequest":
        if not (self.message.strip() or self.accept_offer or self.decline_offer or self.target_character
                or self.change_daily_mate or (self.notification_id and self.notification_action)):
            raise ValueError("message, accept_offer, decline_offer, target_character, change_daily_mate 중 하나는 필요함")
        if self.accept_offer and self.decline_offer:
            raise ValueError("accept_offer 와 decline_offer 는 동시에 보낼 수 없음")
        return self


class HandoffOffer(BaseModel):
    """'필요하면 같이 볼까?' 수준의 opt-in 제안. 사용자가 수락해야 전환된다."""
    to_character: CharacterId
    area: str               # A~D
    area_name: str
    label: str              # 수락 버튼 문구
    urgent: bool = False    # D 영역 위험 신호 (서명·클릭 직전)


# ---------- 말풍선 아래 카드 (한 곳에서 정책으로 골라 붙인다: orchestration/cards.py) ----------

class ToolCard(BaseModel):
    type: Literal["tool"] = "tool"
    tool: str
    label: str
    summary: str
    requires_auth: bool = True      # 항상 본인 확인 후 실행


class LinkCard(BaseModel):
    type: Literal["link"] = "link"
    id: str
    tag: str
    text: str
    button: str
    urgent: bool = False


class OfferCard(HandoffOffer):
    type: Literal["offer"] = "offer"


class SubscriptionCard(SubscriptionOffer):
    type: Literal["subscription"] = "subscription"


class ComparisonCard(Comparison):
    type: Literal["comparison"] = "comparison"


Card = Annotated[ToolCard | LinkCard | OfferCard | SubscriptionCard | ComparisonCard, Field(discriminator="type")]


class HandoffEvent(BaseModel):
    from_character: CharacterId
    to_character: CharacterId
    reason: Literal["accepted", "direct", "return", "daily", "risk", "mate_change"]
    bridge: BridgeLine | None = None   # 일상 대화창 복귀 등은 대사 없이 전환


class ChatResponse(BaseModel):
    session_id: str
    mode: ChatMode
    active_character: CharacterId
    daily_mate: CharacterId
    handoff: HandoffEvent | None = None
    turn: TurnView
    cards: list[Card] = Field(default_factory=list)   # 위에서부터 순서대로 그린다
    return_to: CharacterId | None = None   # 바톤터치 복귀 대상 (A→D→A)
    route: RouteDecision
    guardrail_notes: list[str] = Field(default_factory=list)
    quota_left: int | None = None
    engine: str
    # 알림에서 이어진 대화라면 그 알림 (화면이 [바로 진행/나중에/그만 알려줘] 칩을 띄움)
    notification: Notification | None = None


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
    chemi: dict[str, int]
    quota_left: int | None
