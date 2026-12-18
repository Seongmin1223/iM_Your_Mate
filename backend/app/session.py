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
from pathlib import Path
from threading import Lock
from typing import Any, Literal, Protocol

from pydantic import BaseModel, Field

from .schemas import CHARACTER_IDS, Domain, HandoffOffer, Notification, Subscription, SubscriptionOffer

# divider: '새 대화' 구분선. 화면엔 남지만 LLM 맥락은 여기서 끊긴다
Role = Literal["user", "mate", "divider"]

# 화면 복원용으로 보관하는 최대 메시지 수 (LLM 프롬프트엔 이 중 최근 몇 턴만 쓴다)
TRANSCRIPT_LIMIT = 200
NOTIFICATION_LIMIT = 50


class Message(BaseModel):
    role: Role
    text: str
    character: str | None = None  # mate 메시지일 때 말한 캐릭터


class PendingOffer(BaseModel):
    offer: HandoffOffer
    domain: Domain
    user_text: str          # 제안을 부른 사용자 발화 (수락 시 전문 메이트가 이걸로 답함)
    turn_index: int


class SessionState(BaseModel):
    """세션 하나의 전체 상태. pydantic 모델이라 필드를 추가해도 저장·복원 코드를 고칠 필요가 없다."""
    id: str
    daily_mate: str
    active_character: str
    mode: Literal["daily", "specialist"] = "daily"
    history: list[Message] = Field(default_factory=list)
    checklist: list[str] = Field(default_factory=list)
    chemi: dict[str, int] = Field(default_factory=lambda: {c: 0 for c in CHARACTER_IDS})
    pending_offer: PendingOffer | None = None
    # 거절·무시한 영역은 이 턴 번호까지 다시 권하지 않는다
    declined_until: dict[str, int] = Field(default_factory=dict)
    # 전문 → 전문 바톤터치 시 돌아갈 캐릭터 (A→D→A)
    return_stack: list[str] = Field(default_factory=list)
    turns_used: int = 0
    shares: int = 0
    # 트리거 레이어: 대화 중 동의한 구독, 발생한 알림, 아직 답하지 않은 구독 제안, 거절한 구독 종류
    subscriptions: list[Subscription] = Field(default_factory=list)
    notifications: list[Notification] = Field(default_factory=list)
    pending_subscription: SubscriptionOffer | None = None
    declined_kinds: list[str] = Field(default_factory=list)
    # 같은 비교표를 연달아 띄우지 않으려고 마지막 비교표 (kind, 입력 서명, 턴)
    last_comparison: dict[str, Any] | None = None

    def log(self, role: Role, text: str, character: str | None = None) -> None:
        """대화 기록 추가. 오래된 건 TRANSCRIPT_LIMIT 개만 남긴다."""
        self.history.append(Message(role=role, text=text, character=character))
        if len(self.history) > TRANSCRIPT_LIMIT:
            del self.history[:-TRANSCRIPT_LIMIT]

    def context(self) -> list[Message]:
        """마지막 '새 대화' 구분선 이후 메시지 = LLM 이 참고하는 맥락."""
        msgs = self.history
        for i in range(len(msgs) - 1, -1, -1):
            if msgs[i].role == "divider":
                return msgs[i + 1:]
        return list(msgs)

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
            self.log("divider", "여기부터 새 대화")
        self.pending_offer = None
        self.declined_until = {}
        self.return_stack = []
        self.mode = "daily"
        self.active_character = self.daily_mate

    def add_chemi(self, character: str, delta: int) -> None:
        self.chemi[character] = max(0, min(100, self.chemi.get(character, 0) + delta))

    def offer_suppressed(self, domain: Domain) -> bool:
        return self.declined_until.get(domain.value, -1) >= self.turns_used

    def suppress(self, domain: Domain, turns: int) -> None:
        self.declined_until[domain.value] = self.turns_used + turns

    # ---------- 직렬화 ----------

    def to_dict(self) -> dict[str, Any]:
        d = self.model_dump(mode="json")
        d["history"] = d["history"][-TRANSCRIPT_LIMIT:]
        d["notifications"] = d["notifications"][-NOTIFICATION_LIMIT:]
        return d

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "SessionState":
        d = dict(d)
        d["chemi"] = {**{c: 0 for c in CHARACTER_IDS}, **d.get("chemi", {})}   # 캐릭터가 늘어도 옛 세션 복원
        return cls.model_validate(d)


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
        except (KeyError, ValueError, TypeError):  # pydantic ValidationError 는 ValueError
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

    def close(self) -> None:
        if self._db is not None:
            self._db.close()
            self._db = None
