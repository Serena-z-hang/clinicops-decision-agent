"""Operations Agent: goal-driven weekly review (Stage 2).

The manager gives the agent a GOAL, e.g. "Review last week's operations and
recommend what to do first". The LLM agent then decides, step by step, which
tools to call: scan the network, investigate flagged clinics, diagnose
drivers, look up the operations playbook, simulate the options it wants to
consider, and rank the actions. Python computes every number.

This module holds the agent's extra tools and the node logic, independent of
LangGraph so it can be unit-tested. `graph.build_review_graph` wires it up
with the LLM tool-calling loop.

Safety nets (so the demo never breaks):
  * tool arguments are validated; errors are returned to the agent as data
  * a tool-call budget stops endless loops
  * `finalize_node` completes any step the agent skipped (marked "auto" in
    the trace) or runs the whole review with rules if no LLM is available
"""

from __future__ import annotations

import time
from datetime import datetime
from typing import Any

from src import brief, config as cfg, decision, kpis, tools
from src.pipeline import THINK_RE
from src.simulator import simulate, state_from_kpis
from src.tools import EvidenceStore
from src.validate import validate_answer

MAX_REVIEW_TOOL_CALLS = 24
MAX_REFLECTIONS = 1  # how many times the agent is asked to continue after a self-check
DEFAULT_GOAL = "Review last week's clinic operations and recommend what the operations manager should do first."
DRIVERS = list(decision.DRIVER_LABELS)
OPTION_IDS = list(decision.OPTION_DRIVER)


# ---------------------------------------------------------------------------
# Extra tools for the review agent
# ---------------------------------------------------------------------------
def _rpv(department: str) -> float:
    return cfg.FINANCE["revenue_per_visit"].get(department, cfg.FINANCE["default_revenue_per_visit"])


def diagnose_segment(data: dict, store: EvidenceStore, site: str, department: str) -> dict:
    """Rule-based driver analysis for one clinic segment, plus weekly revenue at risk."""
    tools._validate_segment(site, department)
    cur = kpis.compute_kpis(data, cfg.LAST_WEEK_START, site, department)
    pri = kpis.compute_kpis(data, cfg.PRIOR_WEEK_START, site, department)
    lost = max(0, pri["completed_visits"] - cur["completed_visits"])
    result = {
        "segment": f"{site} / {department}",
        "drivers": decision.diagnose(data, site, department),
        "visits_lost_vs_prior_week": lost,
        "revenue_at_risk_per_week": round(lost * _rpv(department)),
        "note": "Drivers are likely explanations supported by co-occurring evidence, not proven causes. "
                "Dollar figures are illustrative assumptions.",
    }
    return store.add("diagnose_segment", {"site": site, "department": department}, result)


def lookup_playbook(data: dict, store: EvidenceStore, driver: str) -> dict:
    """Operations playbook: standard interventions for a driver (domain knowledge)."""
    if driver not in DRIVERS:
        raise ValueError(f"Unknown driver '{driver}'. Valid: {DRIVERS}")
    # Generic descriptions; segment-specific lever values are set at simulation time.
    seg = {"capacity_reduction": ("Site 2", "Pediatrics"), "no_show_spike": ("Site 1", "Primary Care"),
           "new_patient_access": ("Site 3", "Pediatrics")}[driver]
    options = decision.candidate_options({"driver": driver, "slots_lost": 0}, data, *seg)
    result = {
        "driver": driver,
        "driver_label": decision.DRIVER_LABELS[driver],
        "options": [{"option_id": o["id"], "name": o["name"]} for o in options],
        "how_to_use": "Call simulate_intervention(site, department, option_id) for the options worth "
                      "considering. Lever values are sized to the segment automatically.",
        "source": "Operations playbook encoded for this prototype (general outpatient operations practice).",
    }
    return store.add("lookup_playbook", {"driver": driver}, result)


