"""Preflight check before deploying (run on SimonBB from the project root):

    python scripts/check_env.py

Checks Python version, installed package versions vs requirements.txt, data
files, model credentials (presence only, never printed), the real model name,
and one tiny tool-calling request. Prints PASS / WARN / FAIL for each item.
"""

from __future__ import annotations

import os
import sys
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

results: list[tuple[str, str, str]] = []


def record(status: str, item: str, detail: str = "") -> None:
    results.append((status, item, detail))
    print(f"[{status:4}] {item}" + (f" - {detail}" if detail else ""))


def check_python() -> None:
    v = sys.version_info
    status = "PASS" if (v.major, v.minor) >= (3, 12) else "FAIL"
    record(status, "Python version", f"{v.major}.{v.minor}.{v.micro} (needs 3.12+)")


def check_packages() -> None:
    for line in (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines():
        line = line.split("#")[0].strip()
        if not line:
            continue
        name, _, pinned = line.partition("==")
        try:
            installed = metadata.version(name)
        except metadata.PackageNotFoundError:
            record("FAIL", f"package {name}", "not installed (pip install --user -r requirements.txt)")
            continue
        if pinned and installed != pinned:
            record("WARN", f"package {name}", f"installed {installed}, pinned {pinned}")
        else:
            record("PASS", f"package {name}", installed)


def check_data() -> None:
    for name in ("appointments.csv", "provider_capacity.csv", "operational_events.csv", "answer_key.json"):
        path = ROOT / "data" / name
        record("PASS" if path.exists() else "FAIL", f"data/{name}",
               f"{path.stat().st_size:,} bytes" if path.exists() else "missing: run python scripts/generate_data.py")


def check_model() -> None:
    from src.model_info import _load_env, describe_model

    _load_env()
    has_key, has_url = bool(os.getenv("OPENAI_API_KEY")), bool(os.getenv("OPENAI_BASE_URL"))
    record("PASS" if has_key else "WARN", "OPENAI_API_KEY", "present" if has_key else "missing (app runs in rule-based mode)")
    record("PASS" if has_url else "WARN", "OPENAI_BASE_URL", "present" if has_url else "missing (app runs in rule-based mode)")
    if not (has_key and has_url):
        return
    record("PASS", "Model", describe_model())
    try:
        from src import graph as G

        llm = G.make_llm()
        msg = llm.bind_tools(G.TOOL_SPECS).invoke(
            "Use a tool to compare last week with the prior week for Site 2 Pediatrics.")
        calls = [c["name"] for c in (msg.tool_calls or [])]
        record("PASS" if calls else "WARN", "Tool-calling smoke test",
               f"model called {calls}" if calls else "model answered without calling a tool")
    except Exception as exc:  # report, do not crash
        record("FAIL", "Tool-calling smoke test", f"{type(exc).__name__}: {str(exc)[:160]}")


def main() -> None:
    print(f"ClinicOps preflight · project: {ROOT}\n")
    check_python()
    check_packages()
    check_data()
    check_model()
    fails = sum(s == "FAIL" for s, _, _ in results)
    warns = sum(s == "WARN" for s, _, _ in results)
    print(f"\nSummary: {fails} FAIL, {warns} WARN, {len(results) - fails - warns} PASS")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
