"""말풍선 아래에 어떤 카드를 붙일지 정하는 정책. 카드 관련 규칙은 전부 여기에만 둔다.

후보: 생성기가 고른 실행 카드(tool_call)·이관 버튼(handoff_cta), 엔진이 만든 비교표·알림 구독 제안,
     오케스트레이터가 정한 전문 메이트 연결 제안(offer).

규칙 (위에서부터 먼저 적용)
1. 제안 턴: 연결 제안 카드 하나만 (실행 버튼과 섞지 않는다)
2. 입장 인사·복귀 인사: 카드 없음
3. 순수 수다: 금융 카드 없음 (피로도 통제)
4. 사기 피해 정황: 112·1332 신고 버튼 하나만
5. 그 외 우선순위: 긴급 이관 > 비교표 > 실행 카드 > 이관 버튼 > 알림 구독 제안
   - 비교표가 있으면 알림 구독 제안은 붙이지 않는다 (정보 카드는 한 턴에 하나)
   - 한 턴에 최대 2장
"""
from __future__ import annotations

from ..schemas import (
    Card, Comparison, ComparisonCard, Domain, HandoffOffer, LinkCard, MateTurn, OfferCard, RouteDecision,
    SubscriptionCard, SubscriptionOffer, ToolCard,
)
from ..tools import load_tools

MAX_CARDS = 2
NO_CARD_SITUATIONS = {"entry", "welcome_back", "mate_greeting"}


def tool_card(name: str, summary: str) -> ToolCard:
    t = load_tools().tools[name]
    return ToolCard(tool=t.id, label=t.label, summary=summary, requires_auth=t.requires_auth)


def link_card(link_id: str) -> LinkCard:
    l = load_tools().links[link_id]
    return LinkCard(id=l.id, tag=l.tag, text=l.text, button=l.button, urgent=l.urgent)


def arrange(*, turn: MateTurn, route: RouteDecision, situation: str = "chat", offer: HandoffOffer | None = None,
            comparison: Comparison | None = None,
            subscription: SubscriptionOffer | None = None) -> tuple[list[Card], list[str]]:
    """(붙일 카드, 메모). 메모는 화면 하단 '가드레일·정책 메모'에 그대로 보인다."""
    notes: list[str] = []
    tool = turn.tool_call if turn.tool_call and turn.tool_call.name != "none" else None
    link = turn.handoff_cta if turn.handoff_cta != "none" else None

    if offer:
        return [OfferCard(**offer.model_dump())], notes
    if situation in NO_CARD_SITUATIONS:
        return [], notes
    if route.domain == Domain.SMALLTALK and (tool or link) and "fraud_damage" not in route.risk_tags:
        notes.append("순수 수다라 금융 버튼을 숨김")
        tool = link = None
    if "fraud_damage" in route.risk_tags:
        return [link_card("report_112")], notes

    links = load_tools().links
    candidates: list[Card] = []
    if link and links[link].urgent:
        candidates.append(link_card(link))
    if comparison:
        candidates.append(ComparisonCard(**comparison.model_dump()))
    if tool:
        candidates.append(tool_card(tool.name, tool.summary))
    if link and not links[link].urgent:
        candidates.append(link_card(link))
    if subscription and not comparison:
        candidates.append(SubscriptionCard(**subscription.model_dump()))

    if len(candidates) > MAX_CARDS:
        notes.append(f"카드는 한 턴에 {MAX_CARDS}장까지만 붙임")
    return candidates[:MAX_CARDS], notes
