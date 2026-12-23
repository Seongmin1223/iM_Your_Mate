"""Upstage Solar 어댑터 · 금융 지식 팩(Mini-RAG) · L5 보이는 기억 노트 · Pre-fill 통합 테스트."""
from __future__ import annotations

import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app.characters.registry import load_registry
from app.config import Settings
from app.gateway.quota import can_chat, estimate_turn_tokens, quota_left, quota_limit
from app.knowledge.retriever import cards_by_id, format_knowledge_blocks, linked_cross_domain_hints, load_cards, retrieve_knowledge
from app.llm import solar as solar_mod
from app.llm.base import TurnContext
from app.llm.baze import BazeError, BazeGenerator, DEFAULT_BAZE_MODELS
from app.llm.demo import DemoGenerator
from app.llm.gemini import GeminiGenerator
from app.llm.solar import SolarError, SolarGenerator
from app.main import build_generator, create_app
from app.memory.notes import extract_memory_drafts, upsert_memory_note
from app.orchestration.prompts import build_messages, build_system_prompt
from app.prefill.engine import build_prefill
from app.schemas import Domain, MemoryNote, MemoryNoteDraft, RouteDecision
from app.session import SqliteSessionStore

FAST = dict(llm_provider="demo", typing_min_ms=0, typing_ms_per_char=0, typing_max_ms=0, session_backend="memory")


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def client():
    return TestClient(create_app(Settings(**FAST), generator=DemoGenerator(), serve_frontend=False))


# ================= 1. Upstage Solar 어댑터 =================

def test_provider_resolution_prefers_solar_then_gemini_then_demo():
    assert Settings(baze_api_key="bz-k", upstage_api_key="sk-up", gemini_api_key="gm").resolved_provider == "baze"
    assert Settings(upstage_api_key="sk-up", gemini_api_key="gm").resolved_provider == "solar"
    assert Settings(upstage_api_key="", gemini_api_key="gm").resolved_provider == "gemini"
    assert Settings(upstage_api_key="", gemini_api_key="").resolved_provider == "demo"
    assert Settings(llm_provider="gemini", upstage_api_key="sk-up", gemini_api_key="gm").resolved_provider == "gemini"
    gen = build_generator(Settings(llm_provider="solar", upstage_api_key="sk-test", solar_model="solar-pro-4"))
    assert isinstance(gen, SolarGenerator) and gen.mode == "solar:solar-pro-4"
    bgen = build_generator(Settings(llm_provider="baze", baze_api_key="bz-test"))
    assert isinstance(bgen, BazeGenerator) and bgen.models == DEFAULT_BAZE_MODELS
    assert bgen.mode == "baze:gemini-4-hydrogen"


@pytest.mark.anyio
async def test_baze_priority_order_and_failover_chain():
    tried = []
    seen_payloads = []

    def handler(req: httpx.Request) -> httpx.Response:
        assert str(req.url) == "https://api.baze.co/v1/gateway/chat/completions/"
        assert req.headers.get("authorization") == "Bearer bz-secret"
        body = json.loads(req.content)
        tried.append(body["model"])
        seen_payloads.append(body)
        # 1순위(hydrogen) 429, 2순위(neon) 503 → 3순위(gpt-6-luna) 성공
        if body["model"] == "gemini-4-hydrogen":
            return httpx.Response(429, json={"error": "rate limit"})
        if body["model"] == "gemini-4-neon":
            return httpx.Response(503, json={"error": "upstream busy"})
        return httpx.Response(200, json={
            "choices": [{"message": {"content": json.dumps({"domain": "credit", "confidence": 0.91})}}]
        })

    gen = BazeGenerator("bz-secret", client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    assert list(gen.models) == [
        "gemini-4-hydrogen", "gemini-4-neon", "gpt-6-luna", "gpt-6.1-terra", "gpt-6-sol", "gpt-6.1-sol",
    ]
    res = await gen.classify("전세대출 문의")
    assert res == (Domain.CREDIT, 0.91)
    assert tried == ["gemini-4-hydrogen", "gemini-4-neon", "gpt-6-luna"]
    assert gen.mode == "baze:gpt-6-luna"
    # Gemini 4 / GPT-6 는 temperature 미전달 + 충분한 max_tokens + strict json_schema
    assert all("temperature" not in p and p["max_tokens"] >= 4096 for p in seen_payloads)
    assert all(p["response_format"]["type"] == "json_schema" for p in seen_payloads)


@pytest.mark.anyio
async def test_baze_stops_immediately_on_401_and_falls_back_400_to_json_object():
    auth_calls = []

    def bad_key(_req: httpx.Request) -> httpx.Response:
        auth_calls.append(1)
        return httpx.Response(401, json={"error": "invalid key"})

    gen401 = BazeGenerator("bad", client=httpx.AsyncClient(transport=httpx.MockTransport(bad_key)))
    with pytest.raises(BazeError) as err:
        await gen401.classify("안녕")
    assert err.value.status == 401 and len(auth_calls) == 1

    formats = []

    def strict_400(req: httpx.Request) -> httpx.Response:
        body = json.loads(req.content)
        formats.append((body["model"], body["response_format"]["type"]))
        if body["response_format"]["type"] == "json_schema":
            return httpx.Response(400, json={"error": "strict unsupported"})
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"domain": "smalltalk", "confidence": 0.9}'}}]})

    gen400 = BazeGenerator("ok", client=httpx.AsyncClient(transport=httpx.MockTransport(strict_400)))
    assert await gen400.classify("안녕") == (Domain.SMALLTALK, 0.9)
    assert formats == [("gemini-4-hydrogen", "json_schema"), ("gemini-4-hydrogen", "json_object")]



