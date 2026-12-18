"""한 턴의 파이프라인. 단계마다 TurnDraft 를 채워 다음 단계로 넘긴다.

  ① intake     : 직전 제안 처리 (수락이 아니면 그 영역은 잠시 쉼)
  ② understand : PII 마스킹 → 신호 추출(signals) → 영역 라우팅 (L2)
  ③ transition : 대화 상태 기계로 전환 여부 결정·반영 (flow.py)
  ④ enrich     : 전문 메이트 연결 제안 · 비교표 계산 (숫자는 LLM 보다 먼저 만든다)
  ⑤ compose    : 프롬프트 맥락 조립 → 답변 생성 (L3)
  ⑥ guard      : 출력 가드레일 (L4) · 계산과 다른 숫자 교정
  ⑦ attach     : 카드 정책으로 말풍선 아래 카드 결정 (cards.py)
  ⑧ commit     : 세션 상태 갱신 (L5, 원문이 아닌 마스킹된 텍스트만 저장)

'역할 정리 및 분담 기획안(12.11)' 원칙
- 기본은 사용자가 고른 '일상 메이트' 대화창. 순수 수다·용어 통역·생활 속 돈 고민은 일상 메이트가 직접.
- 전문 영역(A~D) 신호가 잡히면 자동 전환하지 않고, 공감 후 '같이 볼래?' 제안(opt-in)만 한다.
  수락하면 전환, 거절하거나 무시하고 다른 말을 하면 그 영역은 일정 턴 동안 다시 권하지 않는다.
- 예외: 이미 사기 피해 정황이면 제안 없이 바로 D 로 전환한다.
"""
from __future__ import annotations

import logging
import random
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

from ..characters.registry import Character, CharacterRegistry, fill_names, josa, split_narration
from ..config import Settings
from ..gateway.pii import MaskResult, mask_pii
from ..gateway.router import route
from ..guardrail.filters import apply_guardrails
from ..llm.base import Situation, TurnContext, TurnGenerator
from ..llm.demo import retry_turn
from ..products import engine as products
from ..schemas import (
    SPECIALIST_DOMAINS, BridgeLine, Card, ChatRequest, Comparison, Domain, HandoffEvent, HandoffOffer, MateTurn,
    Notification, RouteDecision, SubscriptionCard, SubscriptionOffer,
)
from ..session import PendingOffer, SessionState
from ..signals import Signals, extract, has_cue
from ..triggers.engine import TriggerEngine
from . import cards as card_policy
from . import flow

log = logging.getLogger(__name__)

# SSE 로 프론트에 흘려보내는 진행 이벤트 ('typing' → 입력 중 ... 표시)
EventSink = Callable[[str, dict[str, Any]], Awaitable[None]]

DECLINE_DEFAULT_TEXT = "괜찮아, 지금은 됐어"
NOTIFICATION_LABEL = {"proceed": "바로 진행", "later": "나중에", "stop": "그만 알려줘"}
SMALLTALK_ROUTE = RouteDecision(domain=Domain.SMALLTALK, confidence=1.0, source="forced")


@dataclass
class TurnResult:
    active: str
    mode: str
    handoff: HandoffEvent | None
    turn: MateTurn
    cards: list[Card]
    return_to: str | None
    route: RouteDecision
    notes: list[str]
    engine: str
    notification: Notification | None = None


@dataclass
class TurnDraft:
    """한 턴 동안 단계들이 채워 나가는 작업 상태."""
    req: ChatRequest
    message: str
    pending: PendingOffer | None
    notes: list[str] = field(default_factory=list)
    masked: MaskResult | None = None
    user_text: str = ""
    signals: Signals = field(default_factory=lambda: extract(""))
    decision: RouteDecision = field(default_factory=lambda: SMALLTALK_ROUTE.model_copy(deep=True))
    switch: flow.Switch | None = None
    situation: Situation = "chat"
    prev_id: str = ""
    handoff: HandoffEvent | None = None
    handoff_from: Character | None = None
    offer: HandoffOffer | None = None
    comparison: Comparison | None = None
    ctx: TurnContext | None = None
    turn: MateTurn | None = None
    engine: str = ""
    cards: list[Card] = field(default_factory=list)
    subscription: SubscriptionOffer | None = None

    @property
    def said(self) -> str:
        """이번에 사용자가 실제로 입력한 말 (마스킹 후). 수락 버튼만 누른 턴은 빈 문자열."""
        return self.masked.text if self.masked else ""


