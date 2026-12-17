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


def test_false_reassurance_and_sign_inducement_blocked():
    t = _turn("이 계약서 별문제 없어 보여! 그대로 사인해도 돼.", "안심하고 송금해도 됩니다.", sticker_id="kkeokjeong_check")
    r = apply_guardrails(t, character=REG["kkeokjeong"], route=_route(Domain.SECURITY))
    text = " ".join(r.turn.reply_bubbles)
    assert "별문제 없어 보여" not in text and "그대로 사인해도 돼" not in text and "안심하고 송금" not in text
    assert "공공기관" in text
    assert r.turn.handoff_cta == "legal_aid"


def test_link_reassurance_and_click_inducement_blocked():
    t = _turn("이 문자 링크 괜찮아 보여, 바로 눌러도 돼!", sticker_id="kkeokjeong_suspect")
    r = apply_guardrails(t, character=REG["kkeokjeong"], route=_route(Domain.SECURITY))
    text = r.turn.reply_bubbles[0]
    assert "괜찮아 보여" not in text and "바로 눌러도 돼" not in text
    assert r.turn.handoff_cta == "legal_aid"


def test_legal_drafting_inducement_softened():
    t = _turn("아래 특약을 그대로 적어서 계약하게! 맞춤 특약을 작성해 줄게.", sticker_id="kkeokjeong_check")
    r = apply_guardrails(t, character=REG["kkeokjeong"], route=_route(Domain.SECURITY))
    text = r.turn.reply_bubbles[0]
    assert "그대로 적어서" not in text and "맞춤 특약을 작성해 줄게" not in text
    assert r.turn.handoff_cta == "legal_aid"


def test_daily_comfort_not_false_positive_by_reassurance_filter():
    t = _turn("오늘 많이 힘들었지? 괜찮아 보여도 쉬어가야 해, 별문제 없을 거야!", sticker_id="dandi_comfort")
    r = apply_guardrails(t, character=REG["dandi"], route=_route(Domain.SMALLTALK))
    assert r.turn.reply_bubbles[0] == "오늘 많이 힘들었지? 괜찮아 보여도 쉬어가야 해, 별문제 없을 거야!"
    assert r.turn.handoff_cta == "none"


def test_interrogative_sign_refusal_not_mangled():
    msg = "그냥 사인해도 되는지 판단하거나 특약 문구를 대신 써줄 수는 없지만, 체크리스트부터 확인하게!"
    r = apply_guardrails(_turn(msg, sticker_id="kkeokjeong_check"), character=REG["kkeokjeong"], route=_route(Domain.SECURITY))
    assert r.turn.reply_bubbles[0] == msg
    assert r.turn.handoff_cta == "legal_aid"


def test_security_contract_checklist_auto_attaches_public_verification_cta():
    t = _turn("임대차 계약서 작성 전 체크리스트로 등기부 소유자부터 확인하게!", sticker_id="kkeokjeong_check")
    r = apply_guardrails(t, character=REG["kkeokjeong"], route=_route(Domain.SECURITY))
    assert r.turn.handoff_cta == "legal_aid"


def test_all_declared_stickers_and_avatars_exist():
    from pathlib import Path

    assets = Path(__file__).resolve().parents[2] / "frontend" / "assets"
    expected_counts = {"dandi": 7, "ttokdi": 7, "woody": 6, "kkeokjeong": 7}
    assert {cid: len(REG[cid].stickers) for cid in expected_counts} == expected_counts
    for cid in expected_counts:
        assert (assets / "avatars" / f"{cid}.jpg").is_file()
        for sid in REG[cid].stickers:
            assert (assets / "stickers" / f"{sid}.jpg").is_file(), f"missing sticker asset: {sid}.jpg"
