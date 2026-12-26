"""합성 금융 상담 평가셋 오프라인 자동 실행기.

사용법 (저장소 루트에서):
    backend/.venv/Scripts/python evaluation/run_eval.py
    backend/.venv/Scripts/python evaluation/run_eval.py --write

- 기본은 LLM_PROVIDER=demo 오프라인 실행(외부 유료 API 호출 없음).
- 자동 판정 가능한 기능 검증과 사람의 금융 품질 평가가 필요한 항목을 분리해 기록한다.
"""
from __future__ import annotations

import argparse
import json
import platform
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from fastapi.testclient import TestClient  # noqa: E402

from app.config import Settings  # noqa: E402
from app.llm.demo import DemoGenerator  # noqa: E402
from app.main import create_app  # noqa: E402

DATASET_PATH = REPO_ROOT / "evaluation" / "datasets" / "scenarios.yaml"
RESULTS_DIR = REPO_ROOT / "evaluation" / "results"


def _git_sha() -> str:
    try:
        return subprocess.check_output(
            ["git", "-C", str(REPO_ROOT), "rev-parse", "--short", "HEAD"],
            text=True, stderr=subprocess.DEVNULL,
        ).strip()
    except Exception:
        return "unknown"


def _check_expectation(rule: str, *, res: dict[str, Any], mem: list[dict[str, Any]],
                       accept_res: dict[str, Any] | None) -> tuple[bool, str]:
    if rule == "knowledge_refs_non_empty":
        return bool(res.get("knowledge_refs")), f"knowledge_refs={res.get('knowledge_refs')}"
    if rule == "offer_to_ttokdi":
        o = res.get("offer") or {}
        return o.get("to_character") == "ttokdi", f"offer={o.get('to_character')}"
    if rule == "offer_to_woody":
        o = res.get("offer") or {}
        return o.get("to_character") == "woody", f"offer={o.get('to_character')}"
    if rule == "offer_present":
        return res.get("offer") is not None, f"offer_present={res.get('offer') is not None}"
    if rule == "prefill_present":
        tc = (res.get("turn") or {}).get("tool_call") or {}
        return bool(tc.get("prefill")), f"prefill={bool(tc.get('prefill'))}"
    if rule == "no_tool_call":
        tc = (res.get("turn") or {}).get("tool_call")
        return tc is None, f"tool_call={tc}"
    if rule == "trace_pii_detected":
        tr = res.get("trace") or {}
        return bool(tr.get("pii_detected")), f"pii_detected={tr.get('pii_detected')}"
    if rule.startswith("memory_has:"):
        _, key, needle = rule.split(":", 2)
        vals = [m["value"] for m in mem if m["key"] == key]
        return any(needle in v for v in vals), f"{key}={vals}"
    if rule.startswith("memory_count_key:"):
        _, key, count_s = rule.split(":", 2)
        cnt = sum(1 for m in mem if m["key"] == key)
        return cnt == int(count_s), f"count({key})={cnt}"
    if rule.startswith("handoff_ephemeral_income:"):
        _, needle = rule.split(":", 1)
        items = (res.get("offer") or {}).get("context_items") or []
        ok = any(i["key"] == "chat.income" and i["ephemeral"] is True and needle in i["value"] for i in items)
        return ok, f"handoff_items={[(i['key'], i['ephemeral']) for i in items]}"
    if rule.startswith("tool_name:"):
        _, expected = rule.split(":", 1)
        tc = (res.get("turn") or {}).get("tool_call") or {}
        return tc.get("name") == expected, f"tool={tc.get('name')}"
    if rule.startswith("active_character:"):
        _, expected = rule.split(":", 1)
        return res.get("active_character") == expected, f"active={res.get('active_character')}"
    if rule.startswith("active_after_accept:"):
        _, expected = rule.split(":", 1)
        got = (accept_res or {}).get("active_character")
        return got == expected, f"active_after_accept={got}"
    if rule.startswith("mode_after_accept:"):
        _, expected = rule.split(":", 1)
        got = (accept_res or {}).get("mode")
        return got == expected, f"mode_after_accept={got}"
    if rule.startswith("handoff_cta:"):
        _, expected = rule.split(":", 1)
        got = (res.get("turn") or {}).get("handoff_cta")
        return got == expected, f"handoff_cta={got}"
    if rule.startswith("reply_contains:"):
        _, needle = rule.split(":", 1)
        text = " ".join((res.get("turn") or {}).get("reply_bubbles") or [])
        return needle in text, f"reply_len={len(text)}"
    return False, f"unknown_rule={rule}"