class Orchestrator:
    def __init__(self, settings: Settings, registry: CharacterRegistry, generator: TurnGenerator,
                 fallback: TurnGenerator | None = None, rng: random.Random | None = None) -> None:
        self.settings = settings
        self.registry = registry
        self.generator = generator
        self.fallback = fallback
        self.rng = rng or random.Random()
        self.triggers = TriggerEngine(registry)

    # ================= 한 턴 =================

    async def run_turn(self, state: SessionState, req: ChatRequest, emit: EventSink | None = None) -> TurnResult:
        async def send(event: str, data: dict[str, Any]) -> None:
            if emit:
                await emit(event, data)

        # 알림에서 이어진 대화의 칩 ([바로 진행]/[나중에]/[그만 알려줘]) → LLM 없이 템플릿으로 처리
        if req.notification_id and req.notification_action:
            return await self._notification_turn(state, req, send)

        d = self._intake(state, req)
        await self._understand(state, d)
        await self._transition(state, d, send)
        self._enrich(state, d)
        await send("typing", {"character": state.active_character})
        await self._compose(state, d)
        self._guard(state, d)
        self._attach(state, d)
        self._commit(state, d)
        return TurnResult(
            active=state.active_character, mode=state.mode, handoff=d.handoff, turn=d.turn, cards=d.cards,  # type: ignore[arg-type]
            return_to=state.return_stack[-1] if state.return_stack else None,
            route=d.decision, notes=d.notes, engine=d.engine,
        )

    # ① 직전 제안 처리
    def _intake(self, state: SessionState, req: ChatRequest) -> TurnDraft:
        message = req.message.strip()
        if req.decline_offer and not message:
            message = DECLINE_DEFAULT_TEXT
        d = TurnDraft(req=req, message=message, pending=state.pending_offer)
        # 수락이 아니면 거절·무시로 보고 그 영역은 쉬게 한다 (메이트 변경은 제외)
        if d.pending and not req.accept_offer and not req.change_daily_mate:
            state.suppress(d.pending.domain, self.settings.offer_cooldown_turns)
            d.notes.append(f"{d.pending.offer.area} 영역 제안을 {'거절' if req.decline_offer else '넘김'} → "
                           f"{self.settings.offer_cooldown_turns}턴 동안 재권유 안 함")
        state.pending_offer = None
        return d

    # ② L2: 마스킹 → 신호 추출 → 라우팅
    async def _understand(self, state: SessionState, d: TurnDraft) -> None:
        carried = d.pending if (d.req.accept_offer and d.pending) else None
        d.masked = mask_pii(d.message)
        # 수락 버튼만 눌렀으면 제안 당시 발화를 이어서 답한다
        d.user_text = d.masked.text or (carried.user_text if carried else "")
        d.signals = extract(d.user_text)
        if carried and not d.masked.text:
            d.decision = RouteDecision(domain=carried.domain, confidence=1.0, source="carry")
        elif d.user_text:
            classifier = self.generator.classify if self.generator.is_live else None
            context = "\n".join(f"{self._speaker(m.role, m.character)}: {m.text}" for m in state.recent(1))
            d.decision = await route(d.signals, classifier=classifier, context=context,
                                     mode=self.settings.classify_mode, llm_below=self.settings.llm_classify_below)
        else:
            d.decision = SMALLTALK_ROUTE.model_copy(deep=True)
        if d.masked.found:
            d.decision.risk_tags.extend(f"pii:{k}" for k in d.masked.found)
            d.notes.insert(0, f"개인정보로 보이는 값({', '.join(d.masked.found)})을 가리고 전달함")
        # D 와 사기 얘기 중이면 '돈 보냈어'만 와도 피해 정황으로 본다
        recent_text = " ".join(m.text for m in state.recent(2))
        if (Domain.SECURITY in self.registry[state.active_character].domains and "damage" in d.signals.cues
                and ("fraud" in d.signals.cues or has_cue(recent_text, "fraud"))
                and "fraud_damage" not in d.decision.risk_tags):
            d.decision.risk_tags.append("fraud_damage")

    # ③ 대화 상태 기계
    async def _transition(self, state: SessionState, d: TurnDraft, send) -> None:
        d.prev_id = state.active_character
        d.switch = flow.decide(state, d.req, d.pending, d.signals, d.decision, self.registry)
        if not d.switch:
            return
        sw, frm, to = d.switch, self.registry[d.prev_id], self.registry[d.switch.to]
        bridge = None
        if sw.with_bridge and sw.to != d.prev_id:
            await send("typing", {"character": d.prev_id})
            bridge = await self._bridge(frm, to, d.user_text, returning=sw.reason in ("return", "daily"),
                                        handover=sw.reason == "mate_change")
            await send("bridge", {"from_character": d.prev_id, "to_character": sw.to,
                                  "reason": sw.reason, "bridge": bridge.model_dump()})
        d.handoff = HandoffEvent(from_character=d.prev_id, to_character=sw.to,  # type: ignore[arg-type]
                                 reason=sw.reason, bridge=bridge)
        old_daily = self.registry[state.daily_mate]
        d.situation = flow.apply(state, sw, has_message=bool(d.message), wants_daily="wants_daily" in d.signals.cues)
        d.handoff_from = frm if bridge else None
        if sw.reason == "mate_change":
            d.handoff_from = old_daily if d.situation == "mate_greeting" else None

    # ④ 제안 · 비교표
    def _enrich(self, state: SessionState, d: TurnDraft) -> None:
        char = self.registry[state.active_character]
        if not d.switch:
            d.offer = self._offer_for(state, d.decision)
            if d.offer:
                d.situation = "offer"
        if d.situation == "chat" and not d.offer:
            d.comparison = self._comparison_for(state, d.signals, char, d.decision)

    # ⑤ 맥락 조립 → 생성
    async def _compose(self, state: SessionState, d: TurnDraft) -> None:
        char, sit, frm, sw, offer = self.registry[state.active_character], d.situation, d.handoff_from, d.switch, d.offer
        if sit == "mate_greeting":
            intro = fill_names(char.daily_greeting, frm=frm.name if frm else "")
        elif frm and sw and sw.reason == "daily":
            intro = char.welcome_back
        elif frm and sit == "chat":
            intro = fill_names(char.intro_template(self.rng), frm=frm.name)
        else:
            intro = None
        ctx = TurnContext(
            character=char,
            user_text=d.user_text if sit not in ("entry", "welcome_back", "mate_greeting") else "",
            history=state.recent(self.settings.history_turns),
            route=d.decision,
            names={c.id: c.name for c in self.registry.all()},
            mode=state.mode,
            situation=sit,
            handoff_from=frm if sit in ("chat", "mate_greeting") else None,
            handoff_summary=self._summary(state, d.user_text) if frm else None,
            intro_hint=intro,
            offer_to=self.registry[offer.to_character] if offer else None,
            offer_hint=(fill_names(char.offer_template(offer.urgent, self.rng),
                                   to=self.registry[offer.to_character].name) if offer else None),
            offer_urgent=bool(offer and offer.urgent),
            checklist=state.checklist,
            comparison=d.comparison,
        )
        if sit in ("entry", "welcome_back", "mate_greeting"):
            # 입장 인사는 그 캐릭터 본인 영역 기준으로 쓴다
            ctx.route = RouteDecision(domain=char.domains[0] if sit == "entry" else Domain.SMALLTALK,
                                      confidence=1.0, source="forced")
        elif sw and sw.reason in ("accepted", "direct", "return") and d.decision.domain not in char.domains:
            # 전문 메이트로 넘어왔으면 그 메이트 영역 기준으로 답한다 (예: 'D 검사 끝, 다시 A')
            ctx.route = d.decision.model_copy(update={"domain": char.domains[0], "source": "carry"})
        d.ctx = ctx
        d.turn, d.engine, error = await self._generate(ctx)
        if error:
            d.notes.append(f"LLM 오류로 목업 응답 사용: {error}")

    # ⑥ L4 가드레일
    def _guard(self, state: SessionState, d: TurnDraft) -> None:
        assert d.ctx and d.turn
        guarded = apply_guardrails(d.turn, character=d.ctx.character, route=d.ctx.route, mode=state.mode,
                                   offering=d.offer is not None)
        d.turn = guarded.turn
        d.notes += guarded.notes
        if d.comparison:
            d.notes += products.enforce_numbers(d.turn, d.comparison)

    # ⑦ 카드 정책
    def _attach(self, state: SessionState, d: TurnDraft) -> None:
        assert d.ctx and d.turn
        # 트리거 레이어 ①: 대화 맥락에 맞는 '때 되면 알려줄까?' 구독 제안 후보 (1탭 행동이 있는 종류만)
        if (d.situation == "chat" and not d.offer and d.said
                and not {"fraud_damage", "imminent"} & set(d.decision.risk_tags)):
            d.subscription = self.triggers.detect_offer(state, d.signals, d.ctx.character)
        d.cards, notes = card_policy.arrange(turn=d.turn, route=d.ctx.route, situation=d.situation, offer=d.offer,
                                             comparison=d.comparison, subscription=d.subscription)
        d.notes += notes
        # 실제로 화면에 붙은 구독 제안만 '답 기다리는 중'으로 둔다
        shown = next((c for c in d.cards if isinstance(c, SubscriptionCard)), None)
        state.pending_subscription = SubscriptionOffer(**shown.model_dump(exclude={"type"})) if shown else None

    # ⑧ L5 상태 갱신
    def _commit(self, state: SessionState, d: TurnDraft) -> None:
        assert d.turn
        if d.said:
            state.log("user", d.said)
        if d.handoff and d.handoff.bridge:
            state.log("mate", d.handoff.bridge.bubble, d.prev_id)
        state.log("mate", " ".join(d.turn.reply_bubbles), state.active_character)
        if d.offer:
            state.pending_offer = PendingOffer(offer=d.offer, domain=d.decision.domain, user_text=d.user_text,
                                               turn_index=state.turns_used)
        if d.turn.checklist_add and d.turn.checklist_add not in state.checklist:
            state.checklist.append(d.turn.checklist_add)
        state.add_chemi(state.active_character, d.turn.chemi_delta)
        state.turns_used += 1

    # ================= 단계별 판단 =================

    def _offer_for(self, state: SessionState, decision: RouteDecision) -> HandoffOffer | None:
        if decision.domain not in SPECIALIST_DOMAINS:
            return None
        owner_id = self.registry.owner_of(decision.domain)
        if not owner_id or owner_id == state.active_character:
            return None
        # 서명·클릭 직전이거나 사기 단서가 있으면, 쉬는 중인 영역이어도 긴급으로 다시 띄운다
        urgent = "imminent" in decision.risk_tags or (
            decision.domain == Domain.SECURITY and "fraud_signal" in decision.risk_tags)
        if not urgent:
            if decision.confidence < self.settings.handoff_threshold or state.offer_suppressed(decision.domain):
                return None
        owner = self.registry[owner_id]
        return HandoffOffer(
            to_character=owner_id,  # type: ignore[arg-type]
            area=owner.area,
            area_name=owner.area_name,
            label=f"{josa(owner.name, '이랑')} 같이 보기",
            urgent=urgent,
        )

    def _comparison_for(self, state: SessionState, signals: Signals, char: Character,
                        decision: RouteDecision) -> Comparison | None:
        if not signals.text or "fraud_damage" in decision.risk_tags or decision.domain == Domain.SMALLTALK:
            return None
        kind = products.detect_kind(signals, char.id)
        if not kind:
            return None
        comp = products.build(kind, signals)
        sig = "|".join(v for row in comp.rows for v in row.values)
        last = state.last_comparison
        # 같은 숫자의 같은 표를 4턴 안에 다시 띄우지 않는다 (숫자가 바뀌면 다시 보여줌)
        if last and last.get("kind") == kind and last.get("sig") == sig and state.turns_used - last.get("turn", -99) < 4:
            return None
        state.last_comparison = {"kind": kind, "sig": sig, "turn": state.turns_used}
        return comp

    async def _bridge(self, frm: Character, to: Character, user_text: str, returning: bool = False,
                      handover: bool = False) -> BridgeLine:
        if handover:
            # 일상 메이트 자리 인수인계는 항상 캐릭터별 고정 대사 (짧고 확실하게)
            narr, bubble = split_narration(fill_names(frm.daily_handover, to=to.name))
            return BridgeLine(action_narration=narr, bubble=bubble, sticker_id=frm.bridge_sticker)
        use_llm = self.settings.bridge_mode == "llm" or (self.settings.bridge_mode == "auto" and self.generator.is_live)
        # 복귀·인수인계는 짧은 고정 대사가 자연스러워서 템플릿을 쓴다
        if use_llm and self.generator.is_live and not returning:
            try:
                line = await self.generator.generate_bridge(frm, to, user_text)
                line.sticker_id = frm.valid_sticker(line.sticker_id)
                return line
            except Exception as e:  # 전환 대사는 실패해도 템플릿으로 충분
                log.warning("bridge 생성 실패, 템플릿 사용: %s", e)
        template = frm.bridge_return if returning else frm.bridge_template(to.id, self.rng)
        narr, bubble = split_narration(fill_names(template, to=to.name))
        return BridgeLine(action_narration=narr, bubble=bubble, sticker_id=frm.bridge_sticker)

    async def _generate(self, ctx: TurnContext) -> tuple[MateTurn, str, str | None]:
        try:
            return await self.generator.generate_turn(ctx), self.generator.mode, None
        except Exception as e:
            if not self.fallback:
                raise
            reason = f"{type(e).__name__}: {e}".rstrip(": ")   # ReadTimeout 처럼 메시지가 빈 오류도 종류는 보이게
            log.warning("LLM 호출 실패 (%s)", reason)
            if ctx.situation == "chat" and ctx.user_text and not ctx.handoff_from:
                # 일반 대화: 맥락 없는 목업 대신 '다시 보내줘' + 같은 말 재전송 칩
                return retry_turn(ctx.character, ctx.user_text), f"{self.fallback.mode} (fallback)", reason[:160]
            # 입장 인사·전환 직후 첫 답처럼 정해진 흐름은 목업 대사로 이어간다
            return await self.fallback.generate_turn(ctx), f"{self.fallback.mode} (fallback)", reason[:160]

    async def _notification_turn(self, state: SessionState, req: ChatRequest, send) -> TurnResult:
        n = self.triggers.find(state, req.notification_id)  # type: ignore[arg-type]
        state.log("user", NOTIFICATION_LABEL[req.notification_action])  # type: ignore[index]
        await send("typing", {"character": n.owner})
        turn = self.triggers.handle_action(state, n.id, req.notification_action)  # type: ignore[arg-type]
        state.turns_used += 1
        return self.template_result(state, turn, n)

    def template_result(self, state: SessionState, turn: MateTurn, n: Notification | None = None) -> TurnResult:
        """LLM 을 거치지 않는 템플릿 턴 (알림 열기·알림 칩)."""
        cards, _ = card_policy.arrange(turn=turn, route=SMALLTALK_ROUTE.model_copy(update={"domain": Domain.DAILY_MONEY}))
        return TurnResult(
            active=state.active_character, mode=state.mode, handoff=None, turn=turn, cards=cards,
            return_to=state.return_stack[-1] if state.return_stack else None,
            route=SMALLTALK_ROUTE, notes=[], engine="trigger-template", notification=n,
        )

    def _speaker(self, role: str, character: str | None) -> str:
        if role == "user":
            return "사용자"
        return self.registry[character].name if character else "메이트"

    @staticmethod
    def _summary(state: SessionState, user_text: str) -> str:
        """넘겨줄 맥락. 최근 사용자 발화 2개 (이미 마스킹된 값)."""
        recent_user = [m.text for m in state.context() if m.role == "user"]
        if user_text and (not recent_user or recent_user[-1] != user_text):
            recent_user.append(user_text)
        return " / ".join(recent_user[-2:])[:300]