@pytest.mark.anyio
async def test_solar_generate_turn_sends_structured_schema_and_parses():
    seen = {}

    def handler(req: httpx.Request) -> httpx.Response:
        seen["url"] = str(req.url)
        seen["auth"] = req.headers.get("authorization")
        seen["body"] = json.loads(req.content)
        payload = {
            "action_narration": "안경을 척 올리며",
            "sticker_id": "ttokdi_scan",
            "reply_bubbles": ["스트레스 DSR 3단계 기준으로 마통 한도부터 보자!"],
            "suggested_replies": ["원샷한도조회 해볼래"],
            "tool_call": {"name": "oneshot_limit_check", "summary": "원샷 한도조회 준비"},
            "checklist_add": "미사용 마통 정리",
            "memory_note": {
                "category": "profile",
                "key": "profile.income_band",
                "summary": "연 소득 약 3,500만 원대",
                "value": "3,500만 원",
            },
            "chemi_delta": 2,
            "handoff_cta": "oneshot",
        }
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(payload, ensure_ascii=False)}}]})

    reg = load_registry()
    gen = SolarGenerator("up-secret", "solar-pro-4", client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    ctx = TurnContext(
        character=reg["ttokdi"],
        user_text="연봉 3500인데 마통 있으면 한도 줄어?",
        history=[],
        route=RouteDecision(domain=Domain.CREDIT, confidence=0.95),
        names={c.id: c.name for c in reg.all()},
        mode="specialist",
    )
    turn = await gen.generate_turn(ctx)

    assert seen["url"] == "https://api.upstage.ai/v1/chat/completions"
    assert seen["auth"] == "Bearer up-secret"
    assert seen["body"]["response_format"]["type"] == "json_schema"
    assert seen["body"]["response_format"]["json_schema"]["schema"]["additionalProperties"] is False
    assert seen["body"]["reasoning_effort"] == "low"
    assert turn.tool_call and turn.tool_call.name == "oneshot_limit_check"
    assert turn.memory_note and turn.memory_note.key == "profile.income_band"


@pytest.mark.anyio
async def test_solar_falls_back_to_json_object_on_400():
    calls = []

    def handler(req: httpx.Request) -> httpx.Response:
        body = json.loads(req.content)
        calls.append(body["response_format"]["type"])
        if len(calls) == 1:
            return httpx.Response(400, json={"error": {"message": "json_schema unsupported"}})
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"domain": "credit", "confidence": 0.88}'}}]})

    gen = SolarGenerator("k", "solar-pro", client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    res = await gen.classify("전세대출 문의")
    assert res == (Domain.CREDIT, 0.88)
    assert calls == ["json_schema", "json_object"]


@pytest.mark.anyio
async def test_solar_retries_once_on_503_then_fails(monkeypatch):
    monkeypatch.setattr(solar_mod, "RETRY_DELAY_SEC", 0)
    statuses = iter([503, 200])

    def handler(_req: httpx.Request) -> httpx.Response:
        st = next(statuses)
        if st != 200:
            return httpx.Response(st, json={"error": "busy"})
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"domain": "smalltalk", "confidence": 0.9}'}}]})

    gen = SolarGenerator("k", "solar-pro-4", client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    assert await gen.classify("안녕") == (Domain.SMALLTALK, 0.9)

    gen_fail = SolarGenerator("k", "solar-pro-4", client=httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _r: httpx.Response(503, json={}))))
    with pytest.raises(SolarError) as e:
        await gen_fail.classify("안녕")
    assert e.value.status == 503


