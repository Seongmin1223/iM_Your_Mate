"""AI 답변 근거 확인(knowledge_sources) 및 지식 카드 메타데이터 테스트."""
from __future__ import annotations

from fastapi.testclient import TestClient

from app.config import Settings
from app.knowledge import retriever
from app.llm.demo import DemoGenerator
from app.main import create_app


def test_smalltalk_has_no_knowledge_sources():
    app = create_app(settings=Settings(llm_provider="demo", session_backend="memory"), generator=DemoGenerator())
    client = TestClient(app)
    res = client.post("/api/chat", json={"daily_mate": "dandi", "message": "오늘 날씨 좋다"}).json()
    assert res["knowledge_refs"] == []
    assert res["knowledge_sources"] == []


def test_credit_turn_exposes_honest_knowledge_sources_and_memory_inputs():
    app = create_app(settings=Settings(llm_provider="demo", session_backend="memory"), generator=DemoGenerator())
    client = TestClient(app)
    r1 = client.post("/api/chat", json={
        "daily_mate": "dandi",
        "message": "대구 살고 연봉 4천인데 보증금 2억 전세대출 알아보고 있어",
    }).json()
    sources = r1["knowledge_sources"]
    assert sources
    s0 = sources[0]
    assert s0["id"] in r1["knowledge_refs"]
    assert s0["title"] and s0["as_of"] and s0["caution"]
    # 확인되지 않은 공식 URL은 임의로 생성하지 않음
    assert s0["source_url"] == ""
    assert s0["review_status"] == "internal_draft"
    # 기억 노트 반영 내역에는 보증금/지역만 포함되고 소득(4천)은 포함되지 않음
    joined_mem = " ".join(s0["memory_inputs"])
    assert "4천" not in joined_mem and "연봉" not in joined_mem


def test_knowledge_card_loads_optional_metadata_fields(tmp_path, monkeypatch):
    yaml_file = tmp_path / "credit.yaml"
    yaml_file.write_text(
        """cards:
  - id: test_meta_card
    domain: credit
    default: true
    title: 테스트 카드
    as_of: "2026.12"
    source_name: 주택도시기금
    source_url: https://nhuf.molit.go.kr
    review_status: checked_2026
    applicable_conditions:
      - 무주택 세대주
    keywords: [테스트]
    memory_keys: []
    related_cards: []
    handoff_note: ""
    facts:
      - 예시 안내
    caution: 최신 공고 확인 필요
""",
        encoding="utf-8",
    )
    monkeypatch.setattr(retriever, "DATA_DIR", tmp_path)
    retriever.load_cards.cache_clear()
    try:
        cards = retriever.load_cards()
        assert len(cards) == 1
        c = cards[0]
        assert c.source_name == "주택도시기금"
        assert c.source_url == "https://nhuf.molit.go.kr"
        assert c.review_status == "checked_2026"
        assert c.applicable_conditions == ("무주택 세대주",)
    finally:
        retriever.load_cards.cache_clear()
