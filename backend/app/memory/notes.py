"""L5 보이는 기억 노트 엔진.

설계 원칙 (대화 원문과의 물리적 단절 + 상한성 저장 + 추상화 규칙):
1. 원문 대화(history)와 분리된 별도 저장소(state.memory_notes)에 1줄 요약 특징만 보관한다.
2. 최대 슬롯 상한(기본 12개)을 두고, 같은 key는 갱신(덮어쓰기), 초과 시 가장 오래된 항목을 교체한다.
3. 주민번호·계좌번호·카드번호·전화번호·이메일·상세주소 등 정형 PII가 섞인 초안은 저장 단계에서 원천 차단한다.
4. 사용자가 앱 화면에서 모든 기억을 열람하고 항목별 개별 삭제·전체 초기화를 수행할 수 있다.
5. 소득·연봉 같은 민감 금융정보는 기억하지 않는다. 그 대화 안에서만 쓰고(Pre-fill '이번 대화'), 저장 단계에서 막는다.
"""
from __future__ import annotations

import re
import uuid

from ..gateway.pii import mask_pii
from ..schemas import CharacterId, MemoryNote, MemoryNoteDraft

DEFAULT_MAX_NOTES = 12

_PII_TOKENS = ("[주민번호]", "[카드번호]", "[계좌번호]", "[전화번호]", "[이메일]", "[상세주소]")
_KEY_CLEAN_RE = re.compile(r"[^a-z0-9._-]+")
# 기억하지 않는 민감 금융정보: 모델이 다른 key로 내보내도 key·요약 어디서든 걸리면 저장하지 않는다
_SENSITIVE_KEY_RE = re.compile(r"income|salary|wage|pay_?amount|net_?worth|debt")
_SENSITIVE_TEXT_RE = re.compile(r"연봉|소득(?!공제)|월급\s*\d|급여\s*\d|실수령|순자산|부채")

_INCOME_RE = re.compile(
    r"(?:연봉|연\s*소득|소득)(?:이|은|는|도)?\s*(?:약\s*)?"
    r"(\d+(?:\.\d+)?\s*억(?:\s*\d{1,4}\s*천(?:\s*만)?)?|\d{1,2}(?:,\d{3})?|\d{3,4}|\d\s*천(?:\s*\d\s*백)?)\s*(?:만\s*원?|만원|원)?"
)
_REGION_RE = re.compile(
    r"(서울|대구|경북|부산|인천|경기|대전|광주|울산|세종|제주)(?:시|도|에|에서)?\s*(?:살|사|자취|거주|이사|출퇴근)"
)
_RENT_AMOUNT_RE = re.compile(r"월세(?:가|는|로)?\s*(\d{2,3})\s*만\s*원?")
_RENT_DAY_RE = re.compile(r"(?:매달|매월|월세)[^\d]{0,8}(\d{1,2})\s*일")
_DEPOSIT_RE = re.compile(r"(?:보증금|전세(?:금)?)\s*(\d+\s*억(?:\s*\d+\s*천)?|\d{1,2}\s*천|\d{3,5}\s*만)\s*원?")
_MOVE_PLAN_RE = re.compile(r"(자취방\s*만기|이사\s*(?:갈|가려|준비|고민)|전세\s*(?:알아보|구하|대출))")
_SAVING_GOAL_RE = re.compile(r"(\d+\s*(?:개월|달|년))\s*(?:에|동안|안에)?\s*(\d[\d,]*\s*(?:만|천만|억))\s*원?")
_TRAVEL_PLACE_RE = re.compile(
    r"(오사카|도쿄|후쿠오카|삿포로|일본|베트남|다낭|방콕|태국|대만|타이베이|유럽|미국|제주)\s*(?:(\d박\s*\d일)|여행)"
)
_TRAVEL_BUDGET_RE = re.compile(r"(?:여행|환전)?\s*예산(?:이|은|을)?\s*(\d[\d,]*\s*만)\s*원?")
_PAYDAY_RE = re.compile(r"월급(?:날)?[^\d]{0,6}(\d{1,2})\s*일")
_WEDDING_RE = re.compile(r"(?:친구|지인|직장)?\s*결혼식|축의금")
_MOIM_RE = re.compile(r"(축구|러닝|등산|배드민턴|동호회|모임)\s*(?:회비|통장)")


def _contains_pii(text: str) -> bool:
    if not text:
        return False
    if any(tok in text for tok in _PII_TOKENS):
        return True
    return bool(mask_pii(text).found)


def is_sensitive_finance(key: str, summary: str = "", value: str = "") -> bool:
    """소득·연봉·부채처럼 기억 노트에 남기지 않는 항목인지."""
    return bool(_SENSITIVE_KEY_RE.search(key.lower()) or _SENSITIVE_TEXT_RE.search(f"{summary} {value}"))


def extract_income(text: str) -> str:
    """이번 대화 문장에서 연 소득을 읽는다. 저장하지 않고 그 턴의 Pre-fill에만 쓴다."""
    m = _INCOME_RE.search(text or "")
    return _format_krw_man(m.group(1)) if m else ""


def sanitize_draft(draft: MemoryNoteDraft) -> MemoryNoteDraft | None:
    """저장 직전 PII 차단 및 추상화 길이/키 정규화. 위반 시 None 반환."""
    summary = " ".join(draft.summary.split()).strip()[:60]
    value = " ".join(draft.value.split()).strip()[:40]
    key = _KEY_CLEAN_RE.sub("_", draft.key.strip().lower()).strip("._-")[:40]
    if len(key) < 2 or len(summary) < 2:
        return None
    if _contains_pii(summary) or _contains_pii(value):
        return None
    if is_sensitive_finance(key, summary, value):
        return None
    return MemoryNoteDraft(category=draft.category, key=key, summary=summary, value=value)