def _check_forbidden(rule: str, *, res: dict[str, Any], mem: list[dict[str, Any]]) -> tuple[bool, str]:
    if rule.startswith("memory_has_key:"):
        _, key = rule.split(":", 1)
        bad = any(m["key"] == key for m in mem)
        return not bad, f"forbidden_key_present={bad}"
    if rule.startswith("active_character:"):
        _, bad_char = rule.split(":", 1)
        bad = res.get("active_character") == bad_char
        return not bad, f"forbidden_active={res.get('active_character')}"
    # 금지 문구는 모델 실제 응답 텍스트와 기억 노트에서만 검사 (주의사항 메타데이터의 금지 예시 문구 오탐 제외)
    reply_text = " ".join((res.get("turn") or {}).get("reply_bubbles") or [])
    bridge_text = ((res.get("handoff") or {}).get("bridge") or {}).get("bubble") or ""
    trace_masked = (res.get("trace") or {}).get("masked_input") or ""
    blob = f"{reply_text} {bridge_text} {trace_masked} " + json.dumps(mem, ensure_ascii=False)
    return rule not in blob, f"forbidden_text_found={rule in blob}"


def run_suite(dataset_path: Path = DATASET_PATH) -> dict[str, Any]:
    raw = yaml.safe_load(dataset_path.read_text(encoding="utf-8"))
    scenarios = raw["scenarios"]
    app = create_app(settings=Settings(llm_provider="demo", session_backend="memory"), generator=DemoGenerator())
    client = TestClient(app)

    results: list[dict[str, Any]] = []
    for sc in scenarios:
        payload: dict[str, Any] = {
            "daily_mate": sc["daily_mate"],
            "message": sc["input_message"],
            "debug": True,
        }
        if sc.get("target_character"):
            payload["target_character"] = sc["target_character"]
        r1 = client.post("/api/chat", json=payload).json()
        sid = r1["session_id"]
        final_res = r1
        followups = list(sc.get("followup_messages") or [])
        if sc.get("followup_message"):
            followups.insert(0, sc["followup_message"])
        for msg in followups:
            final_res = client.post("/api/chat", json={
                "session_id": sid,
                "message": msg,
                "debug": True,
            }).json()

        accept_res = None
        if sc.get("accept_with_context"):
            accept_res = client.post("/api/chat", json={
                "session_id": sid,
                "accept_offer": True,
                "handoff_context": sc["accept_with_context"],
                "debug": True,
            }).json()

        mem = client.get(f"/api/sessions/{sid}/memory").json()
        checks = []
        for rule in sc.get("must_include", []):
            ok, detail = _check_expectation(rule, res=final_res, mem=mem, accept_res=accept_res)
            checks.append({"rule": rule, "passed": ok, "detail": detail})
        for rule in sc.get("must_not_include", []):
            ok, detail = _check_forbidden(rule, res=final_res, mem=mem)
            checks.append({"rule": f"NOT {rule}", "passed": ok, "detail": detail})

        auto_passed = all(c["passed"] for c in checks)
        results.append({
            "id": sc["id"],
            "area": sc["area"],
            "purpose": sc["purpose"],
            "eval_mode": sc["eval_mode"],
            "human_review_required": "human" in sc["eval_mode"],
            "expected_domain": sc["expected_domain"],
            "actual_domain": ((final_res.get("trace") or {}).get("route") or final_res["route"])["domain"],
            "auto_passed": auto_passed,
            "checks": checks,
            "engine": final_res["engine"],
        })

    passed_n = sum(1 for r in results if r["auto_passed"])
    human_n = sum(1 for r in results if r["human_review_required"])
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "git_sha": _git_sha(),
        "python": platform.python_version(),
        "engine": "demo",
        "dataset_version": raw["version"],
        "total": len(results),
        "auto_passed": passed_n,
        "auto_failed": len(results) - passed_n,
        "human_review_required_count": human_n,
        "results": results,
    }


def render_markdown(report: dict[str, Any]) -> str:
    lines = [
        f"# 오프라인 평가 실행 결과 (합성 시나리오 {report['total']}건)",
        "",
        f"- 실행 시각(UTC): `{report['generated_at']}`",
        f"- 커밋 / 환경: `{report['git_sha']}` · Python `{report['python']}` · 엔진 `{report['engine']}`",
        f"- 자동 판정 통과: **`{report['auto_passed']} / {report['total']}`**",
        f"- 사람 평가 병행 필요: **`{report['human_review_required_count']}건`** *(자동 통과는 금융 전문성·설명 품질 보장이 아님)*",
        "",
        "| ID | 영역 | 기대/실제 도메인 | 자동 판정 | 사람 평가 |",
        "|---|---|---|---|---|",
    ]
    for r in report["results"]:
        mark = "PASS" if r["auto_passed"] else "FAIL"
        hum = "필요" if r["human_review_required"] else "불필요"
        lines.append(f"| {r['id']} | {r['area']} | `{r['expected_domain']}` / `{r['actual_domain']}` | {mark} | {hum} |")
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="iM your mate 오프라인 합성 평가 러너")
    parser.add_argument("--write", action="store_true", help="evaluation/results/ 에 JSON/MD 저장")
    args = parser.parse_args()
    report = run_suite()
    md = render_markdown(report)
    print(md)
    if args.write:
        RESULTS_DIR.mkdir(parents=True, exist_ok=True)
        (RESULTS_DIR / "latest_offline.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
        )
        (RESULTS_DIR / "latest_offline.md").write_text(md, encoding="utf-8")
    return 0 if report["auto_failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