@pytest.mark.anyio
async def test_gemini4_hydrogen_clamps_minimal_to_low_and_omits_temperature():
    seen = []

    def handler(req: httpx.Request) -> httpx.Response:
        body = json.loads(req.content)
        seen.append((str(req.url), body["generationConfig"]))
        if len(seen) == 1:
            out = {"domain": "smalltalk", "confidence": 0.95}
        else:
            out = {
                "action_narration": "반갑게 손을 흔들며",
                "sticker_id": "dandi_proud",
                "reply_bubbles": ["안녕! 오늘도 화이팅이야!"],
                "suggested_replies": ["오늘 야근 힘들어"],
                "tool_call": {"name": "none", "summary": ""},
                "checklist_add": None,
                "memory_note": None,
                "chemi_delta": 1,
                "handoff_cta": "none",
            }
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": json.dumps(out, ensure_ascii=False)}]}}]})

    reg = load_registry()
    gen = GeminiGenerator("gm-key", "gemini-4-hydrogen", client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    assert await gen.classify("안녕~") == (Domain.SMALLTALK, 0.95)

    ctx = TurnContext(
        character=reg["dandi"], user_text="안녕~", history=[],
        route=RouteDecision(domain=Domain.SMALLTALK, confidence=0.95),
        names={c.id: c.name for c in reg.all()}, mode="daily",
    )
    turn = await gen.generate_turn(ctx)
    assert turn.reply_bubbles == ["안녕! 오늘도 화이팅이야!"]

    for url, cfg in seen:
        assert "gemini-4-hydrogen:generateContent" in url
        assert cfg["thinkingConfig"] == {"thinkingLevel": "low"}   # minimal 대신 low (4.x 400 방지)
        assert "temperature" not in cfg
        assert cfg["maxOutputTokens"] >= 1536


# ================= 2. 금융 지식 팩 & 경량 검색기 =================

def test_knowledge_retriever_matches_core_scenarios():
    c1 = retrieve_knowledge(Domain.CREDIT, "마통 안 쓰는데 DSR 3단계에 잡혀?")
    assert c1 and c1[0].id == "credit_stress_dsr_3"
    assert any("1.5%" in f for f in c1[0].facts)

    c2 = retrieve_knowledge(Domain.SPENDING, "청년월세 지원금 신청 조건이 뭐야?")
    assert c2 and c2[0].id == "spending_youth_rent_subsidy"
    assert any("24개월" in f for f in c2[0].facts)

    c3 = retrieve_knowledge(Domain.SPENDING, "월세 세액공제 한도 얼마야?")
    assert c3 and c3[0].id == "spending_rent_tax_credit"
    assert any("1,400만 원" in f for f in c3[0].facts)

    c4 = retrieve_knowledge(Domain.ASSET, "급전 필요한데 적금 중도해지해야 해?")
    assert c4 and c4[0].id == "asset_cancel_vs_deposit_loan"

    c5 = retrieve_knowledge(Domain.SECURITY, "전세 계약서 특약이랑 등기부 봐줘")
    assert c5 and c5[0].id == "security_lease_contract"

    # 순수 수다는 지식을 안 붙이고, 금융 용어 질문(term_explain)만 근거를 찾는다
    assert retrieve_knowledge(Domain.SMALLTALK, "오늘 날씨 좋다") == []
    c_term = retrieve_knowledge(Domain.SMALLTALK, "ISA가 뭐야?", risk_tags=["term_explain"])
    assert c_term and c_term[0].id == "asset_isa_irp_tax"


def test_knowledge_packs_are_split_and_cross_linked():
    all_cards = load_cards()
    by_id = cards_by_id()
    assert len(all_cards) == 17
    assert {c.domain for c in all_cards} == {Domain.CREDIT, Domain.SPENDING, Domain.ASSET, Domain.SECURITY, Domain.DAILY_MONEY}
    # 모든 related_cards 링크 유효성 및 타 영역 연계(예: 전세대출 ↔ 계약서, 청년월세 ↔ 청약통장) 확인
    for c in all_cards:
        assert all(ref in by_id for ref in c.related_cards)
    jeonse = [by_id["credit_jeonse_roadmap"]]
    hints = linked_cross_domain_hints(jeonse)
    assert any("iM꺽정" in h for h in hints)
    blocks = format_knowledge_blocks(jeonse)
    assert any("타 영역 연계 참고" in b and "iM꺽정" in b for b in blocks)

    # 기억 노트 key(housing.rent_amount)가 월세 관련 카드를 부스팅하는지 확인
    rent_note = MemoryNote(id="m1", category="housing", key="housing.rent_amount",
                           summary="월세 약 50만 원", value="500,000원", source_character="dandi")
    boosted = retrieve_knowledge(Domain.SPENDING, "놓치는 혜택 없어?", memory_notes=[rent_note])
    assert any(c.id in {"spending_youth_rent_subsidy", "spending_rent_tax_credit"} for c in boosted)


def test_daily_quota_resets_next_day_and_keeps_share_bonus():
    from app.session import SessionState
    s = Settings(quota_enabled=True, quota_daily_tokens=600, quota_share_tokens=200)
    st = SessionState(id="q1", daily_mate="dandi", active_character="dandi")

    # 작업 무게 + 과업 진행 단계별 점진 차감 검증 (멀티턴 과업 1건 ≈ 100~115토큰 → 하루 600토큰 ≈ 6과업)
    c_chat, _ = estimate_turn_tokens(domain=Domain.SMALLTALK, situation="chat")
    c_term, _ = estimate_turn_tokens(domain=Domain.SMALLTALK, situation="chat", risk_tags=["term_explain"])
    c_daily, _ = estimate_turn_tokens(domain=Domain.DAILY_MONEY, situation="chat", has_tool=True)
    c_start, _ = estimate_turn_tokens(domain=Domain.CREDIT, situation="chat", handoff_cta="oneshot", has_knowledge=True, task_step=0)
    c_follow, _ = estimate_turn_tokens(domain=Domain.CREDIT, situation="chat", has_knowledge=True, task_step=1)
    c_follow_exec, _ = estimate_turn_tokens(domain=Domain.CREDIT, situation="chat", handoff_cta="oneshot", has_knowledge=True, task_step=1)
    c_fraud, _ = estimate_turn_tokens(domain=Domain.SECURITY, situation="chat", risk_tags=["fraud_damage"])
    assert (c_chat, c_term, c_daily, c_start, c_follow, c_follow_exec, c_fraud) == (10, 15, 40, 60, 20, 30, 0)

    # 하루 600토큰 = 핵심 과업(100토큰) 6회 수행 후 소진
    assert quota_left(st, s, today="2026-12-17") == 600 and quota_limit(st, s, today="2026-12-17") == 600
    for _ in range(6):
        st.record_turn("2026-12-17", tokens=100)
    assert quota_left(st, s, today="2026-12-17") == 0
    assert can_chat(st, s, today="2026-12-17") is False

    # 당일 친구 공유 보상으로 +200토큰(과업 약 2건) 충전
    st.record_share("2026-12-17")
    assert quota_left(st, s, today="2026-12-17") == 200
    assert can_chat(st, s, today="2026-12-17") is True

    # 다음 날(KST 자정 경과)이면 일일 무료 토큰 600 자동 초기화
    assert quota_left(st, s, today="2026-12-18") == 600
    assert st.daily_tokens_used == 0 and st.turns_used == 6


def test_task_in_progress_never_cuts_off_at_zero_tokens():
    app = create_app(Settings(**FAST, quota_enabled=True, quota_daily_tokens=70, quota_share_tokens=200),
                     generator=DemoGenerator(), serve_frontend=False)
    c = TestClient(app)

    # 1) 일상 메이트에서 전세 상담 제안(+15) → 수락으로 전문 모드 첫 상담(+60 → 합계 75, 잔여 0)
    r1 = c.post("/api/chat", json={"daily_mate": "woody", "message": "자취방 만기인데 이사 갈까?"}).json()
    sid = r1["session_id"]
    assert r1["offer"]["to_character"] == "ttokdi" and r1["token_cost"] == 15

    r2 = c.post("/api/chat", json={"session_id": sid, "daily_mate": "woody", "accept_offer": True}).json()
    assert r2["mode"] == "specialist" and r2["token_cost"] == 60 and r2["quota_left"] == 0

    # 2) 토큰이 0이어도 전문 과업 진행 중 후속 턴(+30)은 끊기지 않고 점진 차감되며 이어진다 (task_grace=True)
    r3 = c.post("/api/chat", json={"session_id": sid, "daily_mate": "woody", "message": "안 쓰는 마통 있는데 DSR 줄어?"})
    assert r3.status_code == 200
    b3 = r3.json()
    assert b3["mode"] == "specialist" and b3["token_cost"] == 30 and b3["task_grace"] is True

    # 2-b) 사전 입력 확인 시트 실행도 소량(+10) 점진 차감된다
    pf_ok = c.post(f"/api/sessions/{sid}/prefill/confirm")
    assert pf_ok.status_code == 200 and pf_ok.json()["token_cost"] == 10

    # 3) 과업을 마치고 일상으로 돌아간 뒤 새 잡담을 시작할 때만 429 제한
    r4 = c.post("/api/chat", json={"session_id": sid, "daily_mate": "woody", "target_character": "woody"})
    assert r4.status_code == 200 and r4.json()["mode"] == "daily"

    r5 = c.post("/api/chat", json={"session_id": sid, "daily_mate": "woody", "message": "오늘 날씨 좋다"})
    assert r5.status_code == 429

    # 4) 예외: 토큰이 0이어도 사기 피해 긴급 대응은 안전 최우선이라 절대 막지 않는다 (0토큰 무료 보호)
    r6 = c.post("/api/chat", json={"session_id": sid, "daily_mate": "woody", "message": "택배 문자 링크 눌렀어"})
    assert r6.status_code == 200 and r6.json()["active_character"] == "kkeokjeong" and r6.json()["token_cost"] == 0


def test_mate_shop_theme_costume_invite_and_im_perk(client):
    r1 = client.post("/api/chat", json={"daily_mate": "woody", "message": "안녕"}).json()
    sid = r1["session_id"]
    # 기본 일일 에너지 한도 800 확인
    assert r1["quota_limit"] == 800

    # 상점 조회: 기본 웰컴 민트 잎 100잎 이상 보유 (테마 3 + 코스튬 4 + 커피 1 = 8종)
    shop = client.get(f"/api/sessions/{sid}/shop").json()
    assert shop["leaves"] >= 100 and len(shop["items"]) == 8
    assert shop["mascot_mode"] is False
    assert shop["expression_unlocks"]["woody"]["unlocked_count"] == 12  # Lv.1: sleepy·melt 2종 잠금

    # 금소법 준수: 사전 입력(금융거래) 확인은 민트 잎을 적립하지 않는다
    client.post(f"/api/sessions/{sid}/prefill/confirm")
    assert client.get(f"/api/sessions/{sid}/shop").json()["leaves"] == shop["leaves"]

    # 채팅방 테마 확정 교환 및 즉시 장착 (80잎)
    bought = client.post(f"/api/sessions/{sid}/shop/theme_mint_night").json()
    assert bought["equipped_theme"] == "theme_mint_night" and bought["leaves"] == shop["leaves"] - 80

    # 친구 초대/케미 무료 해금 코스튬(잠옷 우디)은 조건 미달 시 400 → /share 후 무료 해금·장착 성공
    assert client.post(f"/api/sessions/{sid}/shop/costume_woody_pajama").status_code == 400
    client.post(f"/api/sessions/{sid}/share")
    unlocked = client.post(f"/api/sessions/{sid}/shop/costume_woody_pajama").json()
    assert unlocked["equipped_costumes"]["woody"] == "costume_woody_pajama"

    # 민트 잎 조기 교환으로 산타 단디도 동시 장착 가능 (캐릭터별 독립 착용)
    santa = client.post(f"/api/sessions/{sid}/shop/costume_dandi_santa").json()
    assert santa["equipped_costumes"]["dandi"] == "costume_dandi_santa"
    assert santa["equipped_costumes"]["woody"] == "costume_woody_pajama"

    # 원래 마스코트 모드 무료 토글 (Lv.1~)
    masc = client.post(f"/api/sessions/{sid}/mascot/toggle").json()
    assert masc["mascot_mode"] is True

    # iM 주거래 우대(에너지 2배)는 기본 꺼짐: 거래 실적과 AI 이용량을 묶지 않는다
    assert client.post(f"/api/sessions/{sid}/perk/toggle").status_code == 404

    # 커피 선물로 에너지 회복 (60잎) — 산타 단디 조기 교환(100잎) 후 남은 잎으로 회복하려면 친구 1회 추가 공유 후 확인
    client.post(f"/api/sessions/{sid}/share")
    restored = client.post(f"/api/sessions/{sid}/shop/perk_energy_coffee").json()
    assert restored["quota_left"] == restored["quota_limit"]


def test_chemi_unlocks_costumes_free_and_expressions_progressively():
    from app.shop import ITEMS_BY_ID, is_free_unlocked
    reg = load_registry()
    dandi = reg["dandi"]

    # 친밀도별 표정 해금: Lv.1(sleepy/melt 잠금) → Lv.2(sleepy 해금) → Lv.3(melt 해금)
    assert "dandi_sleepy" not in dandi.unlocked_stickers(5)
    assert "dandi_melt" not in dandi.unlocked_stickers(5)
    assert "dandi_hungry" in dandi.unlocked_stickers(5)
    assert "dandi_sleepy" in dandi.unlocked_stickers(20)
    assert "dandi_melt" not in dandi.unlocked_stickers(20)
    assert "dandi_melt" in dandi.unlocked_stickers(50)

    # 케미 도달 시 코스튬 무료 해금
    assert is_free_unlocked(ITEMS_BY_ID["costume_dandi_santa"], {"dandi": 19}, 0) is False
    assert is_free_unlocked(ITEMS_BY_ID["costume_dandi_santa"], {"dandi": 20}, 0) is True
    assert is_free_unlocked(ITEMS_BY_ID["costume_woody_pajama"], {"woody": 20}, 0) is True
    assert is_free_unlocked(ITEMS_BY_ID["costume_ttokdi_hanbok"], {"ttokdi": 49}, 0) is False
    assert is_free_unlocked(ITEMS_BY_ID["costume_ttokdi_hanbok"], {"ttokdi": 50}, 0) is True
    assert is_free_unlocked(ITEMS_BY_ID["costume_kkeokjeong_suit"], {"kkeokjeong": 50}, 0) is True


def test_demo_chemi_boost_unlocks_costumes_expressions_and_memory_slots(client):
    r1 = client.post("/api/chat", json={"daily_mate": "dandi", "message": "안녕"}).json()
    sid = r1["session_id"]

    # 1) 발표용 버튼: 단디 +20 → Lv.2 달성(졸림 표정 + 산타 단디 무료 해금)
    b1 = client.post(f"/api/sessions/{sid}/demo/chemi", json={"character": "dandi", "delta": 20}).json()
    assert b1["chemi"]["dandi"] >= 20
    assert b1["expression_unlocks"]["dandi"]["unlocked_count"] == 14  # sleepy 해금, melt 아직 잠금
    santa = next(i for i in b1["items"] if i["id"] == "costume_dandi_santa")
    assert santa["owned"] is True and santa["chemi_unlocked"] is True

    # 2) 발표용 버튼: 전체 Lv.3(50점) → 전체 코스튬 해금 + 기억 노트 16칸 확장
    b2 = client.post(f"/api/sessions/{sid}/demo/chemi", json={"character": "all", "score": 50}).json()
    assert b2["memory_limit"] == 16
    assert b2["expression_unlocks"]["dandi"]["unlocked_count"] == 15  # melt 까지 전체 해금
    assert all(i["owned"] is True for i in b2["items"] if i["kind"] == "costume")

    # 3) Lv.4(80점) → 기억 노트 20칸 확장, 0점 초기화 → 다시 12칸
    b3 = client.post(f"/api/sessions/{sid}/demo/chemi", json={"character": "all", "score": 80}).json()
    assert b3["memory_limit"] == 20
    b0 = client.post(f"/api/sessions/{sid}/demo/chemi", json={"character": "all", "score": 0}).json()
    assert b0["memory_limit"] == 12 and b0["chemi"]["dandi"] == 0


def test_chemi_stage_evolves_prompt_tone_and_expands_memory_slots():
    from app.characters.registry import chemi_stage_for, effective_memory_limit
    reg = load_registry()

    assert chemi_stage_for(0)[2] == "Lv.1 첫 만남"
    assert chemi_stage_for(25)[2] == "Lv.2 편한 사이"
    assert chemi_stage_for(55)[2] == "Lv.3 찐친 메이트"
    assert chemi_stage_for(85)[2] == "Lv.4 단골 파트너"

    # 케미 Lv.3(50+) → 기억 노트 16칸, Lv.4(80+) → 20칸 확장
    assert effective_memory_limit(12, {"dandi": 10}) == 12
    assert effective_memory_limit(12, {"dandi": 50}) == 16
    assert effective_memory_limit(12, {"dandi": 85}) == 20

    # 캐릭터별 호감도 단계에 맞춘 성격·말투 프롬프트 주입 확인
    for cid in ("dandi", "ttokdi", "woody", "kkeokjeong"):
        c = reg[cid]
        ctx_lv1 = TurnContext(
            character=c, user_text="안녕", history=[], route=RouteDecision(domain=Domain.SMALLTALK, confidence=1.0),
            names={x.id: x.name for x in reg.all()}, chemi_score=5,
        )
        ctx_lv3 = TurnContext(
            character=c, user_text="안녕", history=[], route=RouteDecision(domain=Domain.SMALLTALK, confidence=1.0),
            names={x.id: x.name for x in reg.all()}, chemi_score=65,
        )
        p1, p3 = build_system_prompt(ctx_lv1), build_system_prompt(ctx_lv3)
        assert "Lv.1 첫 만남" in p1 and c.chemi_stages["lv1"] in p1
        assert "Lv.3 찐친 메이트" in p3 and c.chemi_stages["lv3"] in p3
        assert "연애 감정이나 과도한 의존" in p3


def test_prompt_injects_knowledge_and_memory_notes():
    reg = load_registry()
    cards = retrieve_knowledge(Domain.CREDIT, "DSR 알려줘")
    note = MemoryNote(id="n1", category="housing", key="housing.deposit",
                      summary="검토 중인 보증금 약 1억 원", value="1억 원", source_character="ttokdi")
    ctx = TurnContext(
        character=reg["ttokdi"],
        user_text="DSR 알려줘",
        history=[],
        route=RouteDecision(domain=Domain.CREDIT, confidence=0.9),
        names={c.id: c.name for c in reg.all()},
        mode="specialist",
        memory_notes=[note],
        knowledge_blocks=format_knowledge_blocks(cards),
    )
    sys_prompt = build_system_prompt(ctx)
    assert "검증된 금융 기준" in sys_prompt and "1.5%" in sys_prompt
    assert "메이트 기억 노트" in sys_prompt and "검토 중인 보증금 약 1억 원" in sys_prompt
    msgs = build_messages(ctx)
    assert msgs[0]["role"] == "system" and msgs[-1] == {"role": "user", "content": "DSR 알려줘"}


# ================= 3. L5 보이는 기억 노트 =================

def test_memory_extract_cap_pii_firewall_and_delete(client, tmp_path):
    # 추상화 추출
    drafts = extract_memory_drafts("대구 살고 연봉 3,500이야. 월세 50만 원 매달 25일에 나가.")
    keys = {d.key for d in drafts}
    assert {"profile.region", "housing.rent_amount", "housing.rent_day"} <= keys
    # 소득은 기억 노트에 남기지 않는다 (규칙 추출에서도, 모델이 다른 key로 내보내도)
    assert not any("income" in k for k in keys)
    for bad in (
        MemoryNoteDraft(category="profile", key="profile.income_band", summary="연 소득 약 3,500만 원대", value="3,500만 원"),
        MemoryNoteDraft(category="profile", key="annual_salary", summary="연봉 1억 원 직장인", value="1억 원"),
        MemoryNoteDraft(category="profile", key="job", summary="소득 약 4천", value="4천"),
    ):
        assert upsert_memory_note([], bad, source_character="ttokdi", turn=1) is None

    # PII 방화벽: 정형 개인정보·마스킹 토큰 포함 시 저장 차단
    notes: list[MemoryNote] = []
    blocked = upsert_memory_note(
        notes,
        MemoryNoteDraft(category="profile", key="bad", summary="내 계좌 110-123-456789", value="110-123-456789"),
        source_character="woody", turn=1,
    )
    assert blocked is None and notes == []

    # 상한성 저장 (max_notes=2) & 동일 key 덮어쓰기
    for i in range(3):
        upsert_memory_note(
            notes,
            MemoryNoteDraft(category="goal", key=f"goal.k{i}", summary=f"목표 {i}", value=str(i)),
            source_character="woody", turn=i, max_notes=2,
        )
    assert [n.key for n in notes] == ["goal.k1", "goal.k2"]
    upsert_memory_note(
        notes,
        MemoryNoteDraft(category="goal", key="goal.k1", summary="목표 1 수정", value="1b"),
        source_character="woody", turn=5, max_notes=2,
    )
    assert len(notes) == 2 and notes[-1].summary == "목표 1 수정"

    # API 통합 + 물리적 단절(reset-context?clear=true 후에도 기억 노트 유지) + 개별 삭제
    r1 = client.post("/api/chat", json={"daily_mate": "woody", "message": "대구 살고 월세 50만 원 매달 25일에 나가"}).json()
    sid = r1["session_id"]
    assert len(r1["memory_saved"]) >= 2

    # 민감정보 수동 저장은 422로 거절
    bad_res = client.post(f"/api/sessions/{sid}/memory", json={
        "category": "profile", "key": "rrn", "summary": "주민번호 990101-1234567", "value": "",
    })
    assert bad_res.status_code == 422

    # 대화 기록을 완전히 지워도(물리적 단절) 기억 노트는 남아 있음
    client.post(f"/api/sessions/{sid}/reset-context?clear=true")
    assert client.get(f"/api/sessions/{sid}/messages").json() == []
    mem_list = client.get(f"/api/sessions/{sid}/memory").json()
    assert len(mem_list) >= 2

    # 항목 개별 삭제
    target_id = mem_list[0]["id"]
    assert client.delete(f"/api/sessions/{sid}/memory/{target_id}").json()["removed"] == 1
    assert len(client.get(f"/api/sessions/{sid}/memory").json()) == len(mem_list) - 1

    # SQLite 왕복 직렬화 검증
    store = SqliteSessionStore(tmp_path / "mem.db")
    st = store.create("woody")
    upsert_memory_note(st.memory_notes, drafts[0], source_character="woody", turn=1)
    store.save(st)
    reloaded = SqliteSessionStore(tmp_path / "mem.db").get(st.id)
    assert reloaded and len(reloaded.memory_notes) == 1 and reloaded.memory_notes[0].key == drafts[0].key


# ================= 4. 목 데이터 + 기억 노트 Pre-fill =================

def test_prefill_combines_memory_notes_and_mock_bank(client):
    r1 = client.post("/api/chat", json={
        "daily_mate": "ttokdi",
        "message": "대구 살고 연봉 3,500에 보증금 1억이야",
    }).json()
    sid = r1["session_id"]

    # 원샷 한도조회 Pre-fill: 기억 노트(보증금·지역) + 이번 대화(소득, 저장 안 함) + 목 계좌(신용점수·마통 한도) 결합
    pf = client.get(f"/api/sessions/{sid}/prefill/oneshot_limit_check").json()
    # 세션 없이 바로 미리보기 엔드포인트도 정상 응답
    pv = client.get("/api/prefill/preview/jeonse_loan_apply")
    assert pv.status_code == 200 and "전세" in pv.json()["title"] and len(pv.json()["fields"]) >= 3
    by_key = {f["key"]: f for f in pf["fields"]}
    assert by_key["income"]["source"] == "chat_context" and "3,500" in by_key["income"]["value"]
    assert not any("3,500" in n["value"] for n in client.get(f"/api/sessions/{sid}/memory").json())
    assert by_key["deposit"]["source"] == "memory_note" and "1억" in by_key["deposit"]["value"]
    assert by_key["region"]["source"] == "memory_note" and by_key["region"]["value"] == "대구"
    assert by_key["credit_score"]["source"] == "mock_bank"

    # 대화 중 실행 도구(balance_fill)도 기억 노트(월세 50만 원) + 목 계좌로 자동 Pre-fill
    r2 = client.post("/api/chat", json={
        "session_id": sid,
        "daily_mate": "ttokdi",
        "message": "이번 주 월세 50만 원 나가는데 통장 괜찮아?",
    }).json()
    tc = r2["turn"]["tool_call"]
    assert tc and tc["name"] == "balance_fill" and tc["prefill"] is not None
    pf2 = {f["key"]: f for f in tc["prefill"]["fields"]}
    assert pf2["schedule"]["source"] == "memory_note" and "500,000원" in pf2["schedule"]["value"]
    assert pf2["to_account"]["source"] == "mock_bank" and "4821" in pf2["to_account"]["value"]

    # 직접 단위 호출: 트리거 슬롯 + 기억 노트 우선순위 확인
    travel_notes = [
        MemoryNote(id="t1", category="goal", key="goal.travel", summary="여행 계획: 오사카 3박 4일",
                   value="오사카 3박 4일", source_character="dandi"),
        MemoryNote(id="t2", category="goal", key="goal.travel_budget", summary="여행·환전 예산 50만 원",
                   value="50만 원", source_character="dandi"),
    ]
    fx_pf = build_prefill("fx_exchange", memory_notes=travel_notes, slots={"rate": "889"})
    assert fx_pf is not None
    fx_map = {f.key: f for f in fx_pf.fields}
    assert fx_map["currency"].source == "trigger_slot" and "889" in fx_map["currency"].value
    assert fx_map["trip"].source == "memory_note" and "오사카" in fx_map["trip"].value


def test_deposit_and_jeonse_prefill_with_autofill_suggestions_and_delegation_scope(client):
    # 1) 우디(C) 적금 중도해지 고민 → 예적금담보대출 Pre-fill 초안 + 상환방식은 빈칸(사용자 선택·자동완성 후보)
    r_woody = client.post("/api/chat", json={
        "daily_mate": "dandi",
        "target_character": "woody",
        "message": "세븐적금 180만 원 모았는데 100만 원 2주 급해, 깰까?",
    }).json()
    tc = r_woody["turn"]["tool_call"]
    assert tc and tc["name"] == "deposit_collateral_loan" and tc["requires_confirmation"] is True
    pf = tc["prefill"]
    assert pf["scope_ai"] and pf["scope_user"]
    by_key = {f["key"]: f for f in pf["fields"]}
    assert "세븐적금" in by_key["collateral"]["value"]
    assert by_key["loan_amount"]["value"] == "1,000,000원"
    assert by_key["expected_term"]["value"] == "14일 (2주)"
    assert by_key["repay_type"]["value"] == ""  # 사용자에게 선택을 넘김
    assert len(by_key["repay_type"]["suggestions"]) >= 2

    # 2) 똑디(A) 전세대출 질문 → 무방문전세대출 Pre-fill 초안 + 상품 경로는 빈칸(버팀목 vs HF/SGI 사용자 선택)
    r_ttokdi = client.post("/api/chat", json={
        "session_id": r_woody["session_id"],
        "target_character": "ttokdi",
        "message": "보증금 2억 전세대출 알아보고 있어",
    }).json()
    tc2 = r_ttokdi["turn"]["tool_call"]
    assert tc2 and tc2["name"] == "jeonse_loan_apply" and tc2["requires_confirmation"] is True
    pf2 = {f["key"]: f for f in tc2["prefill"]["fields"]}
    assert pf2["product_track"]["value"] == ""
    assert any("버팀목" in s["value"] for s in pf2["product_track"]["suggestions"])
    assert any("무방문전세대출" in s["value"] for s in pf2["product_track"]["suggestions"])
    assert "2억" in pf2["deposit"]["value"]
    assert pf2["income"]["value"] == "" and len(pf2["income"]["suggestions"]) >= 2


def test_income_is_used_in_turn_but_never_remembered(client):
    # "연봉 1억" + "보증금 2억" → 보증금은 기억 노트, 소득은 그 대화 Pre-fill에만 쓰고 저장하지 않는다
    r1 = client.post("/api/chat", json={
        "daily_mate": "dandi",
        "message": "대구 살고 연봉 1억이야. 보증금 2억 전세 알아보고 있어",
    }).json()
    sid = r1["session_id"]
    notes = client.get(f"/api/sessions/{sid}/memory").json()
    assert not any("1억" in n["value"] or "income" in n["key"] for n in notes)

    pf_j = client.get(f"/api/sessions/{sid}/prefill/jeonse_loan_apply").json()
    j_map = {f["key"]: f for f in pf_j["fields"]}
    assert j_map["income"]["source"] == "chat_context" and "1억" in j_map["income"]["value"]
    assert j_map["deposit"]["source"] == "memory_note" and "2억" in j_map["deposit"]["value"]

    # 예전 데이터에 소득 노트가 남아 있어도 Pre-fill은 그것을 쓰지 않는다
    legacy = [
        MemoryNote(id="f1", category="profile", key="annual_salary", summary="연봉 1억 원 직장인", value="1억 원", source_character="ttokdi"),
        MemoryNote(id="f2", category="housing", key="jeonse_budget", summary="희망 보증금 2억 5천만 원", value="2억 5천만 원", source_character="ttokdi"),
    ]
    f_map = {f.key: f for f in build_prefill("jeonse_loan_apply", memory_notes=legacy).fields}
    assert f_map["income"].value == ""
    assert f_map["deposit"].source == "memory_note" and "2억 5천" in f_map["deposit"].value


def test_checklist_toggle_tracks_progress_n_of_N(client):
    r1 = client.post("/api/chat", json={
        "daily_mate": "dandi",
        "target_character": "ttokdi",
        "message": "보증금 2억 전세대출 알아보고 있어",
    }).json()
    sid = r1["session_id"]
    sess = client.get(f"/api/sessions/{sid}").json()
    assert len(sess["checklist"]) >= 1 and sess["completed_checklist"] == []

    first_item = sess["checklist"][0]
    t1 = client.post(f"/api/sessions/{sid}/checklist/toggle", json={"item": first_item}).json()
    assert first_item in t1["completed_checklist"]
    t2 = client.post(f"/api/sessions/{sid}/checklist/toggle", json={"item": first_item}).json()
    assert first_item not in t2["completed_checklist"]


def test_financial_journey_pipeline_tracks_ai_public_and_bank_stages(client):
    # 1) 똑디 전세 상담 → 전세자금 준비 1/5 단계 자동 생성 (현재 2단계: 공공검증 진행 중)
    r1 = client.post("/api/chat", json={
        "daily_mate": "dandi",
        "target_character": "ttokdi",
        "message": "보증금 2억 전세대출 알아보고 있어",
    }).json()
    sid = r1["session_id"]
    j1 = {j["id"]: j for j in client.get(f"/api/sessions/{sid}").json()["journeys"]}
    assert j1["jeonse"]["completed"] == 1 and j1["jeonse"]["total"] == 5
    assert j1["jeonse"]["steps"][0]["state"] == "done" and j1["jeonse"]["steps"][1]["state"] == "active"
    assert j1["jeonse"]["steps"][3]["actor_kind"] == "bank" and j1["jeonse"]["steps"][4]["actor_kind"] == "bank"
    assert j1["jeonse"]["steps"][3]["checks"]  # 상세 팝업용 내부 심사 항목 포함

    # 2) iM꺽정 계약서 점검 → 전세자금 준비 2/5 (현재 3단계: AI 사전입력 초안 단계)
    client.post("/api/chat", json={
        "session_id": sid,
        "target_character": "kkeokjeong",
        "message": "임대차 계약서 체크리스트 확인해줘",
    })
    j2 = {j["id"]: j for j in client.get(f"/api/sessions/{sid}").json()["journeys"]}
    assert j2["jeonse"]["completed"] == 2 and j2["jeonse"]["steps"][2]["actor_kind"] == "ai"
    assert "contract" in j2

    # 3) 전세대출 Pre-fill 확인 → 3/5 단계 (현재 4단계: 은행 신용·서류 내부심사 진입!)
    pf_ok = client.post(f"/api/sessions/{sid}/prefill/confirm", json={"tool": "jeonse_loan_apply"}).json()
    j3 = {j["id"]: j for j in pf_ok["journeys"]}
    assert j3["jeonse"]["completed"] == 3 and j3["jeonse"]["steps"][3]["state"] == "active"
    assert j3["jeonse"]["current_actor_kind"] == "bank"

    # 4) 시연용 은행 내부심사 2단계 통과 → 5/5 완료
    client.post(f"/api/sessions/{sid}/journeys/jeonse/advance")
    adv2 = client.post(f"/api/sessions/{sid}/journeys/jeonse/advance").json()
    j5 = {j["id"]: j for j in adv2["journeys"]}
    assert j5["jeonse"]["completed"] == 5 and j5["jeonse"]["is_done"] is True


def test_prefill_draft_save_restore_and_clear_on_confirm(client):
    sid = client.post("/api/chat", json={"daily_mate": "dandi", "message": "안녕!"}).json()["session_id"]

    # 1) 전세대출 Pre-fill 작성 중 닫기 → 중간 저장(draft) 및 과업 보드 자동 반영
    saved = client.post(f"/api/sessions/{sid}/prefill/draft", json={
        "tool": "jeonse_loan_apply",
        "title": "iM 무방문전세대출 사전 입력 초안",
        "values": {"상품 경로 선택": "청년 버팀목", "임차 보증금": "2억 원"},
        "filled": 2,
        "total": 5,
        "updated_at": "12:35",
    }).json()
    assert saved["saved"] is True and saved["journey_id"] == "jeonse"
    j_map = {j["id"]: j for j in saved["journeys"]}
    assert j_map["jeonse"]["draft"]["filled"] == 2
    assert j_map["jeonse"]["steps"][2]["state"] == "draft"
    assert j_map["jeonse"]["steps"][2]["has_draft"] is True

    # 2) Pre-fill 다시 열기 → 중간 저장했던 값이 '중간 저장 복원'으로 그대로 복원됨
    restored = client.get(f"/api/sessions/{sid}/prefill/jeonse_loan_apply").json()
    fields = {f["label"]: f for f in restored["fields"]}
    assert fields["상품 경로 선택"]["value"] == "청년 버팀목"
    assert fields["상품 경로 선택"]["source_label"] == "중간 저장 복원"
    assert fields["임차 보증금"]["value"] == "2억 원"

    # 3) 최종 확인 제출 → 중간 저장 초안 삭제 & 은행 내부심사(4/5단계)로 자동 진입
    confirmed = client.post(f"/api/sessions/{sid}/prefill/confirm", json={"tool": "jeonse_loan_apply"}).json()
    j_after = {j["id"]: j for j in confirmed["journeys"]}
    assert j_after["jeonse"]["draft"] is None
    assert j_after["jeonse"]["completed"] == 3
    assert j_after["jeonse"]["steps"][3]["actor_kind"] == "bank"
    assert j_after["jeonse"]["steps"][3]["state"] == "active"


def test_quick_transfer_natural_korean_mom_manwon_attaches_tool_and_prefill(client):
    # "나 엄마한테 만원 보내줘" → SMALLTALK로 빠지지 않고 quick_transfer 카드 + Pre-fill(엄마 / 10,000원) 자동 부착
    r = client.post("/api/chat", json={
        "daily_mate": "dandi",
        "message": "나 엄마한테 만원 보내줘",
    }).json()
    assert r["route"]["domain"] == "daily_money"
    tc = r["turn"]["tool_call"]
    assert tc is not None and tc["name"] == "quick_transfer"
    assert tc["requires_confirmation"] is True
    fields = {f["label"]: f["value"] for f in tc["prefill"]["fields"]}
    assert fields["받는 분"] == "엄마"
    assert fields["송금 금액"] == "10,000원"

    # 일반 이름 + 복합 한글 금액("성민이한테 3만 5천원 송금해줘") 및 비상금박스("비상금박스에 오만원 넣어줘")도 정상 추출
    r2 = client.post("/api/chat", json={
        "session_id": r["session_id"],
        "message": "성민이한테 3만 5천원 송금해줘",
    }).json()
    tc2 = r2["turn"]["tool_call"]
    assert tc2 is not None and tc2["name"] == "quick_transfer"
    f2 = {f["label"]: f["value"] for f in tc2["prefill"]["fields"]}
    assert f2["받는 분"] == "성민이"
    assert f2["송금 금액"] == "35,000원"

    r3 = client.post("/api/chat", json={
        "session_id": r["session_id"],
        "message": "비상금박스에 오만원 넣어줘",
    }).json()
    tc3 = r3["turn"]["tool_call"]
    assert tc3 is not None and tc3["name"] == "emergency_box_save"
    f3 = {f["label"]: f["value"] for f in tc3["prefill"]["fields"]}
    assert f3["저축 금액"] == "50,000원"


def test_expanded_daily_banking_patterns_dutch_coffee_split_rent_and_autodebit(client):
    # 1) N빵 자동 분할 계산: 8만원 / 4명 = 20,000원 → 모임통장·퀵이체 대신 '나에게 송금 요청' (나머지 3명에게)
    r_n = client.post("/api/chat", json={"daily_mate": "dandi", "message": "방금 밥값 8만원 4명이서 n빵해줘"}).json()
    sid = r_n["session_id"]
    assert r_n["route"]["domain"] == "daily_money"
    tc_n = r_n["turn"]["tool_call"]
    assert tc_n and tc_n["name"] == "money_request"
    fn = {f["label"]: f["value"] for f in tc_n["prefill"]["fields"]}
    assert fn["1인 요청 금액"] == "20,000원" and fn["받을 총액"] == "60,000원" and "밥값" in fn["요청 메모"]

    # 2) 커피 참았음 짠테크 저축 → 비상금박스 5,000원 + 커피 메모
    r_c = client.post("/api/chat", json={"session_id": sid, "message": "오늘 커피 참았어 5천원 저축해줘"}).json()
    tc_c = r_c["turn"]["tool_call"]
    assert tc_c and tc_c["name"] == "emergency_box_save"
    fc = {f["label"]: f["value"] for f in tc_c["prefill"]["fields"]}
    assert fc["저축 금액"] == "5,000원" and "커피" in fc["저축 메모"]

    # 3) 월급 통장 쪼개기 → 비상금박스 300,000원
    r_s = client.post("/api/chat", json={"session_id": sid, "message": "월급 들어왔는데 30만원 비상금으로 쪼개줘"}).json()
    tc_s = r_s["turn"]["tool_call"]
    assert tc_s and tc_s["name"] == "emergency_box_save"
    fs = {f["label"]: f["value"] for f in tc_s["prefill"]["fields"]}
    assert fs["저축 금액"] == "300,000원" and "쪼개기" in fs["저축 메모"]

    # 4) 월세 보내기 → 집주인 + 월세 입금 메모
    r_r = client.post("/api/chat", json={"session_id": sid, "message": "집주인한테 월세 50만원 보내줘"}).json()
    tc_r = r_r["turn"]["tool_call"]
    assert tc_r and tc_r["name"] == "quick_transfer"
    fr = {f["label"]: f["value"] for f in tc_r["prefill"]["fields"]}
    assert fr["받는 분"] == "집주인" and fr["송금 금액"] == "500,000원" and "월세" in fr["받는 분 통장 표기"]

    # 5) 매달 25일 자동이체 걸어줘 → set_goal(300,000원, 매달 25일)
    r_a = client.post("/api/chat", json={"session_id": sid, "message": "매달 25일에 30만원 자동이체 걸어줘"}).json()
    tc_a = r_a["turn"]["tool_call"]
    assert tc_a and tc_a["name"] == "set_goal"
    fa = {f["label"]: f["value"] for f in tc_a["prefill"]["fields"]}
    assert fa["목표 기간·금액"] == "300,000원" and fa["자동이체 희망일"] == "매달 25일"


def test_dialect_income_4cheon_and_deposit_1eok5cheon_memory_parsing():
    from app.memory.notes import extract_income, extract_memory_drafts
    msg = "내 대구 살고 연봉 4천인데 보증금 1억5천 전세대출 되나"
    drafts = {d.key: d for d in extract_memory_drafts(msg)}
    # 소득은 기억 노트에 저장하지 않고, 그 턴 Pre-fill용 extract_income()으로만 정확히 파싱
    assert "profile.income_band" not in drafts
    assert extract_income(msg) == "4천만 원"
    assert drafts["housing.deposit"].value == "1억 5천만 원"
    assert drafts["profile.region"].value == "대구"

