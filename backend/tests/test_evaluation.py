"""합성 평가 데이터셋(evaluation/datasets/scenarios.yaml) 및 오프라인 러너 검증."""
from __future__ import annotations

import importlib.util
from pathlib import Path

EVAL_SCRIPT = Path(__file__).resolve().parents[2] / "evaluation" / "run_eval.py"


def _load_runner():
    spec = importlib.util.spec_from_file_location("run_eval", EVAL_SCRIPT)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_offline_evaluation_suite_passes():
    mod = _load_runner()
    report = mod.run_suite()
    assert report["total"] == 12
    assert report["auto_failed"] == 0, [r for r in report["results"] if not r["auto_passed"]]
    assert report["human_review_required_count"] >= 1
    assert report["engine"] == "demo"
