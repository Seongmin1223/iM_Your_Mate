"""실행 카드·이관 버튼 레지스트리: 정의는 tools/registry.yaml 하나뿐이다."""
import pytest
from pydantic import ValidationError

from app.llm.gemini import turn_schema
from app.orchestration.prompts import COMMON_RULES
from app.schemas import MateTurn, ToolCall
from app.tools import load_tools
from app.triggers.engine import load_catalog


def test_unknown_tool_or_link_is_rejected():
    with pytest.raises(ValidationError):
        ToolCall(name="send_all_money")
    with pytest.raises(ValidationError):
        MateTurn(sticker_id="x", reply_bubbles=["hi"], handoff_cta="call_lawyer")


def test_prompt_and_llm_schema_follow_registry():
    reg = load_tools()
    enum = turn_schema(["s"])["properties"]["tool_call"]["properties"]["name"]["enum"]
    assert set(enum) == {"none", *reg.llm_tool_ids()}
    assert "fx_exchange" not in enum                      # llm: false → 엔진(알림)만 붙인다
    assert all(t in COMMON_RULES for t in reg.llm_tool_ids())
    assert all(l in COMMON_RULES for l in reg.links)


def test_trigger_actions_use_registered_tools():
    kinds, _ = load_catalog()
    assert {k.action_tool for k in kinds.values()} <= set(load_tools().tools)
