"""한 번 낸 돈 N빵은 모임통장보다 가벼운 '나에게 송금 요청'으로."""
from fastapi.testclient import TestClient

from app.config import Settings
from app.llm.demo import DemoGenerator
from app.main import create_app
from app.prefill.engine import build_prefill, infer_action_tool, refine_tool
from app.schemas import ToolCall

FAST = dict(llm_provider="demo", typing_min_ms=0, typing_ms_per_char=0, typing_max_ms=0, session_backend="memory")


def test_split_bill_becomes_money_request():
    for text in ("밥값 8만원 4명 N빵해줘", "내가 밥값 8만원 냈어 4명이서 나눠", "친구들한테 송금 요청 보내줘"):
        assert infer_action_tool(text).name == "money_request"
        assert refine_tool(ToolCall(name="moim_account"), text).name == "money_request"


def test_moim_and_owing_and_unrelated_stay_as_is():
    assert infer_action_tool("택시비 3만원 3명 더치페이 내가 보내야 해").name == "quick_transfer"
    assert infer_action_tool("동호회 회비 3만원씩 15명 걷어야 해").name == "moim_account"
    assert infer_action_tool("모임통장 만들어서 회비 정산하고 싶어").name == "moim_account"
    assert infer_action_tool("대출 상담 받아야 해") is None
    assert refine_tool(ToolCall(name="moim_account"), "모임통장 만들어서 회비 정산").name == "moim_account"


def test_money_request_prefill_numbers():
    pf = build_prefill("money_request", user_text="밥값 8만원 4명 N빵해줘")
    f = {x.key: x.value for x in pf.fields}
    assert f["targets"] == "함께한 3명" and f["each"] == "20,000원" and f["total"] == "60,000원"
    assert "송금 요청" in f["channel"]


def test_chat_api_attaches_money_request():
    c = TestClient(create_app(Settings(**FAST), generator=DemoGenerator(), serve_frontend=False))
    r = c.post("/api/chat", json={"daily_mate": "kkeokjeong", "message": "밥값 8만원 4명 N빵해줘"}).json()
    tc = r["turn"]["tool_call"]
    assert tc["name"] == "money_request" and tc["prefill"]["title"] == "나에게 송금 요청 사전 입력"