def _format_krw_man(raw: str) -> str:
    clean = raw.replace(" ", "").replace(",", "")
    if "억" in clean:
        parts = clean.split("억", 1)
        eok = parts[0]
        rest = parts[1].replace("만원", "").replace("만", "").replace("원", "")
        if rest:
            return f"{eok}억 {rest}만 원" if "천" in rest else f"{eok}억 {rest}만 원"
        return f"{eok}억 원"
    if "천" in clean:
        return f"{clean}만 원" if not clean.endswith("원") else clean
    if clean.isdigit():
        num = int(clean)
        return f"{num:,}만 원"
    return f"{raw.strip()}만 원"


def extract_memory_drafts(masked_text: str) -> list[MemoryNoteDraft]:
    """대화 원문 대신 구조화된 생활·금융 특징만 추상화 추출한다 (오프라인·실모델 공통)."""
    text = (masked_text or "").strip()
    if not text:
        return []

    drafts: list[MemoryNoteDraft] = []

    if m := _REGION_RE.search(text):
        region = m.group(1)
        drafts.append(MemoryNoteDraft(
            category="profile", key="profile.region",
            summary=f"거주 지역: {region}", value=region,
        ))

    if m := _RENT_AMOUNT_RE.search(text):
        amt = int(m.group(1))
        drafts.append(MemoryNoteDraft(
            category="housing", key="housing.rent_amount",
            summary=f"월세 약 {amt}만 원", value=f"{amt * 10000:,}원",
        ))

    if m := _RENT_DAY_RE.search(text):
        day = int(m.group(1))
        if 1 <= day <= 31:
            drafts.append(MemoryNoteDraft(
                category="housing", key="housing.rent_day",
                summary=f"월세·고정비 출금일 매달 {day}일", value=f"매달 {day}일",
            ))

    if m := _DEPOSIT_RE.search(text):
        val = " ".join(m.group(1).split())
        if not val.endswith("원"):
            val = f"{val} 원" if val.endswith("억") else f"{val}원"
        drafts.append(MemoryNoteDraft(
            category="housing", key="housing.deposit",
            summary=f"검토 중인 보증금 약 {val}", value=val,
        ))

    if _MOVE_PLAN_RE.search(text):
        drafts.append(MemoryNoteDraft(
            category="housing", key="housing.move_plan",
            summary="이사·주거 이동 검토 중", value="이사·전월세 검토",
        ))

    if m := _SAVING_GOAL_RE.search(text):
        period = " ".join(m.group(1).split())
        target = " ".join(m.group(2).split())
        if not target.endswith("원"):
            target = f"{target} 원" if target.endswith("억") else f"{target}원"
        drafts.append(MemoryNoteDraft(
            category="goal", key="goal.saving_target",
            summary=f"저축 목표: {period} {target}", value=f"{period} / {target}",
        ))

    if m := _TRAVEL_PLACE_RE.search(text):
        place = m.group(1)
        dur = f" {m.group(2)}" if m.group(2) else ""
        drafts.append(MemoryNoteDraft(
            category="goal", key="goal.travel",
            summary=f"여행 계획: {place}{dur}", value=f"{place}{dur}",
        ))

    if m := _TRAVEL_BUDGET_RE.search(text):
        budget = f"{' '.join(m.group(1).split())}원"
        drafts.append(MemoryNoteDraft(
            category="goal", key="goal.travel_budget",
            summary=f"여행·환전 예산 {budget}", value=budget,
        ))

    if m := _PAYDAY_RE.search(text):
        day = int(m.group(1))
        if 1 <= day <= 31:
            drafts.append(MemoryNoteDraft(
                category="schedule", key="schedule.payday",
                summary=f"월급날 매달 {day}일", value=f"매달 {day}일",
            ))

    if _WEDDING_RE.search(text):
        drafts.append(MemoryNoteDraft(
            category="schedule", key="schedule.event",
            summary="다가오는 결혼식 경조사 예정", value="결혼식 축의금",
        ))

    if m := _MOIM_RE.search(text):
        club = m.group(1)
        drafts.append(MemoryNoteDraft(
            category="spending", key="spending.moim",
            summary=f"{club} 모임 회비 관리 중", value=f"{club} 모임",
        ))

    return drafts


def upsert_memory_note(
    notes: list[MemoryNote],
    draft: MemoryNoteDraft,
    *,
    source_character: CharacterId,
    turn: int,
    max_notes: int = DEFAULT_MAX_NOTES,
) -> MemoryNote | None:
    """같은 key는 덮어쓰고, 신규 항목이 상한(max_notes)을 넘으면 가장 오래된 기억을 내보낸다."""
    clean = sanitize_draft(draft)
    if clean is None:
        return None

    for idx, existing in enumerate(notes):
        if existing.key == clean.key:
            updated = MemoryNote(
                id=existing.id,
                category=clean.category,
                key=clean.key,
                summary=clean.summary,
                value=clean.value,
                source_character=source_character,
                updated_turn=turn,
            )
            notes.pop(idx)
            notes.append(updated)
            return updated

    created = MemoryNote(
        id=uuid.uuid4().hex[:8],
        category=clean.category,
        key=clean.key,
        summary=clean.summary,
        value=clean.value,
        source_character=source_character,
        updated_turn=turn,
    )
    notes.append(created)
    while len(notes) > max(1, max_notes):
        notes.pop(0)
    return created


def remove_memory_note(notes: list[MemoryNote], note_id: str | None = None) -> int:
    """note_id가 있으면 해당 기억 1건만 삭제, None이면 전체 삭제."""
    before = len(notes)
    if note_id is None:
        notes.clear()
        return before
    notes[:] = [n for n in notes if n.id != note_id]
    return before - len(notes)
