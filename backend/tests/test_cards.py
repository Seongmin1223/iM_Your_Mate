"""카드 정책: 말풍선 아래에 어떤 카드를 몇 장, 어떤 순서로 붙일지."""
from app.orchestration.cards import MAX_CARDS, arrange
from app.products import engine as products
from app.schemas import Domain, HandoffOffer, MateTurn, RouteDecision, SubscriptionOffer, ToolCall
from app.signals import extract


def _turn(**kw) -> MateTurn:
    return MateTurn(sticker_id="x", reply_bubbles=["..."], **kw)


def _route(domain=Domain.DAILY_MONEY, risk=()):
    return RouteDecision(domain=domain, confidence=1.0, risk_tags=list(risk))


TOOL = ToolCall(name="moim_account", summary="모임통장 개설")
SUB = SubscriptionOffer(kind="dues_day", title="회비일 알림", question="회비일에 알려줄까?", owner="dandi")
COMP = products.build("moim_rate", extract("동호회 15명 총무 통장"))


def types(cards):
    return [c.type for c in cards]


def test_smalltalk_hides_financial_buttons():
    cards, notes = arrange(turn=_turn(tool_call=ToolCall(name="emergency_box_save", summary="x"), handoff_cta="oneshot"),
                           route=_route(Domain.SMALLTALK))
    assert cards == [] and notes


def test_offer_turn_has_only_the_offer():
    offer = HandoffOffer(to_character="ttokdi", area="A", area_name="대출", label="똑디랑 같이 보기")
    cards, _ = arrange(turn=_turn(tool_call=TOOL), route=_route(Domain.CREDIT), situation="offer", offer=offer)
    assert types(cards) == ["offer"]


def test_entry_greeting_has_no_cards():
    cards, _ = arrange(turn=_turn(handoff_cta="oneshot"), route=_route(Domain.CREDIT), situation="entry")
    assert cards == []


def test_fraud_damage_shows_only_report():
    cards, _ = arrange(turn=_turn(tool_call=TOOL), route=_route(Domain.SECURITY, ["fraud_damage"]), subscription=SUB)
    assert types(cards) == ["link"] and cards[0].id == "report_112" and cards[0].urgent


def test_comparison_wins_over_subscription():
    cards, _ = arrange(turn=_turn(tool_call=TOOL), route=_route(), comparison=COMP, subscription=SUB)
    assert types(cards) == ["comparison", "tool"]


def test_tool_then_subscription_when_no_comparison():
    cards, _ = arrange(turn=_turn(tool_call=TOOL), route=_route(), subscription=SUB)
    assert types(cards) == ["tool", "subscription"]
    assert cards[0].label == "AI 모임통장" and cards[0].requires_auth   # 라벨은 tools/registry.yaml 에서


def test_card_count_is_capped():
    cards, notes = arrange(turn=_turn(tool_call=TOOL, handoff_cta="oneshot"), route=_route(), subscription=SUB)
    assert len(cards) == MAX_CARDS and types(cards) == ["tool", "link"] and notes
