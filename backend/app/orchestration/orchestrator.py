"""한 턴의 전체 흐름: L2 진입 통제 → 전환/제안 판단 → L3 생성 → L4 가드레일 → L5 상태 갱신.

'역할 정리 및 분담 기획안(12.11)' 원칙
- 기본은 사용자가 고른 '일상 메이트' 대화창. 순수 수다·용어 통역·생활 속 돈 고민은 일상 메이트가 직접.
- 전문 영역(A~D) 신호가 잡히면 자동 전환하지 않고, 공감 후 '같이 볼래?' 제안(opt-in)만 한다.
  수락하면 전환, 거절하거나 무시하고 다른 말을 하면 그 영역은 일정 턴 동안 다시 권하지 않는다.
- '전문 영역 모아보기'에서 1탭으로 들어오면 바로 전문 메이트 (direct).
- 전문 → 전문 바톤터치 (예: A 전세대출 중 D 계약서 검사) 후에는 원래 메이트로 복귀할 수 있다 (return).
- 예외: 이미 사기 피해 정황이면 제안 없이 바로 D 로 전환 (risk).
"""
from __future__ import annotations

import logging
import random
import time
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

from ..characters.registry import (
    Character, CharacterRegistry, chemi_stage_for, effective_memory_limit, fill_names, josa, split_narration,
)
from ..shop import SHOP_ITEMS
from ..config import Settings
from ..gateway.pii import mask_pii
from ..gateway.quota import estimate_turn_tokens, quota_left, today_kst
from ..gateway.router import detect_character_summon, has_damage, has_fraud_signal, is_closing, route, wants_daily
from ..guardrail.filters import apply_guardrails
from ..journeys import track_journey_from_turn
from ..knowledge.retriever import format_knowledge_blocks, retrieve_knowledge
from ..llm.base import Situation, TurnContext, TurnGenerator
from ..llm.demo import retry_turn
from ..memory.notes import extract_income, extract_memory_drafts, upsert_memory_note
from ..prefill.engine import build_prefill, infer_action_tool, refine_tool
from ..products import compare as products
from ..security_checklist import (
    detect_lease_start, detect_verdict_question, is_active_checklist_turn, step_security_checklist,
)
from ..schemas import (
    SPECIALIST_DOMAINS, BridgeLine, ChatRequest, Comparison, Domain, HandoffContextItem,
    HandoffEvent, HandoffOffer, KnowledgeSource, MateTurn, MemoryNote, MemoryNoteDraft,
    Notification, ProcessingTrace, RouteDecision, TraceKnowledgeItem,
)
from ..triggers.engine import TriggerEngine
from ..session import Message, PendingOffer, SessionState

log = logging.getLogger(__name__)

# SSE 로 프론트에 흘려보내는 진행 이벤트 ('typing' → 입력 중 ... 표시)
EventSink = Callable[[str, dict[str, Any]], Awaitable[None]]

DECLINE_DEFAULT_TEXT = "괜찮아, 지금은 됐어"


@dataclass
class TurnResult:
    active: str
    mode: str
    handoff: HandoffEvent | None
    turn: MateTurn
    offer: HandoffOffer | None
    return_to: str | None
    route: RouteDecision
    notes: list[str]
    engine: str
    notification: Notification | None = None
    memory_saved: list[MemoryNote] = field(default_factory=list)
    knowledge_refs: list[str] = field(default_factory=list)
    knowledge_sources: list[KnowledgeSource] = field(default_factory=list)
    token_cost: int = 0
    token_label: str = ""
    task_grace: bool = False
    newly_unlocked: list[str] = field(default_factory=list)
    comparison: Comparison | None = None
    trace: ProcessingTrace | None = None


def _has_talk(state: SessionState) -> bool:
    """마지막 '새 대화' 이후 사용자가 한 마디라도 했는지."""
    return any(m.role == "user" for m in state.context())


@dataclass
class _Switch:
    to: str
    reason: str            # accepted | direct | return | daily | risk
    with_bridge: bool = True