def simulate_intervention(data: dict, store: EvidenceStore, site: str, department: str, option_id: str) -> dict:
    """Simulate one playbook option for one segment (deterministic planning estimate)."""
    tools._validate_segment(site, department)
    if option_id not in decision.OPTION_DRIVER:
        raise ValueError(f"Unknown option_id '{option_id}'. Valid: {OPTION_IDS}")
    driver_kind = decision.OPTION_DRIVER[option_id]
    found = {d["driver"]: d for d in decision.diagnose(data, site, department)}
    driver = found.get(driver_kind) or {"driver": driver_kind, "slots_lost": 0}
    option = next(o for o in decision.candidate_options(driver, data, site, department) if o["id"] == option_id)
    cur = kpis.compute_kpis(data, cfg.LAST_WEEK_START, site, department)
    sim = simulate(state_from_kpis(cur, tools.baseline_kpis(data, site, department)), **option["levers"])
    result = {
        "option_id": option_id,
        "option": option["name"],
        "driver": driver_kind,
        "driver_detected_in_segment": driver_kind in found,
        "cost_note": option["cost_note"],
        **{k: v for k, v in sim.items() if k != "inputs"},
    }
    return store.add("simulate_intervention", {"site": site, "department": department, "option_id": option_id}, result)


def rank_actions(data: dict, store: EvidenceStore) -> dict:
    """Rank flagged segments by urgency + business impact, using the evidence gathered so far.

    priority score (0-10) = urgency (0-5) + impact (0-5)
      urgency: size of the change vs baseline, relative to the largest flagged change
      impact:  weekly visit revenue at risk, relative to the largest (illustrative $)
    """
    scan = tools.scan_anomalies(data)["anomalies"]
    segments: dict[tuple, list] = {}
    for a in scan:
        segments.setdefault((a["site"], a["department"]), []).append(a)

    sims: dict[tuple, list] = {}
    for rec in store.by_tool("simulate_intervention"):
        sims.setdefault((rec["args"]["site"], rec["args"]["department"]), []).append(rec)

    rows = []
    for (site, dept), items in segments.items():
        drivers = decision.diagnose(data, site, dept)
        cur = kpis.compute_kpis(data, cfg.LAST_WEEK_START, site, dept)
        pri = kpis.compute_kpis(data, cfg.PRIOR_WEEK_START, site, dept)
        rar = max(0, pri["completed_visits"] - cur["completed_visits"]) * _rpv(dept)
        options = sims.get((site, dept), [])
        primary = drivers[0]["driver"] if drivers else None
        best_net = max(options, key=lambda o: (o["financials"]["net_impact_per_week"], o["impact"]["visits_recovered"]),
                       default=None)
        if primary == "new_patient_access":
            best_ops = min(options, key=lambda o: o["impact"]["lead_time_change_days"], default=None)
        else:
            best_ops = max(options, key=lambda o: o["impact"]["visits_recovered"], default=None)
        rows.append({
            "site": site, "department": dept, "segment": f"{site} / {dept}",
            "driver": decision.DRIVER_LABELS.get(primary, "No driver identified") if primary else "No driver identified",
            "severity": max(a["severity"] for a in items),
            "revenue_at_risk_per_week": round(rar),
            "options_simulated": len(options),
            "best_net_option": None if not best_net else {
                "option": best_net["option"], "evidence_id": best_net["evidence_id"],
                "net_impact_per_week": best_net["financials"]["net_impact_per_week"]},
            "best_operational_option": None if not best_ops else {
                "option": best_ops["option"], "evidence_id": best_ops["evidence_id"],
                "visits_recovered": best_ops["impact"]["visits_recovered"],
                "lead_time_after_days": best_ops["projected"]["new_patient_lead_time_days"]},
        })
    max_sev = max((r["severity"] for r in rows), default=0) or 1
    max_rar = max((r["revenue_at_risk_per_week"] for r in rows), default=0)
    for r in rows:
        r["urgency_score"] = round(5 * r["severity"] / max_sev, 1)
        r["impact_score"] = round(5 * r["revenue_at_risk_per_week"] / max_rar, 1) if max_rar else 0.0
        r["priority_score"] = round(r["urgency_score"] + r["impact_score"], 1)
        r["severity"] = round(r["severity"], 3)
    rows.sort(key=lambda r: r["priority_score"], reverse=True)
    for i, r in enumerate(rows, 1):
        r["rank"] = i
    flagged = {(r["site"], r["department"]) for r in rows}
    result = {
        "ranking": rows,
        "not_flagged": [f"{s} / {d}" for s in cfg.SITES for d in cfg.DEPARTMENTS if (s, d) not in flagged],
        "method": "priority (0-10) = urgency (0-5, size of change vs baseline relative to the largest) + "
                  "impact (0-5, weekly visit revenue at risk relative to the largest; illustrative $).",
    }
    return store.add("rank_actions", {}, result)


