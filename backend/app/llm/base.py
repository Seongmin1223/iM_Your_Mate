"""답변 생성기 인터페이스. Upstage Solar · Gemini · 데모(오프라인) 구현이 같은 계약을 따른다."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

from ..characters.registry import Character
from ..schemas import BridgeLine, Domain, MateTurn, MemoryNote, RouteDecision
from ..session import Message

# chat: 일반 대화 / offer: 공감 후 전문 메이트 제안 / entry: 모아보기 1탭 입장
# welcome_back: 일상 대화창 복귀 / mate_greeting: 새 일상 메이트로 뽑혀 첫 인사
Situation = Literal["chat", "offer", "entry", "welcome_back", "mate_greeting"]


@dataclass
class TurnContext:
    character: Character
    user_text: str                       # PII 마스킹이 끝난 사용자 발화 (entry/welcome_back 은 빈 문자열일 수 있음)
    history: list[Message]               # L1 최근 대화 (이번 발화 제외)
    route: RouteDecision
    names: dict[str, str]                # 캐릭터 id -> 표시 이름 (이전 발화 화자 표기용)
    mode: Literal["daily", "specialist"] = "daily"
    situation: Situation = "chat"
    handoff_from: Character | None = None
    handoff_summary: str | None = None
    intro_hint: str | None = None        # 넘겨받을 때 첫 인사 예시 (캐릭터 말투)
    offer_to: Character | None = None    # situation=offer 일 때 제안할 전문 메이트
    offer_hint: str | None = None        # 제안 문장 예시 (캐릭터 말투)
    offer_urgent: bool = False
    checklist: list[str] = field(default_factory=list)
    memory_notes: list[MemoryNote] = field(default_factory=list)
    knowledge_blocks: list[str] = field(default_factory=list)
    chemi_score: int = 0
    security_directive: str | None = None
    security_demo_turn: MateTurn | None = None

    @property
    def in_own_area(self) -> bool:
        """지금 주제가 이 캐릭터 본인의 전문 영역인지."""
        return self.route.domain in self.character.domains


def extract_usage(data: dict[str, Any]) -> tuple[int, int] | None:
    """응답 JSON에 실제 토큰 usage가 있을 때만 (input, output)을 반환한다. 없으면 None."""
    if not isinstance(data, dict):
        return None
    usage = data.get("usage")
    if isinstance(usage, dict):
        inp = usage.get("prompt_tokens")
        out = usage.get("completion_tokens")
        if isinstance(inp, int) and isinstance(out, int) and not isinstance(inp, bool) and not isinstance(out, bool):
            return inp, out
    meta = data.get("usageMetadata")
    if isinstance(meta, dict):
        inp = meta.get("promptTokenCount")
        out = meta.get("candidatesTokenCount")
        if isinstance(inp, int) and isinstance(out, int) and not isinstance(inp, bool) and not isinstance(out, bool):
            return inp, out
    return None


class TurnGenerator(Protocol):
    mode: str
    is_live: bool

    async def generate_turn(self, ctx: TurnContext) -> MateTurn: ...

    async def generate_bridge(self, frm: Character, to: Character, user_text: str) -> BridgeLine: ...

    async def classify(self, text: str, context: str = "") -> tuple[Domain, float] | None: ...
