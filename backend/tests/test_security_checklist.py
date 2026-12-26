"""iM꺽정 1단계 임대차 공적 체크리스트 3문항 흐름 및 법적 책임 차단 회귀 테스트."""
from __future__ import annotations

from fastapi.testclient import TestClient

from app.characters.registry import load_registry
from app.config import Settings
from app.guardrail.filters import MAX_BUBBLE_CHARS
from app.llm.base import TurnContext
from app.llm.demo import DemoGenerator
from app.main import create_app
from app.orchestration.prompts import build_system_prompt
from app.schemas import Domain, RouteDecision
from app.session import SessionState

FAST = dict(llm_provider="demo", typing_min_ms=0, typing_ms_per_char=0, typing_max_ms=0,
            session_backend="memory")


def _client() -> TestClient:
    return TestClient(create_app(Settings(**FAST), generator=DemoGenerator(), serve_frontend=False))


def _chat(client: TestClient, sid: str | None, message: str = "", **kw) -> dict:
    r = client.post("/api/chat", json={"session_id": sid, "daily_mate": "dandi", "message": message, **kw})
    assert r.status_code == 200, r.text
    return r.json()


def test_lease_checklist_three_steps_all_unchecked_summary_within_bubble_limit():
    client = _client()
    r1 = _chat(client, None, "자취방 임대차 계약서 체크리스트 확인해줘", target_character="kkeokjeong")
    sid = r1["session_id"]
    assert r1["active_character"] == "kkeokjeong"
    assert "1/3" in " ".join(r1["turn"]["reply_bubbles"])
    assert r1["turn"]["handoff_cta"] == "legal_aid"
    assert r1["turn"]["suggested_replies"] == ["확인했어", "아직 안 봤어", "잘 몰라"]

    # 짧은 답변('아직 안 봤어', '잘 몰라', '안 봤어')이 일상 메이트로 튕기지 않고 Q2 -> Q3 -> 요약으로 완주
    r2 = _chat(client, sid, "아직 안 봤어")
    assert r2["active_character"] == "kkeokjeong" and r2["handoff"] is None
    assert "2/3" in r2["turn"]["reply_bubbles"][0]

    r3 = _chat(client, sid, "잘 몰라")
    assert r3["active_character"] == "kkeokjeong" and r3["handoff"] is None
    assert "3/3" in r3["turn"]["reply_bubbles"][0]

    r4 = _chat(client, sid, "안 봤어")
    assert r4["active_character"] == "kkeokjeong"
    bubbles = r4["turn"]["reply_bubbles"]
    assert len(bubbles) == 2
    assert all(len(b) <= MAX_BUBBLE_CHARS for b in bubbles)
    assert "소유자" in bubbles[0] and "근저당" in bubbles[0] and "전입" in bubbles[0]
    assert "판정이 아니니" in bubbles[0]
    assert "물어볼 질문" in bubbles[1] and "인터넷등기소" in bubbles[1] and "iM뱅크 공식 심사" in bubbles[1]
    assert r4["turn"]["handoff_cta"] == "legal_aid"
    sess = client.get(f"/api/sessions/{sid}").json()
    assert any("임대차 미확인 항목" in item for item in sess["checklist"])


def test_lease_checklist_partial_and_all_checked_modes():
    client = _client()
    # 일부 미확인: 확인한 항목(1번 소유자)은 미확인 목록에서 제외됨
    r1 = _chat(client, None, "임대차 계약서 체크리스트 확인해줘", target_character="kkeokjeong")
    sid = r1["session_id"]
    _chat(client, sid, "확인했어")
    _chat(client, sid, "아직 안 봤어")
    r_part = _chat(client, sid, "응")
    text = " ".join(r_part["turn"]["reply_bubbles"])
    assert "소유자=임대인" not in text
    assert "근저당·신탁" in text
    assert "전입·확정일자" not in text

    # 전부 확인: 빈 미확인 목록 대신 자가점검 ≠ 보장 안내 + 공식 경로 재확인
    r_new = _chat(client, sid, "처음부터 다시 점검")
    assert "1/3" in r_new["turn"]["reply_bubbles"][0]
    _chat(client, sid, "네")
    _chat(client, sid, "확인했어")
    r_all = _chat(client, sid, "봤어")
    all_text = " ".join(r_all["turn"]["reply_bubbles"])
    assert "모두 확인했구먼" in all_text and "보장되진 않네" in all_text
    assert "인터넷등기소" in all_text and "iM뱅크 공식 심사" in all_text