REVIEW_TOOLS = {
    **tools.SEGMENT_TOOLS,
    "scan_anomalies": lambda data, store: tools.scan_anomalies(data, store),
    "diagnose_segment": diagnose_segment,
    "lookup_playbook": lookup_playbook,
    "simulate_intervention": simulate_intervention,
    "rank_actions": rank_actions,
}


def run_review_tool(name: str, data: dict, store: EvidenceStore, args: dict) -> dict:
    func = REVIEW_TOOLS.get(name)
    if func is None:
        return {"error": f"Unknown tool '{name}'. Available: {list(REVIEW_TOOLS)}"}
    try:
        return func(data, store, **args)
    except (TypeError, ValueError, StopIteration) as exc:
        return {"error": str(exc) or type(exc).__name__}


# ---------------------------------------------------------------------------
# Human-readable one-line summaries (for the live trace)
# ---------------------------------------------------------------------------
def summarize(rec: dict) -> str:
    if "error" in rec:
        return f"error: {rec['error']}"
    t = rec.get("tool")
    if t == "scan_anomalies":
        segs = sorted({f"{a['site']} / {a['department']}" for a in rec["anomalies"]})
        return f"{len(segs)} segments flagged: " + "; ".join(segs)
    if t == "compare_periods":
        moved = [f"{c['kpi']} {c['prior']}→{c['current']}" for c in rec["changes"] if c["meaningful"]]
        return f"{rec['segment']} vs {rec['comparison_period']}: " + (", ".join(moved) or "no meaningful change")
    if t == "capacity_check":
        ab = "; ".join(f"{a['provider_id']} absent {a['days_absent']} days" for a in rec["absences_last_week"]) or "no absences"
        s = rec["available_slots"]
        return f"{rec['segment']}: slots {s['prior_week']}→{s['last_week']}; {ab}"
    if t == "no_show_breakdown":
        r = rec["no_show_rate_pct"]
        return f"{rec['segment']}: no-show rate {r['prior_week']}%→{r['last_week']}%"
    if t == "new_patient_access":
        last = rec["weekly_trend"][-1]
        return (f"{rec['segment']}: lead time {last['new_patient_lead_time_days']} days vs baseline "
                f"{rec['baseline']['new_patient_lead_time_days']}; new-patient slots {last['new_patient_slots']}")
    if t == "event_lookup":
        return f"{rec['segment']}: " + (", ".join(e["event_type"] for e in rec["events"]) or "no events")
    if t == "get_kpi_summary":
        k = rec["kpis"]
        return f"{rec['segment']}: {k['completed_visits']} visits, no-show {k['no_show_rate_pct']}%"
    if t == "diagnose_segment":
        d = ", ".join(x["label"] for x in rec["drivers"]) or "no driver found"
        return f"{rec['segment']}: {d}; revenue at risk ${rec['revenue_at_risk_per_week']:,}/wk"
    if t == "lookup_playbook":
        return f"{rec['driver_label']}: " + ", ".join(o["option_id"] for o in rec["options"])
    if t == "simulate_intervention":
        f = rec["financials"]
        if rec["driver"] == "new_patient_access":
            effect = (f"lead time {rec['current']['new_patient_lead_time_days']}→"
                      f"{rec['projected']['new_patient_lead_time_days']} days")
        else:
            effect = f"{rec['impact']['visits_recovered']:+} visits"
        return f"{rec['segment']} · {rec['option']}: {effect}, net {brief._money(f['net_impact_per_week'])}/wk"
    if t == "rank_actions":
        return " > ".join(f"#{r['rank']} {r['segment']} ({r['priority_score']})" for r in rec["ranking"])
    return t or "result"


# ---------------------------------------------------------------------------
# State and node logic
# ---------------------------------------------------------------------------
def initial_review_state(goal: str = DEFAULT_GOAL) -> dict:
    return {
        "question": goal, "goal": goal, "intent": "review", "site": None, "department": None,
        "evidence": [], "trace": [], "interactions": [], "messages": [], "tool_calls_made": 0,
        "reflections": 0, "gaps": [],
        "path": "", "llm_error": None, "ranking": None, "answer": "", "answer_source": "",
        "validation": None, "compose_attempts": 0, "started_at": time.time(),
    }


