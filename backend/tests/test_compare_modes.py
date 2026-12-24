"""Mode A(unified) vs Mode B(specialist) 공정 비교 실험 플래그 검증."""
from __future__ import annotations

import importlib.util
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.llm.demo import DemoGenerator
from app.main import create_app


def test_unified_mode_keeps_knowledge_without_role_switch():
    app = create_app(settings=Settings(llm_provider="demo", session_backend="memory"), generator=DemoGenerator())
    client = TestClient(app)
    r_uni = client.post("/api/chat", json={
        "daily_mate": "dandi",
        "message": "보증금 2억 전세대출 알아보고 있어",
        "experiment_mode": "unified",
    }).json()
    assert r_uni["offer"] is None
    assert r_uni["active_character"] == "dandi"
    assert r_uni["knowledge_refs"]

    r_spec = client.post("/api/chat", json={
        "daily_mate": "dandi",
        "message": "보증금 2억 전세대출 알아보고 있어",
        "experiment_mode": "specialist",
    }).json()
    assert r_spec["offer"] is not None
    assert r_spec["offer"]["to_character"] == "ttokdi"
    assert r_spec["knowledge_refs"] == r_uni["knowledge_refs"]


def test_compare_modes_harness_outputs_both_modes():
    script = Path(__file__).resolve().parents[2] / "evaluation" / "compare_modes.py"
    spec = importlib.util.spec_from_file_location("compare_modes", script)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    out = mod.run_comparison()
    assert out["status"] == "harness_ready_user_study_pending"
    modes = {r["mode"] for r in out["rows"]}
    assert modes == {"unified", "specialist"}