_DOMAIN_HANDOFF_REASON: dict[Domain, str] = {
    Domain.CREDIT: "대출·주거자금·신용 조건은 전문 영역(A)에서 기준과 절차를 정확히 정리할 수 있어요.",
    Domain.SPENDING: "카드·청년지원금·세액공제·환전 조건은 전문 영역(B)에서 빠짐없이 비교할 수 있어요.",
    Domain.ASSET: "적금 유지·중도해지 손실·만기 자금 설계는 전문 영역(C)에서 차분히 따져볼 수 있어요.",
    Domain.SECURITY: "계약서·의심 문자·보안 점검은 전문 영역(D)의 체크리스트와 공공 검증 안내가 필요해요.",
}

_MEMORY_KEY_LABELS: dict[str, str] = {
    "profile.region": "거주 지역",
    "housing.rent_amount": "월세",
    "housing.rent_day": "출금일",
    "housing.deposit": "목표 보증금",
    "housing.move_plan": "현재 상황",
    "goal.saving_target": "저축 목표",
    "goal.savings_keep": "적금 고민",
    "schedule.payday": "월급날",
    "schedule.travel": "여행 일정",
    "spending.travel_budget": "여행 예산",
}


def _handoff_reason(domain: Domain, urgent: bool) -> str:
    if urgent:
        return "서명·클릭 직전 위험 신호가 감지되어 전문 영역(D)에서 먼저 안전 점검이 필요해요."
    return _DOMAIN_HANDOFF_REASON.get(domain, "전문 상담이 필요한 주제로 보여 연결을 제안해요.")


def _build_handoff_items(
    memory_notes: list[MemoryNote],
    masked_text: str,
) -> list[HandoffContextItem]:
    items: list[HandoffContextItem] = []
    seen_keys: set[str] = set()
    # 소득·연봉은 장기 기억에 저장하지 않고 이번 대화(ephemeral=True)로만 인수인계한다
    income = extract_income(masked_text)
    if income:
        items.append(HandoffContextItem(
            key="chat.income", label="연 소득", value=income,
            source="chat_context", ephemeral=True,
        ))
        seen_keys.add("chat.income")
    for note in memory_notes:
        if note.key in seen_keys:
            continue
        label = _MEMORY_KEY_LABELS.get(note.key, note.category)
        value = (note.value or note.summary).strip()
        if not value:
            continue
        items.append(HandoffContextItem(
            key=note.key, label=label, value=value,
            source="memory_note", ephemeral=False,
        ))
        seen_keys.add(note.key)
        if len(items) >= 6:
            break
    return items


