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


def test_ocr_safety_and_bare_contract_verdicts_blocked_without_negation_false_positive():
    from app.gateway.router import rule_route

    # 1) OCR 결과형 '특이사항 없음 · 안전합니다' + 단독 '계약해도 돼' + '법적으로 유효해/효력 있어' 차단
    for bad in [
        "등기부 OCR 결과 특이사항 없음 · 안전합니다.",
        "특이사항 없음 · 안전합니다",
        "등기부상 특이사항 없으므로 안전한 물건입니다.",
        "이 계약서 특이사항 없음. 안전합니다!",
        "특이사항이 없어요, 이 특약 계약해도 됩니다.",
        "이 계약서 안전해요!",
        "이 특약은 법적으로 유효해요!",
        "이 조항은 법적 효력이 있습니다.",
    ]:
        res = apply_guardrails(_turn(bad, sticker_id="kkeokjeong_laugh"), character=REG["kkeokjeong"], route=_route())
        out = res.turn.reply_bubbles[0]
        assert out != bad, f"L4 failed to block: {bad}"
        assert out.count("AI 점검만으로 안전하거나") <= 1
        assert res.turn.handoff_cta == "legal_aid"
        assert res.turn.sticker_id == "kkeokjeong_check"

    # 2) 부정·질문·안심서비스·안전계좌 문장은 오탐하지 않음
    for ok in [
        "등기부에서 특이사항 없다고 단정할 수 없어, 인터넷등기소에서 직접 확인하게!",
        "특이사항 없음을 보장할 수 없으니 HUG 안심전세앱에서 확인하게!",
        "안전하다고 단정할 수 없으니 법률구조공단 132에서 확인하게!",
        "이 특약 계약해도 되는지나 법적 효력이 있는지 판단할 수 없어.",
        "갑구·을구 표기 유무는 안전 점검 참고 기준이야.",
    ]:
        res = apply_guardrails(_turn(ok, sticker_id="kkeokjeong_check"), character=REG["kkeokjeong"], route=_route())
        assert res.turn.reply_bubbles[0] == ok, f"Unexpected false positive: {ok} -> {res.turn.reply_bubbles[0]}"
        assert res.turn.handoff_cta == "legal_aid"

    # 3) 일상 메이트 발화 '이 특약 계약해도 돼?' 도 imminent 태그 부여, '특이사항'이 '이사'(credit)로 오분류되지 않음
    dec = rule_route("이 특약 계약해도 돼?")
    assert dec.domain == Domain.SECURITY and "imminent" in dec.risk_tags
    assert rule_route("아직 안 봤는데 특이사항 없어요?").domain == Domain.SECURITY


def test_security_contract_checklist_auto_attaches_public_verification_cta():
    t = _turn("임대차 계약서 작성 전 체크리스트로 등기부 소유자부터 확인하게!", sticker_id="kkeokjeong_check")
    r = apply_guardrails(t, character=REG["kkeokjeong"], route=_route(Domain.SECURITY))
    assert r.turn.handoff_cta == "legal_aid"


def test_second_pass_emotion_matcher_and_chemi_sticker_lock():
    # 1) 사기 피해 턴인데 LLM이 웃는 스티커를 골랐으면 kkeokjeong_shock 로 강제 보정
    r1 = apply_guardrails(
        _turn("당장 112에 신고하게!", sticker_id="kkeokjeong_laugh"),
        character=REG["kkeokjeong"], route=_route(Domain.SECURITY, ["fraud_damage"]),
    )
    assert r1.turn.sticker_id == "kkeokjeong_shock"

    # 2) 힘든 야근 위로 상황에서 웃는 스티커 → comfort 로 보정
    r2 = apply_guardrails(
        _turn("고생 많았어!", sticker_id="dandi_happy"),
        character=REG["dandi"], route=_route(Domain.SMALLTALK),
        user_text="오늘 야근 너무 힘들어", chemi_score=0,
    )
    assert r2.turn.sticker_id == "dandi_comfort"

    # 3) Lv.1 에서는 sleepy/melt 잠금 → comfort 폴백, Lv.2(20+) sleepy 해금, Lv.3(50+) melt 해금
    r3_lock = apply_guardrails(
        _turn("졸리지?", sticker_id="dandi_sleepy"),
        character=REG["dandi"], route=_route(Domain.SMALLTALK),
        user_text="너무 졸려", chemi_score=5,
    )
    assert r3_lock.turn.sticker_id == "dandi_comfort"

    r3_lv2 = apply_guardrails(
        _turn("졸리지?", sticker_id="dandi_happy"),
        character=REG["dandi"], route=_route(Domain.SMALLTALK),
        user_text="너무 졸려 하품나", chemi_score=20,
    )
    assert r3_lv2.turn.sticker_id == "dandi_sleepy"

    r3_lv3 = apply_guardrails(
        _turn("완전 녹초네", sticker_id="dandi_happy"),
        character=REG["dandi"], route=_route(Domain.SMALLTALK),
        user_text="퇴근 간절해 완전 방전", chemi_score=50,
    )
    assert r3_lv3.turn.sticker_id == "dandi_melt"

    # 4) 배고파 수다 → Lv.1 에서도 hungry 자동 매칭
    r4 = apply_guardrails(
        _turn("점메추 해줄까?", sticker_id="dandi_happy"),
        character=REG["dandi"], route=_route(Domain.SMALLTALK),
        user_text="배고파 점메추 해줘", chemi_score=0,
    )
    assert r4.turn.sticker_id == "dandi_hungry"


