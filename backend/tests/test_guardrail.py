from app.characters.registry import load_registry
from app.guardrail.filters import apply_guardrails
from app.schemas import Domain, MateTurn, RouteDecision, ToolCall

REG = load_registry()


def _turn(*bubbles: str, **kw) -> MateTurn:
    kw.setdefault("sticker_id", "kkeokjeong_suspect")
    return MateTurn(reply_bubbles=list(bubbles), **kw)


def _route(domain=Domain.SECURITY, risk=()):
    return RouteDecision(domain=domain, confidence=1.0, risk_tags=list(risk))


def test_contract_verdict_softened_with_legal_aid_cta():
    r = apply_guardrails(_turn("이 특약은 법적으로 무효야!"), character=REG["kkeokjeong"], route=_route())
    assert "무효" not in r.turn.reply_bubbles[0]
    assert r.turn.handoff_cta == "legal_aid"


def test_calling_crime_illegal_is_allowed():
    r = apply_guardrails(_turn("대포통장 빌려주는 건 불법이야!"), character=REG["kkeokjeong"], route=_route())
    assert "불법이야" in r.turn.reply_bubbles[0]


def test_loan_amount_and_approval_removed():
    t = _turn("너 정도면 한도는 2억 원 정도 나와. 승인 가능해!", sticker_id="ttokdi_scan")
    r = apply_guardrails(t, character=REG["ttokdi"], route=_route(Domain.CREDIT))
    text = r.turn.reply_bubbles[0]
    assert "2억" not in text and "승인 가능해" not in text
    assert r.turn.handoff_cta == "oneshot"


def test_approval_whether_phrase_kept():
    t = _turn("승인 가능 여부는 공식 조회에서 봐야 해", sticker_id="ttokdi_scan")
    r = apply_guardrails(t, character=REG["ttokdi"], route=_route(Domain.CREDIT))
    assert r.turn.reply_bubbles[0] == "승인 가능 여부는 공식 조회에서 봐야 해"


def test_smalltalk_hides_financial_buttons():
    t = _turn("고생했어!", sticker_id="woody_comfort", handoff_cta="oneshot",
              tool_call=ToolCall(name="emergency_box_save", summary="x"))
    r = apply_guardrails(t, character=REG["woody"], route=_route(Domain.SMALLTALK))
    assert r.turn.tool_call is None and r.turn.handoff_cta == "none"


def test_offer_turn_has_no_other_actions():
    t = _turn("이사 고민되지. 똑디랑 볼래?", sticker_id="dandi_glasses",
              tool_call=ToolCall(name="quick_transfer", summary="x"))
    r = apply_guardrails(t, character=REG["dandi"], route=_route(Domain.CREDIT), offering=True)
    assert r.turn.tool_call is None and r.turn.handoff_cta == "none"


def test_foreign_sticker_replaced():
    r = apply_guardrails(_turn("안녕", sticker_id="kkeokjeong_fire"), character=REG["woody"],
                         route=_route(Domain.SMALLTALK))
    assert r.turn.sticker_id == REG["woody"].default_sticker


def test_tool_call_always_needs_confirmation():
    t = _turn("채워둘게", sticker_id="woody_bell",
              tool_call=ToolCall(name="balance_fill", summary="x", requires_confirmation=False))
    r = apply_guardrails(t, character=REG["woody"], route=_route(Domain.DAILY_MONEY))
    assert r.turn.tool_call.requires_confirmation is True


def test_fraud_damage_adds_report_notice():
    t = _turn("허억!", sticker_id="kkeokjeong_shock")
    r = apply_guardrails(t, character=REG["kkeokjeong"], route=_route(Domain.SECURITY, ["fraud_damage"]))
    assert r.turn.handoff_cta == "report_112"
    assert any("112" in b for b in r.turn.reply_bubbles)
