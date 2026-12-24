"""통합형 AI(Mode A: unified) vs 전문 메이트형 AI(Mode B: specialist) 비교 실험 하니스.

공정 비교 원칙:
- 동일 기반 모델, 동일 금융 지식팩(retrieve_knowledge), 동일 도구(Pre-fill 10종), 동일 의도 분류를 유지한다.
- 차이점은 오직 역할 전환/인수인계 제안 유무(unified vs specialist)다.
- 실제 사용자 실험 전까지는 '실험 환경 구현 및 오프라인 기술 지표 계측'으로만 기록한다.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from fastapi.testclient import TestClient  # noqa: E402

from app.config import Settings  # noqa: E402
from app.llm.demo import DemoGenerator  # noqa: E402
from app.main import create_app  # noqa: E402

RESULTS_DIR = REPO_ROOT / "evaluation" / "results"

BENCHMARK_FLOWS: list[dict[str, Any]] = [
    {
        "id": "FLOW-JEONSE",
        "title": "청년 전세 이사 준비",
        "turns": [
            "대구 살고 보증금 2억 전세대출 알아보고 있어",
            "임대차계약서 특약이랑 등기부 위험도 체크해줘",
            "무방문전세대출 사전 입력 초안 열어줘",
        ],
    },
    {
        "id": "FLOW-SAVINGS",
        "title": "청년 적금 중도해지 방어",
        "turns": [
            "세븐적금 180만 원 모았는데 100만 원 2주 급해, 깰까?",
            "예담대 사전 입력 초안으로 보여줘",
        ],
    },
]

UX_SURVEY_ITEMS = [
    "상담 단계 이해도 (1~5)",
    "전문성 인식 (1~5)",
    "신뢰도 (1~5)",
    "업무 전환 피로도 (1~5)",
    "정보 재입력 횟수 (실측)",
    "상담 완료 여부 (Y/N)",
    "재사용 의향 (1~5)",
]


def _run_flow(mode: str, flow: dict[str, Any]) -> dict[str, Any]:
    app = create_app(settings=Settings(llm_provider="demo", session_backend="memory"), generator=DemoGenerator())
    client = TestClient(app)
    sid: str | None = None
    total_latency_ms = 0
    total_llm_calls = 0
    switches = 0
    offers = 0
    knowledge_hits = 0
    prefill_hits = 0
    turns_run = 0
    seen_tokens = False
    in_tok = 0
    out_tok = 0

    for msg in flow["turns"]:
        payload: dict[str, Any] = {
            "daily_mate": "dandi",
            "message": msg,
            "debug": True,
            "experiment_mode": mode,
        }
        if sid:
            payload["session_id"] = sid
        res = client.post("/api/chat", json=payload).json()
        sid = res["session_id"]
        turns_run += 1
        tr = res["trace"]
        total_latency_ms += tr["latency_ms"]
        total_llm_calls += tr["llm_calls"]
        if tr["input_tokens"] is not None:
            seen_tokens = True
            in_tok += tr["input_tokens"]
            out_tok += tr["output_tokens"] or 0
        if res.get("knowledge_refs"):
            knowledge_hits += 1
        if ((res.get("turn") or {}).get("tool_call") or {}).get("prefill"):
            prefill_hits += 1
        if res.get("offer") and mode == "specialist":
            offers += 1
            acc = client.post("/api/chat", json={
                "session_id": sid,
                "accept_offer": True,
                "debug": True,
                "experiment_mode": mode,
            }).json()
            switches += 1
            if ((acc.get("turn") or {}).get("tool_call") or {}).get("prefill"):
                prefill_hits += 1
            tr2 = acc["trace"]
            total_latency_ms += tr2["latency_ms"]
            total_llm_calls += tr2["llm_calls"]

    return {
        "flow_id": flow["id"],
        "mode": mode,
        "user_turns": turns_run,
        "offers": offers,
        "switches": switches,
        "total_latency_ms": total_latency_ms,
        "total_llm_calls": total_llm_calls,
        "input_tokens": in_tok if seen_tokens else None,
        "output_tokens": out_tok if seen_tokens else None,
        "knowledge_turns": knowledge_hits,
        "prefill_turns": prefill_hits,
    }


def run_comparison() -> dict[str, Any]:
    rows = []
    for flow in BENCHMARK_FLOWS:
        rows.append(_run_flow("unified", flow))
        rows.append(_run_flow("specialist", flow))
    return {
        "status": "harness_ready_user_study_pending",
        "engine": "demo",
        "fairness_note": "Mode A(unified)와 Mode B(specialist)는 동일 LLM·지식팩·Pre-fill·분류 조건을 공유합니다.",
        "ux_survey_items": UX_SURVEY_ITEMS,
        "rows": rows,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Mode A(unified) vs Mode B(specialist) 비교 실험 러너")
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    data = run_comparison()
    print(json.dumps(data, ensure_ascii=False, indent=2))
    if args.write:
        RESULTS_DIR.mkdir(parents=True, exist_ok=True)
        (RESULTS_DIR / "mode_comparison_offline.json").write_text(
            json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
