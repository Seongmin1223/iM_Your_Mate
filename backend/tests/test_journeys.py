"""금융 과업 여정 추적 보드(journeys.py) 시연 상태 구분 및 진행 메타데이터 테스트."""
from __future__ import annotations

from app.journeys import serialize_journeys


def test_serialize_journeys_exposes_confirmed_missing_next_and_simulation_badge():
    out = serialize_journeys(
        {"jeonse": 2},
        {"jeonse_loan_apply": {"filled": 2, "total": 5}},
    )
    assert len(out) == 1
    j = out[0]
    assert j["id"] == "jeonse"
    assert j["status_scope"] == "prototype_simulation"
    assert "미연동" in j["status_badge"]
    assert len(j["confirmed_steps"]) == 2
    assert j["next_step"]
    assert any("미입력 3칸" in x for x in j["missing_inputs"])


def test_jeonse_step_one_reflects_income_non_storage_policy():
    out = serialize_journeys({"jeonse": 0})
    step1_checks = " ".join(out[0]["steps"][0]["checks"])
    assert "소득 비저장" in step1_checks
