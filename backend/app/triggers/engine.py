"""대화 맥락 연동형 캐릭터 트리거 레이어 (1단계).

① 대화 내 구독 생성   detect_offer → accept / decline
② 결정 순간 감지      simulate (시연용 상황 발생 → 구독한 종류만 알림 생성)
③ 캐릭터 매핑         구독을 제안한 캐릭터가 알림 발송 주체
⑥ 대화창 직행·1탭 실행 open → handle_action(proceed / later / stop)

문구는 전부 catalog.yaml 의 사전 정의된 캐릭터별 고정 템플릿 + 슬롯 치환이다
(금융 연결 문구는 LLM 자유 생성을 거치지 않으며, 상용화 시 상품·준법 부서 심의가 필요하다).
"""
from __future__ import annotations

import re
import time
import uuid
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
import yaml

from ..characters.registry import Character, CharacterRegistry
from ..schemas import MateTurn, Notification, Subscription, SubscriptionOffer, ToolCall, TriggerEvent
from ..session import Message, SessionState

CATALOG_PATH = Path(__file__).parent / "catalog.yaml"

_RESUBSCRIBE_RE = re.compile(
    r"(다시\s*(알려\s*줘|알려\s*줄|알림|구독|받아|받을|켜\s*줘|설정|신청)|"
    r"알림\s*(다시|재구독|켜\s*줘|받을래|신청|설정|해\s*줘)|재구독)"
)
_RESUBSCRIBE_NEG_RE = re.compile(r"(안\s*받|싫|끄|꺼|중단|해제|보내지\s*마|그만|안\s*할)")


def is_explicit_resubscribe(text: str) -> bool:
    """고객이 유예 중에도 알림 재구독·재알림 설정을 명시적으로 요청했는지 판별한다."""
    return bool(text and _RESUBSCRIBE_RE.search(text) and not _RESUBSCRIBE_NEG_RE.search(text))


class _Slots(dict):
    def __missing__(self, key: str) -> str:   # 빠진 슬롯은 그대로 남겨 눈에 띄게
        return "{" + key + "}"


def fill(template: str, slots: dict[str, str]) -> str:
    return template.format_map(_Slots(slots))


@dataclass(frozen=True)
class Kind:
    id: str
    title: str
    category: str
    tone: str
    detect_any: tuple[str, ...]
    detect_all: tuple[tuple[str, ...], ...]
    offer: dict[str, str]
    event_id: str
    event_label: str
    event_slots: dict[str, str]
    push: dict[str, str]
    reveal: str
    action_tool: str
    action_summary: str

    def voice(self, table: dict[str, str], character_id: str) -> str:
        return table.get(character_id) or table["default"]

    def matches(self, text: str) -> bool:
        t = text.lower()
        if self.detect_any and any(k in t for k in self.detect_any):
            return True
        return bool(self.detect_all) and all(any(k in t for k in group) for group in self.detect_all)


@lru_cache(maxsize=1)
def load_catalog() -> tuple[dict[str, Kind], dict[str, dict[str, str]]]:
    raw = yaml.safe_load(CATALOG_PATH.read_text(encoding="utf-8"))
    kinds: dict[str, Kind] = {}
    for kid, k in raw["kinds"].items():
        if not k.get("action", {}).get("tool"):
            raise ValueError(f"{kid}: 1탭 후속 행동(action)이 없는 알림은 정의할 수 없음")
        det = k.get("detect", {})
        kinds[kid] = Kind(
            id=kid, title=k["title"], category=k["category"], tone=k["tone"],
            detect_any=tuple(det.get("any", [])),
            detect_all=tuple(tuple(g) for g in det.get("all_of", [])),
            offer=k["offer"], event_id=k["event"]["id"], event_label=k["event"]["label"],
            event_slots={kk: str(v) for kk, v in k["event"].get("slots", {}).items()},
            push=k["push"], reveal=k["reveal"],
            action_tool=k["action"]["tool"], action_summary=k["action"]["summary"],
        )
    return kinds, raw["replies"]


