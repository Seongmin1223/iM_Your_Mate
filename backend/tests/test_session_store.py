"""세션 유지: 서버를 재시작해도 대화·제안·복귀 상태가 이어지는지."""
from fastapi.testclient import TestClient

from tests.helpers import card, kinds, link
from app.config import Settings
from app.llm.demo import DemoGenerator
from app.main import create_app
from app.schemas import Domain, HandoffOffer
from app.session import Message, PendingOffer, SessionState, SqliteSessionStore

FAST = dict(llm_provider="demo", typing_min_ms=0, typing_ms_per_char=0, typing_max_ms=0)


def boot(db_path):
    """같은 DB 파일로 서버를 새로 띄운 것과 같은 상태."""
    settings = Settings(**FAST, session_backend="sqlite", session_db_path=str(db_path))
    return TestClient(create_app(settings, generator=DemoGenerator(), serve_frontend=False))


def post(client, **body):
    r = client.post("/api/chat", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def test_roundtrip_keeps_every_field(tmp_path):
    store = SqliteSessionStore(tmp_path / "s.db")
    state = store.create("dandi")
    state.history.append(Message(role="user", text="안녕"))
    state.history.append(Message(role="mate", text="반가워!", character="dandi"))
    state.checklist.append("등기부 확인")
    state.add_chemi("dandi", 3)
    state.pending_offer = PendingOffer(
        offer=HandoffOffer(to_character="ttokdi", area="A", area_name="대출", label="똑디 선배랑 같이 보기"),
        domain=Domain.CREDIT, user_text="이사 갈까", turn_index=1)
    state.suppress(Domain.SPENDING, 10)
    state.return_stack.append("ttokdi")
    state.mode, state.active_character = "specialist", "kkeokjeong"
    store.save(state)

    loaded = SqliteSessionStore(tmp_path / "s.db").get(state.id)
    assert loaded.to_dict() == state.to_dict()


def test_unknown_or_broken_session_starts_fresh(tmp_path):
    store = SqliteSessionStore(tmp_path / "s.db")
    assert store.get("nope") is None
    store._conn.execute("INSERT INTO sessions VALUES ('bad', '{\"id\": \"bad\"}', 0)")
    assert store.get("bad") is None


def test_conversation_survives_server_restart(tmp_path):
    db = tmp_path / "sessions.db"
    first = boot(db)
    body = post(first, message="다음 달 오사카 3박 4일 얼마 들까?", daily_mate="kkeokjeong")
    sid = body["session_id"]
    assert card(body, "offer")["to_character"] == "dandi"

    second = boot(db)                                   # 서버 재시작
    accepted = post(second, session_id=sid, accept_offer=True)
    assert accepted["session_id"] == sid                # 새 세션이 아니라 이어짐
    assert accepted["handoff"]["reason"] == "accepted"
    assert "DCC" in accepted["turn"]["reply_bubbles"][1]  # 재시작 전 질문을 기억하고 답함


def test_messages_endpoint_restores_transcript_without_pii(tmp_path):
    client = boot(tmp_path / "s.db")
    sid = post(client, message="내 계좌 110-123-456789 잔액 괜찮아?", daily_mate="woody")["session_id"]
    msgs = client.get(f"/api/sessions/{sid}/messages").json()
    assert msgs[0] == {"role": "user", "text": "내 계좌 [계좌번호] 잔액 괜찮아?", "character": None}
    assert msgs[1]["role"] == "mate" and msgs[1]["character"] == "woody"
    assert client.get("/api/sessions/nope/messages").status_code == 404


def test_stream_also_persists(tmp_path):
    db = tmp_path / "s.db"
    client = boot(db)
    with client.stream("POST", "/api/chat/stream", json={"message": "택배 문자 링크 눌렀어", "daily_mate": "woody"}) as r:
        raw = r.read().decode()
    sid = raw.split('"session_id": "')[1].split('"')[0]
    view = boot(db).get(f"/api/sessions/{sid}").json()
    assert view["active_character"] == "kkeokjeong" and view["mode"] == "specialist"


def test_reset_context_keeps_screen_history_but_cuts_llm_context(tmp_path):
    client = boot(tmp_path / "s.db")
    sid = post(client, target_character="kkeokjeong", daily_mate="woody")["session_id"]
    post(client, session_id=sid, message="자취방 계약서 괜찮나?")             # 과업 보드에 항목 추가
    offered = post(client, session_id=sid, message="다음 달 오사카 3박 4일 얼마 들까?")
    assert card(offered, "offer")                                                    # 제안 대기 중

    view = client.post(f"/api/sessions/{sid}/reset-context").json()
    assert view["mode"] == "daily" and view["active_character"] == "woody"
    assert view["return_stack"] == [] and view["checklist"]                     # 과업 보드는 유지

    msgs = client.get(f"/api/sessions/{sid}/messages").json()
    assert msgs[-1]["role"] == "divider" and len(msgs) > 3                      # 화면 기록은 남음

    after = post(client, session_id=sid, accept_offer=True)                     # 끊긴 제안은 수락 안 됨
    assert after["handoff"] is None and after["active_character"] == "woody"


def test_context_only_after_divider():
    s = SessionState(id="x", daily_mate="woody", active_character="woody")
    s.history.append(Message(role="user", text="옛날 얘기"))
    s.reset_context()
    s.history.append(Message(role="user", text="새 얘기"))
    assert [m.text for m in s.recent(10)] == ["새 얘기"]


def test_reset_context_clear_wipes_transcript(tmp_path):
    client = boot(tmp_path / "s.db")
    sid = post(client, message="자취방 계약서 괜찮나?", daily_mate="dandi")["session_id"]
    view = client.post(f"/api/sessions/{sid}/reset-context?clear=true").json()
    assert view["daily_mate"] == "dandi"
    assert client.get(f"/api/sessions/{sid}/messages").json() == []