def log_interaction(state: dict, kind: str, content: str, **extra) -> list:
    entry = {"t": round(time.time() - state.get("started_at", time.time()), 2), "type": kind, "content": content}
    entry.update(extra)
    return state.get("interactions", []) + [entry]


def trace_tool(state: dict, rec: dict, name: str, args: dict, auto: bool) -> dict:
    return {"step": "tool", "tool": name, "args": args, "evidence_id": rec.get("evidence_id"),
            "summary": summarize(rec), "auto": auto}


def coverage_gaps(state: dict, data: dict) -> list[str]:
    """Self-check after the agent says DONE: which parts of a complete review are missing?

    Uses only the evidence the agent gathered (plus the deterministic scan to know
    which segments were flagged). Returns plain-language gaps, empty if complete.
    """
    store = EvidenceStore(state["evidence"])
    gaps: list[str] = []
    if not store.by_tool("scan_anomalies"):
        gaps.append("You have not scanned the network yet (scan_anomalies).")
        return gaps
    flagged = []
    for a in store.by_tool("scan_anomalies")[-1]["anomalies"]:
        seg = (a["site"], a["department"])
        if seg not in flagged:
            flagged.append(seg)
    diagnosed = {(r["args"]["site"], r["args"]["department"]) for r in store.by_tool("diagnose_segment")}
    simulated = {(r["args"]["site"], r["args"]["department"]) for r in store.by_tool("simulate_intervention")}
    for site, dept in flagged:
        if (site, dept) not in diagnosed:
            gaps.append(f"{site} / {dept} was flagged but not diagnosed (diagnose_segment).")
        elif (site, dept) not in simulated and decision.diagnose(data, site, dept):
            gaps.append(f"{site} / {dept} has a likely driver but no simulated options "
                        "(lookup_playbook, then simulate_intervention).")
    ranks = store.by_tool("rank_actions")
    last_rank = int(ranks[-1]["evidence_id"][1:]) if ranks else -1
    last_sim = max((int(r["evidence_id"][1:]) for r in store.by_tool("simulate_intervention")), default=-1)
    if not ranks or last_sim > last_rank:
        gaps.append("Actions have not been ranked after the latest simulations (rank_actions).")
    return gaps


def reflect_node(state: dict, data: dict) -> dict:
    """Self-check step: if the review is incomplete, tell the agent what is missing."""
    gaps = coverage_gaps(state, data)
    n = state.get("reflections", 0) + 1
    if gaps:
        detail = f"self-check #{n}: {len(gaps)} gaps found; asking the agent to continue: " + " ".join(gaps)
    else:
        detail = f"self-check #{n}: review complete"
    return {"reflections": n, "gaps": gaps,
            "trace": state["trace"] + [{"step": "reflect", "detail": detail}],
            "interactions": log_interaction(state, "system→agent", detail)}