class TriggerEngine:
    def __init__(self, registry: CharacterRegistry, reoffer_cooldown_turns: int = 6) -> None:
        self.registry = registry
        self.reoffer_cooldown_turns = max(0, int(reoffer_cooldown_turns))
        self.kinds, self.replies = load_catalog()

    # ---------- ① 대화 내 구독 ----------

    def detect_offer(self, state: SessionState, text: str, character: Character) -> SubscriptionOffer | None:
        """이 대화에서 구독 의사를 물을 알림 종류가 있는지 확인한다.

        - 이미 구독 중인 종류는 다시 제안하지 않는다.
        - 거절·중단 후 유예 중인 종류는 자동 재제안을 제한하되, 고객이 명시적으로 재구독을 요청하면 다시 제안한다.
        - 유예기간이 지나더라도 자동으로 구독되거나 발송되지 않고, 관련 상황이 다시 발생했을 때만 구독 의사를 묻는다.
        """
        subscribed = {s.kind for s in state.subscriptions}
        explicit = is_explicit_resubscribe(text)
        for kind in self.kinds.values():
            if kind.id in subscribed or not kind.matches(text):
                continue
            if not explicit and state.trigger_suppressed(kind.id):
                continue
            return SubscriptionOffer(kind=kind.id, title=kind.title,
                                     question=kind.voice(kind.offer, character.id),
                                     owner=character.id)  # type: ignore[arg-type]
        return None

    def accept(self, state: SessionState) -> tuple[Subscription, str]:
        offer = state.pending_subscription
        if offer is None:
            raise LookupError("수락할 구독 제안이 없음")
        memo = " / ".join(m.text for m in state.context() if m.role == "user")[-200:]
        sub = Subscription(id=uuid.uuid4().hex[:10], kind=offer.kind, title=offer.title, owner=offer.owner,
                           memo=memo, created_turn=state.turns_used)
        state.subscriptions.append(sub)
        state.clear_trigger_cooldown(offer.kind)
        state.pending_subscription = None
        reply = self._reply("accepted", offer.owner)
        state.history.append(Message(role="mate", text=reply, character=offer.owner))
        return sub, reply

    def decline(self, state: SessionState) -> None:
        if state.pending_subscription:
            state.suppress_trigger(state.pending_subscription.kind, self.reoffer_cooldown_turns)
            state.pending_subscription = None

    def unsubscribe(self, state: SessionState, sub_id: str | None = None, *, apply_cooldown: bool = False) -> int:
        before = len(state.subscriptions)
        removed_kinds = [s.kind for s in state.subscriptions if sub_id is None or s.id == sub_id]
        state.subscriptions = [s for s in state.subscriptions if sub_id is not None and s.id != sub_id]
        if apply_cooldown and sub_id is not None:
            for kind in removed_kinds:
                state.suppress_trigger(kind, self.reoffer_cooldown_turns)
        return before - len(state.subscriptions)

    # ---------- ② 결정 순간 (시연용 상황 발생) ----------

    def events(self) -> list[TriggerEvent]:
        return [TriggerEvent(id=k.event_id, label=k.event_label, kind=k.id, title=k.title) for k in self.kinds.values()]

    def simulate(self, state: SessionState, event_id: str) -> list[Notification]:
        """상황이 생겼을 때 그 종류를 구독한 경우에만 알림을 만든다 (구독 없으면 아무것도 안 보냄)."""
        kind = next((k for k in self.kinds.values() if k.event_id == event_id), None)
        if kind is None:
            raise LookupError(f"알 수 없는 상황: {event_id}")
        made: list[Notification] = []
        for sub in [s for s in state.subscriptions if s.kind == kind.id]:
            # ③ 구독을 제안한 캐릭터가 그대로 발송 주체
            n = Notification(id=uuid.uuid4().hex[:10], subscription_id=sub.id, kind=kind.id, title=kind.title,
                             owner=sub.owner, tone=kind.tone,  # type: ignore[arg-type]
                             text=fill(kind.voice(kind.push, sub.owner), kind.event_slots),
                             slots=dict(kind.event_slots), created_at=time.time())
            state.notifications.append(n)
            made.append(n)
        return made

    # ---------- ⑥ 대화창 직행 · 1탭 실행 ----------

    def find(self, state: SessionState, nid: str) -> Notification:
        n = next((x for x in state.notifications if x.id == nid), None)
        if n is None:
            raise LookupError("알림 없음")
        return n

    def open(self, state: SessionState, nid: str) -> MateTurn:
        """알림 클릭 → 그 캐릭터 대화창. 알림 문구가 캐릭터의 첫 말풍선이 된다."""
        n = self.find(state, nid)
        n.status = "opened"
        owner = self.registry[n.owner]
        state.active_character = n.owner
        state.mode = "daily" if n.owner == state.daily_mate else "specialist"
        state.pending_offer = None
        state.history.append(Message(role="mate", text=n.text, character=n.owner))
        return MateTurn(action_narration="", sticker_id=owner.default_sticker, reply_bubbles=[n.text])

    def handle_action(self, state: SessionState, nid: str, action: str) -> MateTurn:
        n = self.find(state, nid)
        kind = self.kinds[n.kind]
        owner = self.registry[n.owner]
        sub = next((s for s in state.subscriptions if s.id == n.subscription_id), None)
        if action == "proceed":
            n.status = "done"
            if sub:
                sub.ignored = 0
            turn = MateTurn(sticker_id=owner.default_sticker,
                            reply_bubbles=[self._reply("proceed", n.owner), fill(kind.reveal, n.slots)],
                            tool_call=ToolCall(name=kind.action_tool,  # type: ignore[arg-type]
                                               summary=fill(kind.action_summary, n.slots)))
        elif action == "later":
            n.status = "later"
            if sub:
                sub.ignored += 1
            turn = MateTurn(sticker_id=owner.default_sticker, reply_bubbles=[self._reply("later", n.owner)])
        else:  # stop
            n.status = "stopped"
            if sub:
                self.unsubscribe(state, sub.id, apply_cooldown=True)
            else:
                state.suppress_trigger(n.kind, self.reoffer_cooldown_turns)
            turn = MateTurn(sticker_id=owner.default_sticker, reply_bubbles=[self._reply("stop", n.owner)])
        state.history.append(Message(role="mate", text=" ".join(turn.reply_bubbles), character=n.owner))
        return turn

    def _reply(self, key: str, character_id: str) -> str:
        table = self.replies[key]
        return table.get(character_id) or table["default"]

