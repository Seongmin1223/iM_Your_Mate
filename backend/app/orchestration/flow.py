"""대화 상태 기계. 누가 대화창에 있고(active), 일상/전문 중 어느 모드인지를 정한다.

상태
  DAILY      : 사용자가 고른 일상 메이트와 대화 중
  SPECIALIST : 전문 메이트(A~D)와 상담 중. return_stack 에 바톤터치 전 메이트가 쌓인다

전이 (위에서부터 먼저 검사)
  | 이유        | 언제                                         | 전 → 후                  | return_stack     |
  |-------------|----------------------------------------------|--------------------------|------------------|
  | mate_change | 일상 메이트를 바꿈                           | 어디서든 → DAILY(새 메이트) | 비움             |
  | daily       | 일상 메이트 탭 / '일상으로 돌아갈래' / 주제 이탈 | SPECIALIST → DAILY       | 비움             |
  | return      | '○○한테 돌아가기' (바톤터치 복귀)             | SPECIALIST → SPECIALIST  | 하나 꺼냄         |
  | direct      | 전문 영역 모아보기에서 1탭 입장                | 어디서든 → SPECIALIST     | 전문 중이면 쌓음   |
  | accepted    | '같이 볼래?' 제안을 수락                      | 어디서든 → SPECIALIST     | 전문 중이면 쌓음   |
  | risk        | 사기 피해 정황 (제안 없이 바로)               | 어디서든 → SPECIALIST(D)  | 전문 중이면 쌓음   |

전이가 없으면 그대로 머문다. 다른 전문 영역 신호가 있으면 전환 대신 opt-in 제안만 한다 (orchestrator).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from ..characters.registry import CharacterRegistry
from ..llm.base import Situation
from ..schemas import ChatRequest, Domain, RouteDecision
from ..session import PendingOffer, SessionState
from ..signals import Signals

Reason = Literal["mate_change", "daily", "return", "direct", "accepted", "risk"]


@dataclass(frozen=True)
class Switch:
    to: str
    reason: Reason
    with_bridge: bool = True     # 나가는 메이트가 한마디 하고 넘기는지


def decide(state: SessionState, req: ChatRequest, pending: PendingOffer | None, signals: Signals,
           decision: RouteDecision, registry: CharacterRegistry) -> Switch | None:
    """이번 턴에 전환할지. 표의 순서대로 검사한다."""
    # 사용자가 버튼으로 직접 요청한 전환
    new_mate = req.change_daily_mate
    if new_mate and (new_mate != state.daily_mate or state.mode == "specialist"):
        return Switch(new_mate, "mate_change", with_bridge=new_mate != state.active_character)
    target = req.target_character
    if target:
        if target == state.daily_mate and (state.mode == "specialist" or target != state.active_character):
            return Switch(target, "daily", with_bridge=False)
        if target == state.active_character:
            return None
        if state.return_stack and target == state.return_stack[-1]:
            return Switch(target, "return")
        return Switch(target, "direct")
    if req.accept_offer and pending:
        return Switch(pending.offer.to_character, "accepted")

    # 사기 피해 정황 → D 로 바로
    if "fraud_damage" in decision.risk_tags:
        owner = registry.owner_of(Domain.SECURITY)
        if owner and owner != state.active_character:
            return Switch(owner, "risk")

    # 전문 상담이 끝난 신호 → 일상 메이트로
    #  - '일상으로 돌아갈래' 같은 명시적 요청
    #  - 생활 속 돈 얘기(이체·축의금 등) → 원래 일상 메이트 몫
    #  - 마무리 인사가 아닌 잡담 → 상담 주제를 벗어남
    #  ('고마워' 같은 마무리 인사엔 전문 메이트가 한 번 받아주고 칩으로 복귀를 권한다)
    if state.mode == "specialist" and signals.text:
        drifted = decision.domain == Domain.DAILY_MONEY or (
            decision.domain == Domain.SMALLTALK and "closing" not in signals.cues
            and "term_explain" not in decision.risk_tags)
        if "wants_daily" in signals.cues or drifted:
            return Switch(state.daily_mate, "daily", with_bridge=state.daily_mate != state.active_character)
    return None


def apply(state: SessionState, switch: Switch, *, has_message: bool, wants_daily: bool) -> Situation:
    """전환을 상태에 반영하고, 이번 턴에 새 메이트가 할 말의 종류를 돌려준다."""
    prev = state.active_character
    situation: Situation = "chat"
    if switch.reason == "mate_change":
        state.daily_mate = switch.to
        state.mode, state.return_stack = "daily", []
        situation = "chat" if has_message else "mate_greeting"
    elif switch.reason == "daily":
        state.mode, state.return_stack = "daily", []
        # '돌아갈래'만 했으면 환영 인사, 다른 얘기를 꺼냈으면 그 얘기에 답한다
        situation = "chat" if has_message and not wants_daily else "welcome_back"
    else:
        if switch.reason == "return":
            state.return_stack.pop()
        elif state.mode == "specialist" and prev != switch.to:
            state.return_stack.append(prev)
        state.mode = "specialist"
        if switch.reason == "direct" and not has_message:
            situation = "entry"
    state.active_character = switch.to
    return situation