def finalize_node(state: dict, data: dict) -> dict:
    """Complete anything the agent skipped, so the review is always whole.

    Steps the agent performed keep their evidence; steps added here are
    marked auto=True in the trace and the interaction log.
    """
    store = EvidenceStore(state["evidence"])
    trace, interactions = list(state["trace"]), list(state["interactions"])
    added = 0

    def run(name: str, args: dict) -> dict:
        nonlocal added, trace, interactions
        rec = run_review_tool(name, data, store, args)
        added += 1
        trace.append(trace_tool(state, rec, name, args, auto=True))
        interactions = interactions + [{"t": round(time.time() - state.get("started_at", time.time()), 2),
                                        "type": "system→tool", "content": f"{name}({args})", "auto": True}]
        return rec

    if not store.by_tool("scan_anomalies"):
        run("scan_anomalies", {})
    flagged = []
    for a in store.by_tool("scan_anomalies")[-1]["anomalies"]:
        seg = (a["site"], a["department"])
        if seg not in flagged:
            flagged.append(seg)
    diagnosed = {(r["args"]["site"], r["args"]["department"]) for r in store.by_tool("diagnose_segment")}
    simulated = {(r["args"]["site"], r["args"]["department"], r["args"]["option_id"])
                 for r in store.by_tool("simulate_intervention")}
    for site, dept in flagged:
        if (site, dept) not in diagnosed:
            run("diagnose_segment", {"site": site, "department": dept})
        drivers = decision.diagnose(data, site, dept)
        if not drivers:
            continue
        primary = drivers[0]["driver"]
        option_ids = [k for k, v in decision.OPTION_DRIVER.items() if v == primary]
        if not any((site, dept, oid) in simulated for oid in option_ids):
            if not any(r["args"].get("driver") == primary for r in store.by_tool("lookup_playbook")):
                run("lookup_playbook", {"driver": primary})
            for oid in option_ids:
                run("simulate_intervention", {"site": site, "department": dept, "option_id": oid})

    ranks = store.by_tool("rank_actions")
    last_rank_id = int(ranks[-1]["evidence_id"][1:]) if ranks else -1
    last_sim_id = max((int(r["evidence_id"][1:]) for r in store.by_tool("simulate_intervention")), default=-1)
    if not ranks or last_sim_id > last_rank_id:
        run("rank_actions", {})

    if state.get("llm_error") or not state.get("tool_calls_made"):
        path = "fallback"
    else:
        path = "llm_agent" if added == 0 else "llm_agent+auto_completion"
    trace.append({"step": "finalize", "detail": f"{added} steps auto-completed" if added else "agent covered all steps"})
    return {"evidence": store.as_list(), "trace": trace, "interactions": interactions, "path": path,
            "ranking": store.by_tool("rank_actions")[-1]}


def template_review(ranking: dict, evidence: list[dict], tool_calls: int, path: str) -> str:
    rows = ranking["ranking"]
    rid = ranking["evidence_id"]
    m = brief._money
    lines = ["### Executive Summary"]
    if rows:
        top = rows[0]
        lines.append(f"{len(rows)} clinic segments changed meaningfully last week [{rid}]. Top priority: "
                     f"**{top['segment']}** ({top['driver'].lower()}), priority score {top['priority_score']}/10 [{rid}].")
    else:
        lines.append(f"No clinic segment changed meaningfully last week [{rid}]. No action needed.")
    lines.append("\n### Priority Actions")
    for r in rows:
        lines.append(f"\n**{r['rank']}. {r['segment']}: {r['driver']}** (priority {r['priority_score']}/10 = "
                     f"urgency {r['urgency_score']} + impact {r['impact_score']}) [{rid}]\n")
        if r["revenue_at_risk_per_week"]:
            lines.append(f"- Weekly visit revenue at risk: {m(r['revenue_at_risk_per_week'])} (illustrative) [{rid}]")
        bn, bo = r["best_net_option"], r["best_operational_option"]
        access = "access" in r["driver"].lower()
        if bo and access:
            lines.append(f"- Largest access improvement: **{bo['option']}**, new-patient lead time to "
                         f"{bo['lead_time_after_days']} days [{bo['evidence_id']}]")
        if bn:
            lines.append(f"- Best estimated net impact: **{bn['option']}**, {m(bn['net_impact_per_week'])}/week "
                         f"[{bn['evidence_id']}]")
        if bo and not access and bo["option"] != (bn or {}).get("option"):
            lines.append(f"- Most visits recovered: **{bo['option']}**, {bo['visits_recovered']:+} visits "
                         f"[{bo['evidence_id']}]; trade-off for the manager to weigh")
    lines.append("\n### Not Flagged")
    lines.append(", ".join(ranking["not_flagged"]) + f" [{rid}]" if ranking["not_flagged"] else "None")
    lines.append("\n### How This Review Was Produced")
    if path == "fallback":
        lines.append("- Rule-based mode: the review steps ran automatically without the AI model.")
    else:
        lines.append(f"- The AI agent made {tool_calls} tool calls; evidence path: `{path}`.")
    lines.append("- Priority = urgency + business impact; dollar figures are illustrative. "
                 "Drivers are likely explanations, not proven causes. The manager makes the final decision.")
    lines.append("\n### Data Evidence")
    lines += [f"- [{e['evidence_id']}] {e['tool']}" for e in evidence]
    return "\n".join(lines)