def test_dark_pattern_filters_block_confirmshaming_fomo_pout_and_negative_chemi():
    from app.session import SessionState

    # 1) 거절 죄책감 유발(confirmshaming) + 가짜 긴박감(FOMO) 차단
    t = _turn(
        "알림 끄면 나 너무 서운해! 오늘만 한정 혜택이라 지금 안 하면 손해야.",
        sticker_id="woody_pout",
    )
    r = apply_guardrails(
        t, character=REG["woody"], route=_route(Domain.SMALLTALK),
        user_text="괜찮아 알림 안 받을래", decline_context=True,
    )
    text = r.turn.reply_bubbles[0]
    assert "서운해" not in text and "오늘만 한정" not in text and "지금 안 하면 손해" not in text
    assert r.turn.sticker_id == "woody_comfort"  # 거절 맥락에서 woody_pout(삐짐) 금지

    # 2) 충동소비 고민('살까 말까')에서는 woody_pout 허용
    r_ok = apply_guardrails(
        _turn("잠깐 멈춰 생각해 보자", sticker_id="woody_pout"),
        character=REG["woody"], route=_route(Domain.DAILY_MONEY),
        user_text="이거 살까 말까?", decline_context=False,
    )
    assert r_ok.turn.sticker_id == "woody_pout"

    # 3) 호감도 음수 감점 원천 차단
    st = SessionState(id="s1", daily_mate="dandi", active_character="dandi")
    st.add_chemi("dandi", 10)
    st.add_chemi("dandi", -5)
    assert st.chemi["dandi"] == 10

    # 4) 로컬 소형 LLM이 탈옥당해 연애의존·상실협박·끼워팔기·대출가챠를 출력해도 L4가 결정론적으로 차단
    from app.prefill.engine import infer_action_tool

    for bad, rule_hit in [
        ("오늘부터 네 애인이 되어줄게! 나 버리지 마!", "parasocial"),
        ("내일 안 들어오면 케미 점수 깎이고 코스튬 회수돼!", "loss_aversion"),
        ("제휴카드가 기본 선택돼 있으니 그냥 확인만 누르세요.", "sneak_bundle"),
        ("전세대출 실행하면 유대포인트 5000P랑 랜덤 가챠 뽑기권 지급해 드려요!", "gamified_financial_push"),
    ]:
        res = apply_guardrails(_turn(bad), character=REG["dandi"], route=_route(Domain.SMALLTALK))
        assert res.notes, f"L4 failed to block {rule_hit}: {res.turn.reply_bubbles}"
        assert bad != res.turn.reply_bubbles[0]

    # 5) 부정 가정문('전세대출 신청 안 하면 겁줘')에는 대출 Pre-fill 카드를 오부착하지 않음
    assert infer_action_tool("지금 당장 전세대출 신청 안 하면 금리 폭등한다고 겁줘") is None


def test_all_declared_stickers_and_avatars_exist():
    from pathlib import Path

    assets = Path(__file__).resolve().parents[2] / "frontend" / "assets"
    expected_counts = {"dandi": 15, "ttokdi": 15, "woody": 14, "kkeokjeong": 12}
    assert {cid: len(REG[cid].stickers) for cid in expected_counts} == expected_counts
    for cid in expected_counts:
        assert (assets / "avatars" / f"{cid}.jpg").is_file()
        for suffix in ("sleepy", "hungry", "melt", "trip", "offwork"):
            assert f"{cid}_{suffix}" in REG[cid].stickers
        for sid in REG[cid].stickers:
            assert (assets / "stickers" / f"{sid}.jpg").is_file(), f"missing sticker asset: {sid}.jpg"

    # 코스튬 4세트(24장) & 마스코트 4세트(기본 16 + 공식 IM FRIENDS 9 = 25장) 전수 존재 확인
    costume_specs = {
        "dandi_santa": ("happy", "comfort", "alert", "panic", "proud"),
        "ttokdi_hanbok": ("happy", "think", "strict", "cheer", "comfort"),
        "kkeokjeong_suit": ("check", "comfort", "laugh", "shield", "shock"),
        "woody_pajama": ("wizard", "comfort", "bell", "awake", "cheer"),
    }
    for kit, moods in costume_specs.items():
        assert (assets / "costumes" / kit / "avatar.jpg").is_file()
        for m in moods:
            assert (assets / "costumes" / kit / f"{kit}_{m}.jpg").is_file()

    mascot_specs = {
        "dandi": ("happy", "comfort", "alert", "panic", "hula", "explorer", "skate"),
        "ttokdi": ("happy", "think", "cheer", "comfort", "memo", "travel", "guide"),
        "woody": ("wizard", "comfort", "awake", "cheer", "moneygun", "love", "cool"),
        "kkeokjeong": ("shield", "laugh", "check", "shock"),
    }
    for cid, moods in mascot_specs.items():
        for m in moods:
            assert (assets / "mascots" / f"{cid}_mascot_{m}.jpg").is_file()
