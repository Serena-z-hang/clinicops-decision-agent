"""Evaluation harness: runs every question in eval/questions.json and scores
the result against the known answers of the planted scenarios.

Usage (from the project root):
    python eval/run_eval.py --mode rules   # no LLM, deterministic pipeline
    python eval/run_eval.py --mode llm     # full LangGraph + course model (run on SimonBB)

Writes eval/results/results_<mode>_<timestamp>.json and eval/results/summary.json.
Report only numbers produced by this script.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src import kpis  # noqa: E402
from src.pipeline import run_deterministic  # noqa: E402

RESULTS_DIR = ROOT / "eval" / "results"


def score(item: dict, res: dict) -> dict:
    answer = res.get("answer", "")
    checks = {"route_ok": res.get("intent") == item["expected_intent"]}
    if "expected_site" in item:
        checks["segment_ok"] = (res.get("site"), res.get("department")) == (item["expected_site"], item["expected_department"])
    if item.get("must_include_any"):
        checks["content_ok"] = any(re.search(p, answer, re.IGNORECASE) for p in item["must_include_any"])
    forbidden = [p for p in item.get("must_not", []) if re.search(p, answer, re.IGNORECASE)]
    checks["no_forbidden_claims"] = not forbidden
    if res.get("validation") is not None:
        checks["evidence_check_passed"] = bool(res["validation"]["passed"])
    return {**checks, "passed": all(checks.values()), "forbidden_matches": forbidden}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["rules", "llm"], default="rules")
    args = parser.parse_args()

    data = kpis.load_data()
    questions = json.loads((ROOT / "eval" / "questions.json").read_text(encoding="utf-8"))

    runner = None
    if args.mode == "llm":
        from src import graph as G

        llm = G.make_llm()
        if llm is None:
            sys.exit("No LLM credentials found (OPENAI_API_KEY / OPENAI_BASE_URL). Run on SimonBB.")
        compiled = G.build_graph(data, llm)
        runner = lambda q: G.run(compiled, q)  # noqa: E731
    else:
        runner = lambda q: run_deterministic(q, data)  # noqa: E731

    rows = []
    for item in questions:
        t0 = time.perf_counter()
        try:
            res = runner(item["question"])
            error = None
        except Exception as exc:  # record failures instead of crashing the run
            res, error = {}, f"{type(exc).__name__}: {exc}"
        elapsed = round(time.perf_counter() - t0, 2)
        s = score(item, res) if not error else {"passed": False}
        tools_called = [e["tool"] for e in res.get("evidence", [])]
        rows.append({
            "id": item["id"], "scenario": item["scenario"], "question": item["question"],
            "intent": res.get("intent"), "site": res.get("site"), "department": res.get("department"),
            "path": res.get("path"), "answer_source": res.get("answer_source"),
            "tools_called": tools_called, "seconds": elapsed, "error": error,
            "llm_error": res.get("llm_error"), **s, "answer": res.get("answer", ""),
        })
        print(f"{'PASS' if s['passed'] else 'FAIL'}  {item['id']:4} {elapsed:6.2f}s  "
              f"intent={res.get('intent')}  path={res.get('path')}  source={res.get('answer_source')}")

    # --- Operations Agent (goal-driven review) --------------------------------
    from src import review as R

    expected_order = ["Site 1 / Primary Care", "Site 2 / Pediatrics", "Site 3 / Pediatrics"]
    t0 = time.perf_counter()
    try:
        if args.mode == "llm":
            rev = G.run_review(G.build_review_graph(data, llm))
        else:
            rev = R.run_review_deterministic(data)
        review_row = {
            "ranking": [r["segment"] for r in rev["ranking"]["ranking"]],
            "ranking_correct": [r["segment"] for r in rev["ranking"]["ranking"]] == expected_order,
            "path": rev["path"], "agent_tool_calls": rev.get("tool_calls_made", 0),
            "auto_completed_steps": sum(1 for t in rev["trace"] if t.get("auto")),
            "self_checks": rev.get("reflections", 0),
            "evidence_check_passed": rev["validation"]["passed"], "answer_source": rev["answer_source"],
            "seconds": round(time.perf_counter() - t0, 2), "error": None,
        }
    except Exception as exc:
        review_row = {"error": f"{type(exc).__name__}: {exc}", "ranking_correct": False}
    print(f"\nOperations Agent review: {review_row}")

    def rate(key: str) -> str | None:
        vals = [r[key] for r in rows if key in r]
        return f"{sum(vals)}/{len(vals)}" if vals else None

    investigate = [r for r in rows if r["intent"] == "investigate"]
    summary = {
        "mode": args.mode,
        "run_at": datetime.now().isoformat(timespec="seconds"),
        "questions": len(rows),
        "passed": rate("passed"),
        "route_correct": rate("route_ok"),
        "segment_correct": rate("segment_ok"),
        "expected_content_found": rate("content_ok"),
        "no_forbidden_claims": rate("no_forbidden_claims"),
        "evidence_check_passed": rate("evidence_check_passed"),
        "investigations_answered_by_llm_agent": f"{sum(r['path'] == 'llm_agent' for r in investigate)}/{len(investigate)}",
        "answers_written_by_llm": f"{sum(r['answer_source'] == 'llm' for r in rows)}/{len(rows)}",
        "avg_seconds": round(sum(r["seconds"] for r in rows) / len(rows), 2),
        "agent_review_ranking_correct": review_row.get("ranking_correct"),
        "agent_review_path": review_row.get("path"),
        "agent_review_tool_calls_by_agent": review_row.get("agent_tool_calls"),
        "agent_review_auto_completed_steps": review_row.get("auto_completed_steps"),
        "agent_review_self_checks": review_row.get("self_checks"),
        "note": "Synthetic data with planted scenarios. Measures agreement with the answer key, not real-world impact.",
    }
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    (RESULTS_DIR / f"results_{args.mode}_{stamp}.json").write_text(json.dumps(rows, indent=2), encoding="utf-8")
    (RESULTS_DIR / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print("\n" + json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
