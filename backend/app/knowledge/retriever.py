"""도메인별 분리 금융 지식 팩 & 연계 그래프 검색기 (Modular Linked Mini-RAG).

- backend/app/knowledge/data/{credit,spending,asset,security,daily_money}.yaml 로 영역별 분리 관리한다.
- 카드 간 related_cards 링크를 로드 시 검증하고, 검색 시 1-hop 연계(동일 영역 보조 카드 + 타 영역 협업 힌트)를 함께 묶어 주입한다.
- 추후 수백 건의 약관 PDF로 커지면 retrieve_knowledge() 내부만 임베딩 검색으로 교체하면 된다.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Sequence

import yaml

from ..schemas import Domain, MemoryNote

DATA_DIR = Path(__file__).parent / "data"


@dataclass(frozen=True)
class KnowledgeCard:
    id: str
    domain: Domain
    default: bool
    title: str
    as_of: str
    keywords: tuple[str, ...]
    memory_keys: tuple[str, ...]
    related_cards: tuple[str, ...]
    handoff_note: str
    facts: tuple[str, ...]
    caution: str
    source_name: str = ""
    source_url: str = ""
    review_status: str = "internal_draft"
    applicable_conditions: tuple[str, ...] = ()


@lru_cache(maxsize=1)
def load_cards() -> tuple[KnowledgeCard, ...]:
    cards: list[KnowledgeCard] = []
    seen_ids: set[str] = set()
    for path in sorted(DATA_DIR.glob("*.yaml")):
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        for item in raw.get("cards", []):
            cid = item["id"]
            if cid in seen_ids:
                raise ValueError(f"중복된 지식 카드 id: {cid} ({path.name})")
            seen_ids.add(cid)
            cards.append(
                KnowledgeCard(
                    id=cid,
                    domain=Domain(item["domain"]),
                    default=bool(item.get("default", False)),
                    title=item["title"],
                    as_of=str(item.get("as_of", "")),
                    keywords=tuple(k.lower() for k in item.get("keywords", [])),
                    memory_keys=tuple(item.get("memory_keys", [])),
                    related_cards=tuple(item.get("related_cards", [])),
                    handoff_note=str(item.get("handoff_note", "")),
                    facts=tuple(item.get("facts", [])),
                    caution=item.get("caution", ""),
                    source_name=str(item.get("source_name", "")),
                    source_url=str(item.get("source_url", "")),
                    review_status=str(item.get("review_status", "internal_draft")),
                    applicable_conditions=tuple(str(x) for x in item.get("applicable_conditions", [])),
                )
            )
    # 카드 간 연계 링크 무결성 검증 (끊긴 참조 조기 차단)
    for c in cards:
        for ref in c.related_cards:
            if ref not in seen_ids:
                raise ValueError(f"지식 카드 '{c.id}'가 존재하지 않는 카드 '{ref}'를 참조함")
    return tuple(cards)


@lru_cache(maxsize=1)
def cards_by_id() -> dict[str, KnowledgeCard]:
    return {c.id: c for c in load_cards()}


def _score_card(card: KnowledgeCard, text: str, mem_keys: set[str], mem_text: str) -> float:
    score = 0.0
    for kw in card.keywords:
        if kw in text:
            score += 2.0
        elif mem_text and kw in mem_text:
            score += 0.5
    for mk in card.memory_keys:
        if mk in mem_keys:
            score += 1.2
    if card.title.lower() in text:
        score += 1.5
    return score


def retrieve_knowledge(
    domain: Domain,
    user_text: str,
    *,
    memory_notes: Sequence[MemoryNote] = (),
    risk_tags: Sequence[str] = (),
    top_k: int = 2,
) -> list[KnowledgeCard]:
    """현재 도메인·발화·기억노트 기준으로 검증 카드 최대 top_k 장을 고른다 (동일 영역 related_cards 가산 포함)."""
    text = (user_text or "").lower()
    mem_keys = {n.key for n in memory_notes}
    mem_text = " ".join(f"{n.key} {n.summary} {n.value}" for n in memory_notes).lower()
    all_cards = load_cards()

    # 순수 수다는 금융 용어 질문(term_explain)일 때만 전체 카드에서 용어 근거를 찾는다
    if domain == Domain.SMALLTALK:
        if "term_explain" not in risk_tags or not text:
            return []
        scored = [(_score_card(c, text, set(), ""), c) for c in all_cards]
        hits = [c for s, c in sorted(scored, key=lambda x: x[0], reverse=True) if s >= 2.0]
        return hits[:1]

    domain_cards = [c for c in all_cards if c.domain == domain]
    scored = [(_score_card(c, text, mem_keys, mem_text), c) for c in domain_cards]
    scored.sort(key=lambda x: (x[0], 1 if x[1].default else 0), reverse=True)

    picked = [c for s, c in scored if s > 0][:top_k]
    if not picked and domain_cards:
        default_card = next((c for c in domain_cards if c.default), domain_cards[0])
        picked = [default_card]

    # 1차 핵심 카드와 연결된 동일 도메인 보조 카드가 있고 슬롯이 남으면 자동 동반 주입
    if len(picked) < top_k and picked:
        by_id = cards_by_id()
        for ref_id in picked[0].related_cards:
            ref = by_id.get(ref_id)
            if ref and ref.domain == domain and ref not in picked:
                picked.append(ref)
                break
    return picked


def linked_cross_domain_hints(cards: Sequence[KnowledgeCard]) -> list[str]:
    """선택된 카드들과 1-hop 연결된 타 영역(A~D) 연계 참고 문장을 뽑는다."""
    by_id = cards_by_id()
    own_domains = {c.domain for c in cards}
    seen: set[str] = set()
    hints: list[str] = []
    for c in cards:
        for ref_id in c.related_cards:
            ref = by_id.get(ref_id)
            if not ref or ref.domain in own_domains or ref.id in seen:
                continue
            seen.add(ref.id)
            if ref.handoff_note:
                hints.append(ref.handoff_note)
    return hints[:2]


def format_knowledge_blocks(cards: Sequence[KnowledgeCard]) -> list[str]:
    blocks: list[str] = []
    for c in cards:
        lines = [f"■ {c.title} ({c.as_of})"]
        lines.extend(f"  - {f}" for f in c.facts)
        if c.caution:
            lines.append(f"  - [주의] {c.caution}")
        blocks.append("\n".join(lines))
    cross = linked_cross_domain_hints(cards)
    if cross:
        blocks.append("■ 타 영역 연계 참고\n" + "\n".join(f"  - {h}" for h in cross))
    return blocks