REVIEW_COMPOSE_FORMAT = """FORMAT
### Executive Summary
(2 sentences: how many segments changed and the top priority, cite)
### Priority Actions
(numbered, in the order of the rank_actions result: segment, likely driver, recommended option with its
estimated net impact per week and operational effect, cite evidence IDs)
### Not Flagged
(segments with no meaningful change)
### How This Review Was Produced
(one sentence: the agent used tools; dollar figures are illustrative; the manager decides)
### Data Evidence
(list the evidence IDs used)"""


def compose_review_node(state: dict, data: dict, llm: Any = None) -> dict:
    attempts = state["compose_attempts"] + 1
    ev = state["evidence"]
    if llm is not None:
        try:
            messages = [("system", brief.COMPOSE_SYSTEM_PROMPT),
                        ("human", f"GOAL: {state['goal']}\nPERIOD: week starting {cfg.LAST_WEEK_START.isoformat()}\n\n"
                                  f"EVIDENCE JSON:\n{brief._compact(ev)}\n\n{REVIEW_COMPOSE_FORMAT}")]
            prev = state.get("validation")
            if prev and not prev["passed"]:
                messages.append(("human", "Your previous draft failed validation. Unsupported numbers: "
                                          f"{prev['unsupported_numbers']}; unknown evidence IDs: "
                                          f"{prev['unknown_evidence_ids']}. Rewrite using only numbers from the "
                                          "EVIDENCE JSON and cite evidence IDs like [E1]."))
            resp = llm.invoke(messages)
            text = THINK_RE.sub("", getattr(resp, "content", str(resp))).strip()
            if "###" in text:
                return {"answer": text, "answer_source": "llm", "compose_attempts": attempts,
                        "interactions": log_interaction(state, "agent→user", "brief written by LLM"),
                        "trace": state["trace"] + [{"step": "compose", "detail": f"LLM draft (attempt {attempts})"}]}
            err = "LLM answer missing required format"
        except Exception as exc:
            err = f"{type(exc).__name__}: {exc}"[:200]
        return {"answer": template_review(state["ranking"], ev, state["tool_calls_made"], state["path"]),
                "answer_source": "template", "llm_error": state.get("llm_error") or err, "compose_attempts": attempts,
                "interactions": log_interaction(state, "agent→user", f"template brief ({err})"),
                "trace": state["trace"] + [{"step": "compose", "detail": f"template fallback ({err})"}]}
    return {"answer": template_review(state["ranking"], ev, state["tool_calls_made"], state["path"]),
            "answer_source": "template", "compose_attempts": attempts,
            "interactions": log_interaction(state, "agent→user", "template brief (no LLM)"),
            "trace": state["trace"] + [{"step": "compose", "detail": "template (no LLM)"}]}


def validate_review_node(state: dict, data: dict) -> dict:
    v = validate_answer(state["answer"], state["evidence"])
    if not v["passed"] and state.get("answer_source") == "llm" and state.get("compose_attempts", 0) > 1:
        # Rewrite also failed: replace the LLM brief with the template built from tool outputs.
        answer = template_review(state["ranking"], state["evidence"], state["tool_calls_made"], state["path"])
        fallback = validate_answer(answer, state["evidence"])
        reason = "LLM brief failed validation after one rewrite; replaced with template"
        return {"answer": answer, "answer_source": "template", "llm_error": reason, "validation": fallback,
                "interactions": log_interaction(state, "system→agent", reason),
                "trace": state["trace"] + [{"step": "validate", "detail": {"llm_draft": v, "fallback": reason,
                                                                           "template_passed": fallback["passed"]}}]}
    return {"validation": v, "trace": state["trace"] + [{"step": "validate", "detail": "passed" if v["passed"] else v}]}


def after_validate(state: dict) -> str:
    v = state["validation"]
    if not v["passed"] and state["answer_source"] == "llm" and state["compose_attempts"] <= 1:
        return "retry"
    return "done"


def run_review_deterministic(data: dict, goal: str = DEFAULT_GOAL) -> dict:
    """Whole review without an LLM (tests and the app's rule-based mode)."""
    state = initial_review_state(goal)
    state["interactions"] = log_interaction(state, "user→agent", goal)
    state.update(finalize_node(state, data))
    state.update(compose_review_node(state, data, None))
    state.update(validate_review_node(state, data))
    state["finished_at"] = datetime.now().isoformat(timespec="seconds")
    return state
