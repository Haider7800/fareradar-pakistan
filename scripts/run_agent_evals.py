#!/usr/bin/env python3
"""Run the FareRadar agent eval set and report pass rate plus p50/p95 latency.

Usage:
    python scripts/run_agent_evals.py [--json docs/agent-eval-results.json]

Checks per case:
- tool-call accuracy: the expected tool appears in the trace
- groundedness: every number in the answer text appears in the tool outputs (or the user's query)
- no-data refusal: cases marked expect_no_data must be flagged no_data and say so
- Roman Urdu: cases marked roman_urdu must be detected as Roman Urdu
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))

from fastapi.testclient import TestClient  # noqa: E402

from app.agent.grounding import check_grounded  # noqa: E402
from app.main import app  # noqa: E402

EVAL_SET = BACKEND / "tests" / "evals" / "agent_eval_set.json"


def percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    k = (len(ordered) - 1) * p
    lo, hi = int(k), min(int(k) + 1, len(ordered) - 1)
    return round(ordered[lo] + (ordered[hi] - ordered[lo]) * (k - lo), 2)


def run() -> dict:
    cases = json.loads(EVAL_SET.read_text(encoding="utf-8"))["cases"]
    client = TestClient(app)
    client.post("/api/agent/query", json={"query": "flights from Karachi to Lahore"})  # warm caches
    results = []
    for case in cases:
        t0 = time.perf_counter()
        response = client.post("/api/agent/query", json={"query": case["query"]})
        wall_ms = (time.perf_counter() - t0) * 1000
        body = response.json()
        tools = [step["tool"] for step in body.get("trace") or []]
        grounding = check_grounded(body)
        answer = body.get("answer") or {}
        text = " ".join([str(answer.get("title") or ""), *[str(b) for b in answer.get("bullets") or []]]).lower()
        checks = {
            "tool_call": case["expected_tool"] in tools,
            "grounded": grounding["grounded"],
        }
        if case.get("expect_no_data"):
            checks["no_data_refusal"] = bool(body.get("no_data")) and (
                "don't have saved data" in text or ("saved" in text and ("nahi" in text or "no " in text))
            )
        if case.get("language") == "roman_urdu":
            checks["roman_urdu_detected"] = body.get("language") == "roman_urdu"
        if case.get("category") == "refusal":
            checks["refused"] = bool(body.get("error"))
        results.append(
            {
                "id": case["id"],
                "query": case["query"],
                "category": case["category"],
                "language": case["language"],
                "tools": tools,
                "checks": checks,
                "passed": all(checks.values()),
                "unsupported_numbers": grounding["unsupported_numbers"],
                "latency_ms": round(wall_ms, 2),
                "server_latency_ms": (body.get("latency") or {}).get("total_ms"),
            }
        )
    latencies = [r["latency_ms"] for r in results]
    by_check: dict[str, dict] = {}
    for r in results:
        for name, ok in r["checks"].items():
            slot = by_check.setdefault(name, {"passed": 0, "total": 0})
            slot["total"] += 1
            slot["passed"] += int(ok)
    passed = sum(r["passed"] for r in results)
    return {
        "cases": len(results),
        "passed": passed,
        "pass_rate_pct": round(passed / len(results) * 100, 1) if results else 0.0,
        "by_check": by_check,
        "latency_ms": {
            "p50": percentile(latencies, 0.5),
            "p95": percentile(latencies, 0.95),
            "mean": round(statistics.mean(latencies), 2) if latencies else 0.0,
            "note": "Wall-clock time of POST /api/agent/query in the FastAPI test client, LLM off.",
        },
        "results": results,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--json", default=None)
    args = parser.parse_args()
    report = run()
    print(f"Agent evals: {report['passed']}/{report['cases']} passed ({report['pass_rate_pct']}%)")
    for name, slot in report["by_check"].items():
        print(f"  {name}: {slot['passed']}/{slot['total']}")
    print(f"  latency p50 {report['latency_ms']['p50']} ms, p95 {report['latency_ms']['p95']} ms")
    for r in report["results"]:
        if not r["passed"]:
            print(f"  FAIL {r['id']} {r['query']!r}: {r['checks']} unsupported={r['unsupported_numbers']} tools={r['tools']}")
    if args.json:
        Path(args.json).write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
