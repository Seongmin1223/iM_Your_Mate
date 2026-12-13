"""L5 메모리 중 L1(영구 대화)·체크리스트·케미·전환 상태의 인메모리 구현.

지금은 프로토타입용 단일 프로세스 저장소다. 실제 배포 시 Redis 등으로 바꿀 때
SessionStore 인터페이스(get/create/get_or_create)만 유지하면 된다.
"""
from __future__ import annotations

import uuid
from collections import deque
from dataclasses import dataclass, field
from threading import Lock
from typing import Literal

from .schemas import CHARACTER_IDS, Domain, HandoffOffer

Role = Literal["user", "mate"]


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
    history: deque[Message] = field(default_factory=lambda: deque(maxlen=40))
    checklist: list[str] = field(default_factory=list)
    chemi: dict[str, int] = field(default_factory=lambda: {c: 0 for c in CHARACTER_IDS})
    pending_offer: PendingOffer | None = None
    # 거절·무시한 영역은 이 턴 번호까지 다시 권하지 않는다
    declined_until: dict[str, int] = field(default_factory=dict)
    # 전문 → 전문 바톤터치 시 돌아갈 캐릭터 (A→D→A)
    return_stack: list[str] = field(default_factory=list)
    turns_used: int = 0
    shares: int = 0

    def recent(self, turns: int) -> list[Message]:
        return list(self.history)[-turns * 2:]

    def add_chemi(self, character: str, delta: int) -> None:
        self.chemi[character] = max(0, min(100, self.chemi.get(character, 0) + delta))

    def offer_suppressed(self, domain: Domain) -> bool:
        return self.declined_until.get(domain.value, -1) >= self.turns_used

    def suppress(self, domain: Domain, turns: int) -> None:
        self.declined_until[domain.value] = self.turns_used + turns


class SessionStore:
    def __init__(self) -> None:
        self._sessions: dict[str, SessionState] = {}
        self._lock = Lock()

    def get(self, session_id: str) -> SessionState | None:
        return self._sessions.get(session_id)

    def create(self, daily_mate: str) -> SessionState:
        with self._lock:
            sid = uuid.uuid4().hex
            state = SessionState(id=sid, daily_mate=daily_mate, active_character=daily_mate)
            self._sessions[sid] = state
            return state

    def get_or_create(self, session_id: str | None, daily_mate: str) -> SessionState:
        if session_id:
            found = self.get(session_id)
            if found:
                return found
        return self.create(daily_mate)