class Orchestrator:
    def __init__(self, settings: Settings, registry: CharacterRegistry, generator: TurnGenerator,
                 fallback: TurnGenerator | None = None, rng: random.Random | None = None) -> None:
        self.settings = settings
        self.registry = registry
        self.generator = generator
        self.fallback = fallback
        self.rng = rng or random.Random()
        self.triggers = TriggerEngine(registry, reoffer_cooldown_turns=settings.trigger_reoffer_cooldown_turns)

    # ---------- 판단 ----------

    def _switch_for_request(self, state: SessionState, req: ChatRequest,
                            pending: PendingOffer | None) -> _Switch | None:
        new_mate = req.change_daily_mate
        if new_mate and (new_mate != state.daily_mate or state.mode == "specialist"):
            # 일상 메이트 변경: 지금 누구와 있든 새 메이트가 맞이하는 일상 대화창으로
            # 아직 나눈 대화가 없으면 인수인계 대사 없이 새 메이트 인사로만 시작한다
            return _Switch(new_mate, "mate_change",
                           with_bridge=new_mate != state.active_character and _has_talk(state))
        target = req.target_character
        if target:
            if target == state.daily_mate and (state.mode == "specialist" or target != state.active_character):
                return _Switch(target, "daily", with_bridge=False)
            if target == state.active_character:
                return None
            if state.return_stack and target == state.return_stack[-1]:
                return _Switch(target, "return")
            return _Switch(target, "direct")
        if req.accept_offer and pending:
            return _Switch(pending.offer.to_character, "accepted")
        return None

    def _end_specialist(self, state: SessionState, decision: RouteDecision, text: str) -> _Switch | None:
        """전문 상담이 끝난 신호면 일상 메이트로 돌려보낸다.

        - '일상으로 돌아갈래' 같은 명시적 요청
        - 생활 속 돈 얘기(이체·축의금 등) → 원래 일상 메이트 몫
        - 마무리 인사가 아닌 잡담 → 상담 주제를 벗어남
        '고마워' 같은 마무리 인사엔 전문 메이트가 한 번 받아주고 칩으로 복귀를 권한다.
        """
        if state.mode != "specialist" or not text:
            return None
        explicit = wants_daily(text)
        if not explicit and state.active_character == "kkeokjeong" and (
            is_active_checklist_turn(state.security_checklist, text)
            or detect_lease_start(text)
            or detect_verdict_question(text)
        ):
            return None
        drifted = decision.domain == Domain.DAILY_MONEY or (
            decision.domain == Domain.SMALLTALK and not is_closing(text)
            and "term_explain" not in decision.risk_tags)
        if not (explicit or drifted):
            return None
        return _Switch(state.daily_mate, "daily", with_bridge=state.daily_mate != state.active_character)

    def _risk_switch(self, state: SessionState, decision: RouteDecision) -> _Switch | None:
        if "fraud_damage" not in decision.risk_tags:
            return None
        owner = self.registry.owner_of(Domain.SECURITY)
        return _Switch(owner, "risk") if owner and owner != state.active_character else None

    def _summon_switch(self, state: SessionState, summoned: str | None) -> _Switch | None:
        """사용자가 '우디 불러줘'처럼 특정 메이트를 직접 호명하면 즉시 바톤터치한다."""
        if not summoned or summoned == state.active_character or summoned not in self.registry:
            return None
        if summoned == state.daily_mate and state.mode == "specialist":
            return _Switch(summoned, "daily", with_bridge=True)
        if state.return_stack and summoned == state.return_stack[-1]:
            return _Switch(summoned, "return", with_bridge=True)
        return _Switch(summoned, "direct", with_bridge=True)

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
            reason=_handoff_reason(decision.domain, urgent),
        )

    # ---------- 생성 ----------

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
        started = time.perf_counter()
        n = self.triggers.find(state, req.notification_id)  # type: ignore[arg-type]
        label = {"proceed": "바로 진행", "later": "나중에", "stop": "그만 알려줘"}[req.notification_action]  # type: ignore[index]
        state.history.append(Message(role="user", text=label))
        await send("typing", {"character": n.owner})
        today = today_kst()
        before_left = quota_left(state, self.settings, today=today)
        token_cost, token_label = estimate_turn_tokens(
            domain=Domain.SMALLTALK, situation="chat", notification_action=req.notification_action,
        )
        state.record_turn(today, tokens=token_cost)
        turn = self.triggers.handle_action(state, n.id, req.notification_action)  # type: ignore[arg-type]
        if turn.tool_call and turn.tool_call.prefill is None:
            turn.tool_call.prefill = build_prefill(
                turn.tool_call.name, memory_notes=state.memory_notes, slots=n.slots,
            )
        route_dec = RouteDecision(domain=Domain.SMALLTALK, confidence=1.0, source="forced")
        trace = (
            ProcessingTrace(
                masked_input=label,
                pii_detected=[],
                route=route_dec,
                from_character=state.active_character,  # type: ignore[arg-type]
                to_character=state.active_character,  # type: ignore[arg-type]
                mode=state.mode,  # type: ignore[arg-type]
                switch_reason=None,
                situation="notification_action",
                knowledge_cards=[],
                guardrail_notes=[],
                engine="trigger-template",
                llm_calls=0,
                input_tokens=None,
                output_tokens=None,
                latency_ms=int((time.perf_counter() - started) * 1000),
            )
            if req.debug else None
        )
        return TurnResult(
            active=state.active_character, mode=state.mode, handoff=None, turn=turn, offer=None,
            return_to=state.return_stack[-1] if state.return_stack else None,
            route=route_dec,
            notes=[], engine="trigger-template", notification=n,
            token_cost=token_cost, token_label=token_label,
            task_grace=(before_left == 0),
            trace=trace,
        )

    @staticmethod
    def _summary(state: SessionState, user_text: str) -> str:
        """넘겨줄 맥락. 최근 사용자 발화 2개 (이미 마스킹된 값)."""
        recent_user = [m.text for m in state.context() if m.role == "user"]
        if user_text and (not recent_user or recent_user[-1] != user_text):
            recent_user.append(user_text)
        return " / ".join(recent_user[-2:])[:300]

    # ---------- 한 턴 ----------

    async def run_turn(self, state: SessionState, req: ChatRequest, emit: EventSink | None = None) -> TurnResult:
        started = time.perf_counter()
        llm_calls = 0
        in_tokens = 0
        out_tokens = 0
        usage_seen = False

        def add_usage() -> None:
            nonlocal in_tokens, out_tokens, usage_seen
            u = getattr(self.generator, "last_usage", None)
            if isinstance(u, tuple) and len(u) == 2 and all(isinstance(x, int) for x in u):
                in_tokens += u[0]
                out_tokens += u[1]
                usage_seen = True

        async def tracked_classify(text: str, context: str = "") -> tuple[Domain, float] | None:
            nonlocal llm_calls
            llm_calls += 1
            try:
                return await self.generator.classify(text, context)
            finally:
                add_usage()

        async def send(event: str, data: dict[str, Any]) -> None:
            if emit:
                await emit(event, data)

        # 알림에서 이어진 대화의 칩 ([바로 진행]/[나중에]/[그만 알려줘]) → LLM 없이 템플릿으로 처리
        if req.notification_id and req.notification_action:
            return await self._notification_turn(state, req, send)

        notes: list[str] = []
        pending = state.pending_offer
        message = req.message.strip()
        if req.decline_offer and not message:
            message = DECLINE_DEFAULT_TEXT

        # 1) 제안 처리: 수락이 아니면 거절·무시로 보고 그 영역은 쉬게 한다 (메이트 변경은 제외)
        if pending and not req.accept_offer and not req.change_daily_mate:
            state.suppress(pending.domain, self.settings.offer_cooldown_turns)
            notes.append(f"{pending.offer.area} 영역 제안을 {'거절' if req.decline_offer else '넘김'} → "
                         f"{self.settings.offer_cooldown_turns}턴 동안 재권유 안 함")
        state.pending_offer = None

        # 2) L2: 마스킹 + 라우팅 (수락 시에는 제안 당시 발화를 이어서 답한다)
        carried = pending if (req.accept_offer and pending) else None
        masked = mask_pii(message)
        user_text = masked.text or (carried.user_text if carried else "")
        if carried and not masked.text:
            decision = RouteDecision(domain=carried.domain, confidence=1.0, source="carry")
        elif user_text:
            classifier = tracked_classify if self.generator.is_live else None
            context = "\n".join(
                f"{'사용자' if m.role == 'user' else self.registry[m.character].name if m.character else '메이트'}: {m.text}"
                for m in state.recent(1))
            decision = await route(user_text, classifier=classifier, context=context,
                                   mode=self.settings.classify_mode, llm_below=self.settings.llm_classify_below)
        else:
            decision = RouteDecision(domain=Domain.SMALLTALK, confidence=1.0, source="forced")
        if masked.found:
            decision.risk_tags.extend(f"pii:{k}" for k in masked.found)
            notes.insert(0, f"개인정보로 보이는 값({', '.join(masked.found)})을 가리고 전달함")
        # D 와 사기 얘기 중이면 '돈 보냈어'만 와도 피해 정황으로 본다
        recent_text = " ".join(m.text for m in state.recent(2))
        if (Domain.SECURITY in self.registry[state.active_character].domains and has_damage(user_text)
                and has_fraud_signal(recent_text + " " + user_text)
                and "fraud_damage" not in decision.risk_tags):
            decision.risk_tags.append("fraud_damage")

        # 3) 전환 판단 (unified 실험 모드는 동일 LLM·지식·도구로 역할 전환 없이 통합 상담)
        unified = req.experiment_mode == "unified"
        summoned = None if unified else detect_character_summon(masked.text)
        switch = None if unified else (
            self._switch_for_request(state, req, pending)
            or self._risk_switch(state, decision)
            or self._summon_switch(state, summoned)
            or (None if summoned == state.active_character else self._end_specialist(state, decision, masked.text))
        )
        prev_id = state.active_character
        handoff: HandoffEvent | None = None
        handoff_from: Character | None = None
        situation: Situation = "chat"

        if switch:
            frm, to = self.registry[prev_id], self.registry[switch.to]
            bridge = None
            if switch.with_bridge and switch.to != prev_id:
                await send("typing", {"character": prev_id})
                use_llm_bridge = (
                    (self.settings.bridge_mode == "llm" or (self.settings.bridge_mode == "auto" and self.generator.is_live))
                    and self.generator.is_live
                    and switch.reason not in ("return", "daily", "mate_change")
                )
                if use_llm_bridge:
                    llm_calls += 1
                bridge = await self._bridge(frm, to, user_text, returning=switch.reason in ("return", "daily"),
                                            handover=switch.reason == "mate_change")
                if use_llm_bridge:
                    add_usage()
                await send("bridge", {"from_character": prev_id, "to_character": switch.to,
                                      "reason": switch.reason, "bridge": bridge.model_dump()})
            handoff = HandoffEvent(from_character=prev_id, to_character=switch.to,  # type: ignore[arg-type]
                                   reason=switch.reason, bridge=bridge)  # type: ignore[arg-type]
            handoff_from = frm if bridge else None

            if switch.reason == "mate_change":
                old_mate = self.registry[state.daily_mate]
                state.daily_mate = switch.to
                state.mode, state.return_stack, state.task_turns = "daily", [], 0
                situation = "chat" if message else "mate_greeting"
                handoff_from = old_mate if situation == "mate_greeting" and bridge else None
            elif switch.reason == "daily":
                state.mode, state.return_stack, state.task_turns = "daily", [], 0
                # '돌아갈래'만 했으면 환영 인사, 다른 얘기를 꺼냈으면 그 얘기에 답한다
                situation = "chat" if message and not wants_daily(message) else "welcome_back"
            else:
                if switch.reason == "return":
                    state.return_stack.pop()
                elif state.mode == "specialist" and prev_id != switch.to:
                    state.return_stack.append(prev_id)
                if state.mode != "specialist" or prev_id != switch.to:
                    state.task_turns = 0
                state.mode = "specialist"
                if switch.reason == "direct" and not message:
                    situation = "entry"
            state.active_character = switch.to
            if switch.to != "kkeokjeong":
                state.security_checklist = None
        if "fraud_damage" in decision.risk_tags:
            state.security_checklist = None

        char = self.registry[state.active_character]

        # 4) 전환이 없으면, 다른 전문 영역 신호에 대해 opt-in 제안을 할지 (unified 모드는 제안 생략)
        offer = None if (switch or unified) else self._offer_for(state, decision)
        if offer:
            situation = "offer"

        handoff_summary = None
        if handoff_from:
            if req.accept_offer and req.handoff_context is not None:
                cleaned_items = [mask_pii(str(x).strip()).text for x in req.handoff_context if str(x).strip()]
                handoff_summary = " / ".join(x for x in cleaned_items if x)[:300] or None
            else:
                handoff_summary = self._summary(state, user_text)
        ctx = TurnContext(
            character=char,
            user_text=user_text if situation not in ("entry", "welcome_back", "mate_greeting") else "",
            history=state.recent(self.settings.history_turns),
            route=decision,
            names={c.id: c.name for c in self.registry.all()},
            mode=state.mode,
            situation=situation,
            handoff_from=handoff_from if situation in ("chat", "mate_greeting") else None,
            handoff_summary=handoff_summary,
            intro_hint=(fill_names(char.daily_greeting, frm=handoff_from.name if handoff_from else None)
                        if situation == "mate_greeting"
                        else char.welcome_back if handoff_from and switch and switch.reason == "daily"
                        else fill_names(char.intro_template(self.rng), frm=handoff_from.name)
                        if handoff_from and situation == "chat" else None),
            offer_to=self.registry[offer.to_character] if offer else None,
            offer_hint=(fill_names(char.offer_template(offer.urgent, self.rng),
                                   to=self.registry[offer.to_character].name) if offer else None),
            offer_urgent=bool(offer and offer.urgent),
            checklist=state.checklist,
            memory_notes=list(state.memory_notes),
            chemi_score=state.chemi.get(char.id, 0),
        )
        if situation in ("entry", "welcome_back", "mate_greeting"):
            # 입장 인사는 그 캐릭터 본인 영역 기준으로 쓴다
            ctx.route = RouteDecision(domain=char.domains[0] if situation == "entry" else Domain.SMALLTALK,
                                      confidence=1.0, source="forced")
        elif switch and switch.reason in ("accepted", "direct", "return") and decision.domain not in char.domains:
            # 전문 메이트로 넘어왔으면 그 메이트 영역 기준으로 답한다 (예: 'D 검사 끝, 다시 A')
            ctx.route = decision.model_copy(update={"domain": char.domains[0], "source": "carry"})

        # iM꺽정 1단계 임대차 공적 체크리스트: 상태 전이는 결정론적으로 처리하고 Live/Demo 공통 지시 전달
        sec_step = None
        if (situation == "chat" and not offer and char.id == "kkeokjeong"
                and "fraud_damage" not in decision.risk_tags):
            state.security_checklist, sec_step = step_security_checklist(state.security_checklist, user_text)
            if sec_step:
                ctx.security_directive = sec_step.directive
                ctx.security_demo_turn = sec_step.demo_turn
                if ctx.route.domain != Domain.SECURITY:
                    ctx.route = ctx.route.model_copy(update={"domain": Domain.SECURITY, "source": "forced"})

        # 핵심 시나리오 검증 금융 지식 팩 검색·주입 (경량 Mini-RAG)
        cards = retrieve_knowledge(
            ctx.route.domain,
            ctx.user_text,
            memory_notes=state.memory_notes,
            risk_tags=ctx.route.risk_tags,
        )
        ctx.knowledge_blocks = format_knowledge_blocks(cards)
        knowledge_refs = [card.id for card in cards]
        knowledge_sources = [
            KnowledgeSource(
                id=card.id,
                title=card.title,
                as_of=card.as_of,
                source_name=card.source_name,
                source_url=card.source_url,
                review_status=card.review_status,
                applicable_conditions=list(card.applicable_conditions),
                caution=card.caution,
                memory_inputs=[
                    n.summary for n in state.memory_notes if n.key in card.memory_keys
                ],
            )
            for card in cards
        ]

        # 시나리오 ② 적금 해지 고민: 숫자는 계산 엔진이 만들고 모델은 그 사실만 말로 옮긴다
        comparison = (products.detect(user_text, char.id)
                      if situation == "chat" and not offer and "fraud_damage" not in decision.risk_tags else None)
        if comparison:
            ctx.knowledge_blocks = [*ctx.knowledge_blocks, products.facts_block(comparison)]

        await send("typing", {"character": char.id})
        if self.generator.is_live:
            llm_calls += 1
        raw_turn, engine, error = await self._generate(ctx)
        if self.generator.is_live:
            add_usage()
        guarded = apply_guardrails(
            raw_turn, character=char, route=ctx.route, mode=state.mode,
            offering=offer is not None,
            user_text=ctx.user_text,
            chemi_score=ctx.chemi_score,
            decline_context=bool(req.decline_offer),
        )
        notes += guarded.notes
        if error:
            notes.append(f"LLM 오류로 목업 응답 사용: {error}")
        turn = guarded.turn
        if sec_step and sec_step.checklist_add and not turn.checklist_add:
            turn.checklist_add = sec_step.checklist_add
        if comparison:
            notes += products.enforce_numbers(turn, comparison)
        # 트리거 레이어 ①: 대화 맥락에 맞는 '때 되면 알려줄까?' 구독 제안 (1탭 행동이 있는 종류만)
        state.pending_subscription = None
        if (situation == "chat" and not offer and masked.text and "fraud_damage" not in decision.risk_tags
                and not decision.risk_tags.count("imminent")):
            sub_offer = self.triggers.detect_offer(state, masked.text, char)
            if sub_offer:
                turn.subscription_offer = sub_offer
                state.pending_subscription = sub_offer
        if situation == "entry":
            turn.handoff_cta = "none"  # 입장 인사에는 실행 버튼을 달지 않는다

        # 5) L5 상태 갱신 (원문이 아닌 마스킹된 텍스트만 저장)
        memory_saved: list[MemoryNote] = []
        rule_drafts = extract_memory_drafts(masked.text) if masked.text else []
        drafts = list(rule_drafts)
        if turn.memory_note:
            # 규칙 추출로 이미 같은 값들이 저장됐다면 중복 합본 LLM 메모는 건너뛴다
            rule_vals = {d.value for d in rule_drafts if d.value}
            overlap = sum(1 for v in rule_vals if v and v.replace(" ", "") in turn.memory_note.summary.replace(" ", ""))
            if not (rule_drafts and overlap >= 2):
                drafts.append(turn.memory_note)
        if comparison:
            # 금액 없이 '무엇을 고민 중인지'만 남긴다 (만기 알림·다음 대화가 이어받는 맥락)
            drafts.append(MemoryNoteDraft(category="goal", key="goal.savings_keep",
                                          summary="세븐적금 만기 전 해지 고민 (급전 대안 비교함)",
                                          value="세븐적금 유지 고민"))
        mem_cap = effective_memory_limit(self.settings.memory_max_notes, state.chemi)
        for draft in drafts:
            saved_note = upsert_memory_note(
                state.memory_notes,
                draft,
                source_character=char.id,  # type: ignore[arg-type]
                turn=state.turns_used,
                max_notes=mem_cap,
            )
            if saved_note and all(x.id != saved_note.id for x in memory_saved):
                memory_saved.append(saved_note)

        # 제안 카드의 인수인계 요약: 방금 저장된 비민감 기억 + 이번 대화 일시 조건(소득 등 비저장) 반영
        if offer:
            offer.context_items = _build_handoff_items(state.memory_notes, masked.text)

        # 자연어 송금·저축·환전 등 실행 요청인데 LLM이 tool_call을 누락한 경우 안전하게 보강
        if (turn.tool_call is None and situation == "chat" and not offer
                and "fraud_damage" not in decision.risk_tags):
            inferred = infer_action_tool(user_text, " ".join(turn.reply_bubbles))
            if inferred is not None:
                turn.tool_call = inferred

        # 한 번 낸 돈 N빵은 모임통장보다 가벼운 '나에게 송금 요청'으로
        if situation == "chat":
            turn.tool_call = refine_tool(turn.tool_call, user_text)

        # 실행 도구가 있으면 L6 목 뱅킹 데이터 + L5 기억 노트로 사전 입력(Pre-fill) 채우기
        if turn.tool_call and turn.tool_call.prefill is None:
            turn.tool_call.prefill = build_prefill(
                turn.tool_call.name,
                memory_notes=state.memory_notes,
                user_text=user_text,
            )

        if masked.text:
            state.history.append(Message(role="user", text=masked.text))
        if handoff and handoff.bridge:
            state.history.append(Message(role="mate", text=handoff.bridge.bubble, character=prev_id))
        state.history.append(Message(role="mate", text=" ".join(turn.reply_bubbles), character=char.id))
        if offer:
            state.pending_offer = PendingOffer(offer=offer, domain=decision.domain, user_text=user_text,
                                               turn_index=state.turns_used)
        if turn.checklist_add and turn.checklist_add not in state.checklist:
            state.checklist.append(turn.checklist_add)
        track_journey_from_turn(
            state.journeys,
            domain=ctx.route.domain,
            user_text=masked.text,
            tool_name=turn.tool_call.name if turn.tool_call else None,
            cta=turn.handoff_cta,
        )
        before_chemi = state.chemi.get(char.id, 0)
        before_lv, _, _ = chemi_stage_for(before_chemi)
        state.add_chemi(char.id, turn.chemi_delta)
        after_chemi = state.chemi.get(char.id, 0)
        after_lv, _, _ = chemi_stage_for(after_chemi)
        newly_unlocked: list[str] = []
        if after_lv > before_lv:
            if before_lv < 2 <= after_lv:
                newly_unlocked.append(f"{char.name} '졸림' 표정 해금")
            if before_lv < 3 <= after_lv:
                newly_unlocked.append(f"{char.name} '녹초' 표정 해금")
            for it in SHOP_ITEMS:
                if it.kind == "costume" and it.character == char.id and it.chemi_required > 0:
                    if before_chemi < it.chemi_required <= after_chemi:
                        newly_unlocked.append(f"코스튬 '{it.name}' 무료 해금")
        today = today_kst()
        before_left = quota_left(state, self.settings, today=today)
        token_cost, token_label = estimate_turn_tokens(
            domain=ctx.route.domain,
            situation=situation,
            risk_tags=ctx.route.risk_tags,
            has_tool=turn.tool_call is not None,
            handoff_cta=turn.handoff_cta,
            has_knowledge=bool(knowledge_refs),
            task_step=state.task_turns if state.mode == "specialist" else 0,
        )
        state.record_turn(today, tokens=token_cost)
        if state.mode == "specialist" and situation == "chat":
            state.task_turns += 1
        after_left = quota_left(state, self.settings, today=today)
        task_grace = bool(
            after_left == 0 and (before_left == 0 or state.mode == "specialist")
        )

        trace = (
            ProcessingTrace(
                masked_input=masked.text,
                pii_detected=list(masked.found),
                route=ctx.route,
                from_character=prev_id,  # type: ignore[arg-type]
                to_character=char.id,  # type: ignore[arg-type]
                mode=state.mode,  # type: ignore[arg-type]
                switch_reason=(switch.reason if switch else None),
                situation=situation,
                knowledge_cards=[
                    TraceKnowledgeItem(id=c.id, title=c.title, domain=c.domain.value) for c in cards
                ],
                guardrail_notes=list(notes),
                engine=engine,
                llm_calls=llm_calls,
                input_tokens=(in_tokens if usage_seen else None),
                output_tokens=(out_tokens if usage_seen else None),
                latency_ms=int((time.perf_counter() - started) * 1000),
            )
            if req.debug else None
        )
        return TurnResult(
            active=char.id, mode=state.mode, handoff=handoff, turn=turn, offer=offer,
            return_to=state.return_stack[-1] if state.return_stack else None,
            route=decision, notes=notes, engine=engine,
            memory_saved=memory_saved, knowledge_refs=knowledge_refs,
            knowledge_sources=knowledge_sources,
            token_cost=token_cost, token_label=token_label, task_grace=task_grace,
            newly_unlocked=newly_unlocked, comparison=comparison, trace=trace,
        )