def test_direct_verdict_question_blocks_verdict_and_preserves_mid_checklist_step():
    client = _client()
    # 1) 일상 메이트에서 '이 특약 계약해도 돼?' → 긴급 제안 → 수락 시 단정 거부 보존
    r_offer = _chat(client, None, "이 특약 계약해도 돼?")
    sid = r_offer["session_id"]
    assert r_offer["offer"]["to_character"] == "kkeokjeong" and r_offer["offer"]["urgent"] is True
    r_acc = _chat(client, sid, accept_offer=True)
    acc_text = " ".join(r_acc["turn"]["reply_bubbles"])
    assert "단정할 수 없네" in acc_text
    assert r_acc["turn"]["handoff_cta"] == "legal_aid"

    # 2) 체크리스트 진행 중(2/3)에 직접 판정 질문 → 안내 후 재개 가능
    _chat(client, sid, "자취방 임대차 체크리스트 확인")
    _chat(client, sid, "확인했어")
    r_mid = _chat(client, sid, "이 특약 법적으로 유효해?")
    assert r_mid["active_character"] == "kkeokjeong"
    assert "단정할 수 없네" in r_mid["turn"]["reply_bubbles"][0]
    assert "2/3 점검" in r_mid["turn"]["reply_bubbles"][1]
    assert "체크리스트 이어서 하기" in r_mid["turn"]["suggested_replies"]
    r_resume = _chat(client, sid, "체크리스트 이어서 하기")
    assert "2/3" in r_resume["turn"]["reply_bubbles"][0]


def test_fraud_damage_offtopic_exit_and_reset_preempt_checklist():
    client = _client()
    r1 = _chat(client, None, "임대차 계약서 체크리스트 확인해줘", target_character="kkeokjeong")
    sid = r1["session_id"]
    # 피해 정황 발생 시 체크리스트보다 112·1332 최우선
    r_fraud = _chat(client, sid, "어떡해 방금 가계약금 보냈는데 사기당했어")
    assert r_fraud["turn"]["handoff_cta"] == "report_112"
    assert any("112" in b for b in r_fraud["turn"]["reply_bubbles"])

    # 무관한 일상 발화('배고파') 시 체크리스트를 오인 소비하지 않고 일상 메이트로 복귀
    _chat(client, sid, "임대차 계약서 체크리스트 확인해줘", target_character="kkeokjeong")
    r_off = _chat(client, sid, "배고파 점메추")
    assert r_off["active_character"] == "dandi" and r_off["mode"] == "daily"

    # reset_context 호출 시 진행 상태 초기화
    _chat(client, sid, "임대차 계약서 체크리스트 확인해줘", target_character="kkeokjeong")
    rst = client.post(f"/api/sessions/{sid}/reset-context?clear=false")
    assert rst.status_code == 200
    r_after = _chat(client, sid, "아직 안 봤어")
    assert r_after["active_character"] == "dandi" and r_after["mode"] == "daily"


def test_non_lease_flows_and_unified_mode_and_legacy_session_compat():
    client = _client()
    # 근로계약·피싱·보안 프리셋은 임대차 체크리스트로 들어가지 않음 (단, 직접 판정 질문은 여전히 차단)
    r_labor = _chat(client, None, "첫 출근 근로계약서 확인해줘", target_character="kkeokjeong")
    assert "1/3" not in " ".join(r_labor["turn"]["reply_bubbles"])
    r_labor_v = _chat(client, None, "근로계약서인데 이 특약 계약해도 돼?", target_character="kkeokjeong")
    assert "단정할 수 없네" in " ".join(r_labor_v["turn"]["reply_bubbles"])
    r_sec = _chat(client, None, "안심 보안 프리셋 설정해줘", target_character="kkeokjeong")
    assert "1/3" not in " ".join(r_sec["turn"]["reply_bubbles"])

    # unified 비교 모드는 kkeokjeong 체크리스트가 개입하지 않음
    r_uni = _chat(client, None, "임대차 계약서 체크리스트 확인해줘", experiment_mode="unified")
    assert r_uni["active_character"] == "dandi" and "1/3" not in " ".join(r_uni["turn"]["reply_bubbles"])

    # 구 세션 JSON(security_checklist 키 없음) 하위 호환 + Live 프롬프트 지시문 주입 확인
    st = SessionState.from_dict({"id": "legacy", "daily_mate": "dandi", "active_character": "kkeokjeong"})
    assert st.security_checklist is None

    reg = load_registry()
    ctx = TurnContext(
        character=reg["kkeokjeong"],
        user_text="아직 안 봤어",
        history=[],
        route=RouteDecision(domain=Domain.SECURITY, confidence=1.0, source="forced"),
        names={c.id: c.name for c in reg.all()},
        mode="specialist",
        security_directive="[iM꺽정 1단계 공적 체크리스트 지시 — 반드시 준수]",
    )
    prompt = build_system_prompt(ctx)
    assert "iM꺽정 1단계 공적 체크리스트 지시" in prompt
