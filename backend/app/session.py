"""L5 메모리 중 L1(영구 대화)·과업 보드·케미·전환 상태.

저장소는 두 가지다.
- MemorySessionStore : 테스트용. 프로세스가 끝나면 사라진다.
- SqliteSessionStore : 기본값. 서버를 재시작해도 세션이 남는다 (backend/data/sessions.db).
나중에 Redis 등으로 바꿀 때는 SessionStore 의 get/create/save 만 구현하면 된다.
"""
from __future__ import annotations

import json
import sqlite3
import time
import uuid
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from threading import Lock
from typing import Any, Literal, Protocol

from .schemas import CHARACTER_IDS, Domain, HandoffOffer, MemoryNote, Notification, Subscription, SubscriptionOffer

# divider: '새 대화' 구분선. 화면엔 남지만 LLM 맥락은 여기서 끊긴다
Role = Literal["user", "mate", "divider"]

# 화면 복원용으로 보관하는 최대 메시지 수 (LLM 프롬프트엔 이 중 최근 몇 턴만 쓴다)
TRANSCRIPT_LIMIT = 200


@dataclass
class Message:
    role: Role
    text: str
    character: str | None = None  # mate 메시지일 때 말한 캐릭터


@dataclass
class PendingOffer:
    offer: HandoffOffer
    domain: Domain
    user_text: str          # 제안을 부른 사용자 발화 (수락 시 전문 메이트가 이걸로 답함)
    turn_index: int


@dataclass
class SessionState:
    id: str
    daily_mate: str
    active_character: str
    mode: Literal["daily", "specialist"] = "daily"
    history: deque[Message] = field(default_factory=lambda: deque(maxlen=TRANSCRIPT_LIMIT))
    checklist: list[str] = field(default_factory=list)
    completed_checklist: list[str] = field(default_factory=list)
    # 금융 과업(여정)별 단계 추적 (예: {"jeonse": 2} = 전세자금 준비 5단계 중 2단계 완료)
    journeys: dict[str, int] = field(default_factory=dict)
    # 사전 입력(Pre-fill) 작성 중 닫기 시 중간 저장된 초안 ({tool_name: {values, filled, total, ...}})
    prefill_drafts: dict[str, dict[str, Any]] = field(default_factory=dict)
    # L5 보이는 기억 노트: 대화 원문(history)과 물리적으로 분리된 추상화 특징 (상한 12개)
    memory_notes: list[MemoryNote] = field(default_factory=list)
    # iM꺽정 1단계 임대차 공적 체크리스트 진행 상태 (활성 중에만 보관)
    security_checklist: dict[str, Any] | None = None
    chemi: dict[str, int] = field(default_factory=lambda: {c: 0 for c in CHARACTER_IDS})
    pending_offer: PendingOffer | None = None
    # 거절·무시한 영역은 이 턴 번호까지 다시 권하지 않는다
    declined_until: dict[str, int] = field(default_factory=dict)
    # 전문 → 전문 바톤터치 시 돌아갈 캐릭터 (A→D→A)
    return_stack: list[str] = field(default_factory=list)
    turns_used: int = 0
    shares: int = 0
    # 일일(KST) 무료 에너지 제어용 카운터 (날짜가 바뀌면 자동 초기화)
    quota_date: str = ""
    daily_tokens_used: int = 0
    daily_shares: int = 0
    # 현재 진행 중인 전문 과업 내 누적 본론 턴 수 (첫 턴 vs 후속 턴 차등 소모용)
    task_turns: int = 0
    # iM뱅크 주거래·상품 이용 우대(목업: 일일 메이트 에너지 2배) & 꾸미기 상점 상태
    im_perk_active: bool = False
    shop_bonus_points: int = 0
    shop_spent_points: int = 0
    owned_items: list[str] = field(default_factory=list)
    equipped_theme: str = ""
    equipped_costume: str = ""
    equipped_costumes: dict[str, str] = field(default_factory=dict)  # 캐릭터별 개별 코스튬 장착
    mascot_mode: bool = False                                       # 원래 마스코트화 16종 토글 (Lv.1~ 무료)
    # 트리거 레이어: 대화 중 동의한 구독, 발생한 알림, 아직 답하지 않은 구독 제안, 거절·중단 유예 상태
    subscriptions: list[Subscription] = field(default_factory=list)
    notifications: list[Notification] = field(default_factory=list)
    pending_subscription: SubscriptionOffer | None = None
    declined_kinds: list[str] = field(default_factory=list)
    # 알림 종류별 재제안 유예 종료 턴 번호 (turns_used 가 이 값에 도달하기 전까지 자동 재제안 제한)
    trigger_cooldown_until: dict[str, int] = field(default_factory=dict)

    def context(self) -> list[Message]:
        """마지막 '새 대화' 구분선 이후 메시지 = LLM 이 참고하는 맥락."""
        msgs = list(self.history)
        for i in range(len(msgs) - 1, -1, -1):
            if msgs[i].role == "divider":
                return msgs[i + 1:]
        return msgs

    def recent(self, turns: int) -> list[Message]:
        return self.context()[-turns * 2:]

    def reset_context(self, clear: bool = False) -> None:
        """새 대화. 맥락·전환 상태를 초기화한다 (메이트·과업 보드·케미는 유지).

        clear=False: 이전 대화는 화면에 남기고 구분선 이후만 LLM 이 참고
        clear=True : 이전 대화를 화면·저장소에서 모두 지움
        """
        if clear:
            self.history.clear()
        else:
            self.history.append(Message(role="divider", text="여기부터 새 대화"))
        self.pending_offer = None
        self.declined_until = {}
        self.return_stack = []
        self.mode = "daily"
        self.active_character = self.daily_mate
        self.task_turns = 0
        self.security_checklist = None

    def add_chemi(self, character: str, delta: int) -> None:
        # 다크패턴 방지: 호감도는 절대 음수로 감점하지 않는다
        self.chemi[character] = max(0, min(100, self.chemi.get(character, 0) + max(0, int(delta))))

    def offer_suppressed(self, domain: Domain) -> bool:
        return self.declined_until.get(domain.value, -1) >= self.turns_used

    def suppress(self, domain: Domain, turns: int) -> None:
        self.declined_until[domain.value] = self.turns_used + turns

    def trigger_suppressed(self, kind: str) -> bool:
        return self.trigger_cooldown_until.get(kind, -1) > self.turns_used

    def suppress_trigger(self, kind: str, turns: int) -> None:
        if turns > 0:
            self.trigger_cooldown_until[kind] = self.turns_used + turns
        if kind not in self.declined_kinds:
            self.declined_kinds.append(kind)

    def clear_trigger_cooldown(self, kind: str) -> None:
        self.trigger_cooldown_until.pop(kind, None)
        self.declined_kinds = [k for k in self.declined_kinds if k != kind]

    def sync_quota_day(self, today: str) -> None:
        """KST 날짜가 바뀌면 일일 토큰·공유 카운터를 초기화한다."""
        if self.quota_date != today:
            self.quota_date = today
            self.daily_tokens_used = 0
            self.daily_shares = 0

    def record_turn(self, today: str, tokens: int = 0) -> None:
        self.sync_quota_day(today)
        self.turns_used += 1
        self.daily_tokens_used += max(0, int(tokens))

    def record_share(self, today: str) -> None:
        self.sync_quota_day(today)
        self.shares += 1
        self.daily_shares += 1

    # ---------- 직렬화 ----------

    def to_dict(self) -> dict[str, Any]:
        p = self.pending_offer
        return {
            "id": self.id,
            "daily_mate": self.daily_mate,
            "active_character": self.active_character,
            "mode": self.mode,
            "history": [{"role": m.role, "text": m.text, "character": m.character} for m in self.history],
            "checklist": self.checklist,
            "completed_checklist": self.completed_checklist,
            "journeys": self.journeys,
            "prefill_drafts": self.prefill_drafts,
            "memory_notes": [n.model_dump() for n in self.memory_notes],
            "security_checklist": self.security_checklist,
            "chemi": self.chemi,
            "pending_offer": None if p is None else {
                "offer": p.offer.model_dump(), "domain": p.domain.value,
                "user_text": p.user_text, "turn_index": p.turn_index,
            },
            "declined_until": self.declined_until,
            "return_stack": self.return_stack,
            "turns_used": self.turns_used,
            "shares": self.shares,
            "quota_date": self.quota_date,
            "daily_tokens_used": self.daily_tokens_used,
            "daily_shares": self.daily_shares,
            "task_turns": self.task_turns,
            "im_perk_active": self.im_perk_active,
            "shop_bonus_points": self.shop_bonus_points,
            "shop_spent_points": self.shop_spent_points,
            "owned_items": self.owned_items,
            "equipped_theme": self.equipped_theme,
            "equipped_costume": self.equipped_costume,
            "equipped_costumes": self.equipped_costumes,
            "mascot_mode": self.mascot_mode,
            "subscriptions": [s.model_dump() for s in self.subscriptions],
            "notifications": [n.model_dump() for n in self.notifications[-50:]],
            "pending_subscription": self.pending_subscription.model_dump() if self.pending_subscription else None,
            "declined_kinds": self.declined_kinds,
            "trigger_cooldown_until": self.trigger_cooldown_until,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "SessionState":
        p = d.get("pending_offer")
        base_turns = int(d.get("turns_used", 0))
        declined_kinds = list(d.get("declined_kinds", []))
        raw_tc = d.get("trigger_cooldown_until")
        if isinstance(raw_tc, dict):
            trigger_cooldown_until = {str(k): int(v) for k, v in raw_tc.items()}
        else:
            # 구 세션 스키마(declined_kinds 만 존재) 하위 호환: 기존 거절 기록에 기본 유예 턴 부여
            trigger_cooldown_until = {str(k): base_turns + 6 for k in declined_kinds}
        return cls(
            id=d["id"],
            daily_mate=d["daily_mate"],
            active_character=d["active_character"],
            mode=d.get("mode", "daily"),
            history=deque((Message(**m) for m in d.get("history", [])), maxlen=TRANSCRIPT_LIMIT),
            checklist=list(d.get("checklist", [])),
            completed_checklist=list(d.get("completed_checklist", [])),
            journeys={str(k): int(v) for k, v in d.get("journeys", {}).items()},
            prefill_drafts=dict(d.get("prefill_drafts", {})),
            memory_notes=[MemoryNote.model_validate(n) for n in d.get("memory_notes", [])],
            security_checklist=dict(d["security_checklist"]) if isinstance(d.get("security_checklist"), dict) else None,
            chemi={**{c: 0 for c in CHARACTER_IDS}, **d.get("chemi", {})},
            pending_offer=None if not p else PendingOffer(
                offer=HandoffOffer.model_validate(p["offer"]), domain=Domain(p["domain"]),
                user_text=p["user_text"], turn_index=p["turn_index"],
            ),
            declined_until=dict(d.get("declined_until", {})),
            return_stack=list(d.get("return_stack", [])),
            turns_used=base_turns,
            shares=int(d.get("shares", 0)),
            quota_date=str(d.get("quota_date", "")),
            daily_tokens_used=int(d.get("daily_tokens_used", 0)),
            daily_shares=int(d.get("daily_shares", 0)),
            task_turns=int(d.get("task_turns", 0)),
            im_perk_active=bool(d.get("im_perk_active", False)),
            shop_bonus_points=int(d.get("shop_bonus_points", 0)),
            shop_spent_points=int(d.get("shop_spent_points", 0)),
            owned_items=list(d.get("owned_items", [])),
            equipped_theme=str(d.get("equipped_theme", "")),
            equipped_costume=str(d.get("equipped_costume", "")),
            equipped_costumes=dict(d.get("equipped_costumes", {})),
            mascot_mode=bool(d.get("mascot_mode", False)),
            subscriptions=[Subscription.model_validate(s) for s in d.get("subscriptions", [])],
            notifications=[Notification.model_validate(n) for n in d.get("notifications", [])],
            pending_subscription=(SubscriptionOffer.model_validate(d["pending_subscription"])
                                  if d.get("pending_subscription") else None),
            declined_kinds=declined_kinds,
            trigger_cooldown_until=trigger_cooldown_until,
        )


def _new_state(daily_mate: str) -> SessionState:
    return SessionState(id=uuid.uuid4().hex, daily_mate=daily_mate, active_character=daily_mate)


class SessionStore(Protocol):
    def get(self, session_id: str) -> SessionState | None: ...
    def create(self, daily_mate: str) -> SessionState: ...
    def save(self, state: SessionState) -> None: ...

    def get_or_create(self, session_id: str | None, daily_mate: str) -> SessionState: ...


class _GetOrCreate:
    def get_or_create(self, session_id: str | None, daily_mate: str) -> SessionState:
        if session_id:
            found = self.get(session_id)  # type: ignore[attr-defined]
            if found:
                return found
        return self.create(daily_mate)  # type: ignore[attr-defined]


class MemorySessionStore(_GetOrCreate):
    def __init__(self) -> None:
        self._sessions: dict[str, SessionState] = {}
        self._lock = Lock()

    def get(self, session_id: str) -> SessionState | None:
        return self._sessions.get(session_id)

    def create(self, daily_mate: str) -> SessionState:
        with self._lock:
            state = _new_state(daily_mate)
            self._sessions[state.id] = state
            return state

    def save(self, state: SessionState) -> None:
        self._sessions[state.id] = state

    def clear_all(self) -> None:
        with self._lock:
            self._sessions.clear()


class SqliteSessionStore(_GetOrCreate):
    """세션 하나를 JSON 한 줄로 저장한다. 프로토타입 규모에선 이걸로 충분하다.

    같은 세션 객체를 요청 사이에 캐시해 두지 않고 매번 DB 에서 읽는다.
    그래야 서버를 재시작하거나 워커가 여러 개여도 같은 상태를 본다.
    """

    def __init__(self, path: str | Path, ttl_days: int = 30) -> None:
        self.path = Path(path)
        self.ttl_days = ttl_days
        self._lock = Lock()
        self._db: sqlite3.Connection | None = None

    @property
    def _conn(self) -> sqlite3.Connection:
        """첫 요청 때 연결한다. 모듈 import(테스트 수집 등)만으로 DB 파일이 생기지 않게."""
        if self._db is None:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(self.path, check_same_thread=False)
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute(
                "CREATE TABLE IF NOT EXISTS sessions ("
                " id TEXT PRIMARY KEY, data TEXT NOT NULL, updated_at REAL NOT NULL)"
            )
            # 오래 안 쓴 세션 정리
            conn.execute("DELETE FROM sessions WHERE updated_at < ?", (time.time() - self.ttl_days * 86400,))
            conn.commit()
            self._db = conn
        return self._db

    def get(self, session_id: str) -> SessionState | None:
        with self._lock:
            row = self._conn.execute("SELECT data FROM sessions WHERE id = ?", (session_id,)).fetchone()
        if not row:
            return None
        try:
            return SessionState.from_dict(json.loads(row[0]))
        except (KeyError, ValueError, TypeError):
            return None  # 스키마가 바뀐 옛 세션은 새로 시작

    def create(self, daily_mate: str) -> SessionState:
        state = _new_state(daily_mate)
        self.save(state)
        return state

    def save(self, state: SessionState) -> None:
        data = json.dumps(state.to_dict(), ensure_ascii=False)
        with self._lock:
            self._conn.execute(
                "INSERT INTO sessions (id, data, updated_at) VALUES (?, ?, ?) "
                "ON CONFLICT(id) DO UPDATE SET data = excluded.data, updated_at = excluded.updated_at",
                (state.id, data, time.time()),
            )
            self._conn.commit()

    def clear_all(self) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM sessions")
            self._conn.commit()

    def close(self) -> None:
        if self._db is not None:
            self._db.close()
            self._db = None
