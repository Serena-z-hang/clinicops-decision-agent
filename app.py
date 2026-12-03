"""ClinicOps Decision Agent - Streamlit app.

Run:  streamlit run app.py
On SimonBB use the port you were assigned, e.g.:
      streamlit run app.py --server.port 16642 --server.address 0.0.0.0
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd
import streamlit as st

from src import config as cfg
from src import kpis, simulator, tools
from src.pipeline import run_deterministic

ROOT = Path(__file__).resolve().parent
MAX_AI_QUESTIONS = 20  # per browser session, protects the shared course model
PAGES = ["Dashboard", "AI Operations Analyst", "What-if Simulator", "About & Method"]
EXAMPLES = [
    "What should the operations manager investigate first?",
    "Why did pediatric visits drop at Site 2 last week?",
    "Why did no-shows spike at Site 1 Primary Care?",
    "What should we do about the new-patient backlog at Site 3?",
    "Anything unusual at Site 3 Primary Care last week?",
]

st.set_page_config(page_title="ClinicOps Decision Agent", page_icon="🏥", layout="wide")


# ---------------------------------------------------------------------------
# Data and engine
# ---------------------------------------------------------------------------
@st.cache_data(show_spinner=False)
def load_data() -> dict:
    return kpis.load_data()


@st.cache_resource(show_spinner=False)
def get_engine():
    """Returns (graph_module, llm_graph, rules_graph, status).

    * llm_graph:   LangGraph with the course model (None if unavailable)
    * rules_graph: the same LangGraph without an LLM (None if LangGraph is missing)
    If LangGraph itself is not installed, the app uses pipeline.run_deterministic.
    """
    data = load_data()
    try:
        from src import graph as graph_module
    except ImportError as exc:
        return None, None, None, f"LangGraph not installed ({exc.name}); rule-based pipeline"
    try:
        llm = graph_module.make_llm()
    except Exception:  # missing package or bad configuration
        llm = None
    llm_graph = graph_module.build_graph(data, llm) if llm is not None else None
    rules_graph = graph_module.build_graph(data, None)
    status = "LLM available (simonbb)" if llm_graph else "No LLM credentials found; rule-based mode"
    return graph_module, llm_graph, rules_graph, status


@st.cache_data(show_spinner=False, max_entries=200)
def cached_run(question: str, intent, site, dept, use_llm: bool) -> dict:
    """Same inputs -> same result. Lets you warm up demo questions before presenting."""
    graph_module, llm_graph, rules_graph, _ = get_engine()
    graph = llm_graph if (use_llm and llm_graph is not None) else rules_graph
    if graph is not None:
        return graph_module.run(graph, question, intent, site, dept)
    return run_deterministic(question, load_data(), intent, site, dept)


data = load_data()
graph_module, llm_graph, rules_graph, engine_status = get_engine()

ss = st.session_state
ss.setdefault("page", PAGES[0])
ss.setdefault("ai_count", 0)
ss.setdefault("pending", None)
ss.setdefault("last_result", None)
ss.setdefault("decisions", [])


def go_analyze(question: str, intent: str | None = None, site: str | None = None, dept: str | None = None):
    """Button callback: queue an analysis and switch to the analyst page."""
    ss.pending = {"question": question, "intent": intent, "site": site, "dept": dept}
    ss.page = "AI Operations Analyst"


def run_analysis(question: str, intent=None, site=None, dept=None) -> None:
    if ss.ai_count >= MAX_AI_QUESTIONS:
        st.warning(f"Session limit of {MAX_AI_QUESTIONS} questions reached. Refresh the page to start over.")
        return
    ss.ai_count += 1
    use_llm = bool(ss.get("use_llm", True)) and llm_graph is not None
    with st.spinner("Routing the question, calling analytical tools, and checking evidence..."):
        result = dict(cached_run(question, intent, site, dept, use_llm))
    result["asked_at"] = datetime.now().strftime("%Y-%m-%d %H:%M")
    result["engine"] = "LLM agent" if use_llm else "Rule-based"
    ss.last_result = result


# ---------------------------------------------------------------------------
# Sidebar
# ---------------------------------------------------------------------------
with st.sidebar:
    st.markdown("## 🏥 ClinicOps")
    st.caption("Decision Agent for outpatient operations")
    st.radio("Navigate", PAGES, key="page", label_visibility="collapsed")
    st.divider()
    last_end = cfg.LAST_WEEK_START + timedelta(days=6)
    st.markdown(f"**Last week:** {cfg.LAST_WEEK_START:%b %d} – {last_end:%b %d, %Y}")
    st.markdown(f"**Engine:** {engine_status}")
    st.toggle("Use AI model", key="use_llm", value=True, disabled=llm_graph is None,
              help="Turn off to use the rule-based pipeline (same tools and data, template answers). "
                   "Useful as a demo backup if the course model is slow.")
    st.markdown(f"**AI questions used:** {ss.ai_count} / {MAX_AI_QUESTIONS}")
    st.divider()
    st.caption(
        "⚠️ 100% synthetic, fictional data for an educational demo. "
        "Operations analytics only. No clinical advice."
    )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _seg_label(site, dept) -> str:
    return f"{site or 'All sites'} / {dept or 'All departments'}"


def kpi_cards(site, dept) -> None:
    cur = kpis.compute_kpis(data, cfg.LAST_WEEK_START, site, dept)
    pri = kpis.compute_kpis(data, cfg.PRIOR_WEEK_START, site, dept)
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Completed Visits", f"{cur['completed_visits']:,}",
              f"{cur['completed_visits'] - pri['completed_visits']:+,} vs prior week", border=True)
    c2.metric("No-Show Rate", f"{100 * cur['no_show_rate']:.1f}%",
              f"{100 * (cur['no_show_rate'] - pri['no_show_rate']):+.1f} pp", delta_color="inverse", border=True)
    c3.metric("Slot Utilization", f"{100 * cur['slot_utilization']:.1f}%",
              f"{100 * (cur['slot_utilization'] - pri['slot_utilization']):+.1f} pp", border=True)
    c4.metric("New Patient Lead Time", f"{cur['new_patient_lead_time']:.1f} days",
              f"{cur['new_patient_lead_time'] - pri['new_patient_lead_time']:+.1f} days",
              delta_color="inverse", border=True)


def brief_markdown(result: dict) -> str:
    v = result.get("validation") or {}
    lines = [
        "# ClinicOps Decision Brief",
        f"_Generated {result.get('asked_at', '')} · synthetic data · educational demo_",
        "",
        f"**Question:** {result['question']}",
        f"**Segment:** {_seg_label(result.get('site'), result.get('department'))}",
        f"**Route:** {result.get('intent')} · **Answer source:** {result.get('answer_source')}",
        "",
        result.get("answer", ""),
        "",
        f"**Evidence check:** {'passed' if v.get('passed') else 'see warnings'} "
        f"({v.get('checked_numbers', 0)} numbers checked)",
    ]
    for d in ss.decisions:
        if d["segment"] == _seg_label(result.get("site"), result.get("department")):
            lines.append(f"\n**Manager decision ({d['time']}):** {d['option']}. Note: {d['note'] or '-'}")
    lines.append("\n## Evidence appendix\n```json\n" + json.dumps(result.get("evidence", []), indent=2, default=str) + "\n```")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Page: Dashboard
# ---------------------------------------------------------------------------
def page_dashboard() -> None:
    st.title("Operations Dashboard")
    st.caption("Weekly KPIs for a fictional tech-enabled outpatient network · last week vs prior week")

    f1, f2 = st.columns(2)
    site = f1.selectbox("Site", ["All sites"] + cfg.SITES)
    dept = f2.selectbox("Department", ["All departments"] + cfg.DEPARTMENTS)
    site = None if site == "All sites" else site
    dept = None if dept == "All departments" else dept
    kpi_cards(site, dept)

    st.subheader("Flagged this week")
    st.caption("Rule-based: meaningful week-over-week changes in the unfavorable direction, "
               "ranked by size of change vs the baseline (weeks 1–10).")
    scan = tools.scan_anomalies(data)["anomalies"]
    if not scan:
        st.success("No meaningful negative changes last week.")
    grouped: dict[tuple, list] = {}
    for a in scan:
        grouped.setdefault((a["site"], a["department"]), []).append(a)
    for (s, d), items in grouped.items():
        with st.container(border=True):
            left, b1, b2 = st.columns([6, 1.3, 1.6])
            details = " · ".join(
                f"{a['kpi_label']}: {a['prior_week']} → {a['last_week']}{'%' if a['unit'] == '%' else ' ' + a['unit']}"
                for a in items
            )
            left.markdown(f"**{s} / {d}**  \n{details}")
            b1.button("Investigate", key=f"inv-{s}-{d}", on_click=go_analyze,
                      args=(f"Investigate {s} {d}: what changed last week and why?", "investigate", s, d))
            b2.button("Recommend actions", key=f"dec-{s}-{d}", type="primary", on_click=go_analyze,
                      args=(f"Recommend operational actions for {s} {d}.", "decide", s, d))

    st.subheader("Weekly trend")
    metric = st.selectbox("KPI", list(cfg.KPI_DEFINITIONS),
                          format_func=lambda k: cfg.KPI_DEFINITIONS[k]["label"])
    weekly = kpis.weekly_kpis(data, site, dept)
    series = weekly.set_index("week_start")[[metric]].copy()
    if cfg.KPI_DEFINITIONS[metric]["kind"] == "rate":
        series[metric] = series[metric] * 100
    series.columns = [cfg.KPI_DEFINITIONS[metric]["label"] + (" (%)" if cfg.KPI_DEFINITIONS[metric]["kind"] == "rate" else "")]
    st.line_chart(series)
    with st.expander("Weekly KPI table"):
        st.dataframe(weekly, hide_index=True, width="stretch")


# ---------------------------------------------------------------------------
# Page: AI Operations Analyst
# ---------------------------------------------------------------------------
def page_analyst() -> None:
    st.title("AI Operations Analyst")
    st.caption("Ask about visits, no-shows, utilization or new-patient access. "
               "Numbers come from Python tools; the AI selects tools and explains the evidence.")

    st.markdown("**Try an example**")
    cols = st.columns(2)
    for i, q in enumerate(EXAMPLES):
        cols[i % 2].button(q, key=f"ex-{q}", on_click=go_analyze, args=(q,), width="stretch")

    with st.form("ask", clear_on_submit=False):
        question = st.text_input("Your question", placeholder="e.g., Why did pediatric visits drop at Site 2 last week?")
        submitted = st.form_submit_button("Analyze", type="primary")
    if submitted and question.strip():
        run_analysis(question.strip())
    if ss.pending:
        p, ss.pending = ss.pending, None
        run_analysis(p["question"], p["intent"], p["site"], p["dept"])

    res = ss.last_result
    if not res:
        st.info("Pick an example, ask a question, or use the buttons on the Dashboard.")
        return

    st.divider()
    seg = _seg_label(res.get("site"), res.get("department"))
    st.markdown(f"**Question:** {res['question']}")
    chips = [f"Route: `{res.get('intent')}`", f"Segment: `{seg}`"]
    if res.get("path"):
        chips.append(f"Evidence path: `{res['path']}`")
    if res.get("answer_source"):
        chips.append(f"Written by: `{res['answer_source']}`")
    if res.get("engine"):
        chips.append(f"Engine: `{res['engine']}`")
    st.caption(" · ".join(chips))
    if res.get("route_note"):
        st.caption(res["route_note"])

    with st.container(border=True):
        st.markdown(res.get("answer", ""))

    v = res.get("validation")
    if v:
        if v["passed"]:
            st.success(f"Evidence check passed: {v['checked_numbers']} numbers traced to tool outputs; "
                       f"cites {', '.join(v['cited_evidence_ids'])}.")
        else:
            st.warning("Evidence check warnings: "
                       f"unsupported numbers {v['unsupported_numbers'] or 'none'}; "
                       f"unknown evidence IDs {v['unknown_evidence_ids'] or 'none'}; "
                       f"citations present: {v['has_citations']}.")
    if res.get("llm_error"):
        st.caption(f"LLM note: {res['llm_error']}")

    plan = res.get("plan")
    if res.get("intent") == "decide" and plan and plan.get("options"):
        st.subheader("Options (simulated in Python)")
        rows = [{
            "Option": o["option"],
            "Completed visits (proj.)": o["projected"]["completed_visits"],
            "Visits recovered": o["impact"]["visits_recovered"],
            "New-pt lead time (proj., days)": o["projected"]["new_patient_lead_time_days"],
            "Extra provider sessions": o["impact"]["extra_provider_sessions"],
            "Return slots lost": o["impact"]["return_visit_slots_lost"],
            "Cost / trade-off": o["cost_note"],
            "Evidence": o["evidence_id"],
        } for o in plan["options"]]
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")

        with st.container(border=True):
            st.markdown("**Manager decision** (human-in-the-loop)")
            rid = f"{res.get('site')}-{res.get('department')}-{res.get('asked_at')}"  # fresh widgets per result
            choice = st.radio("Choose an option", [o["option"] for o in plan["options"]] + ["Defer / need more information"],
                              key=f"decision_choice-{rid}")
            note = st.text_input("Note (optional)", key=f"decision_note-{rid}")
            if st.button("Record decision", key=f"record-{rid}"):
                ss.decisions.append({"time": datetime.now().strftime("%Y-%m-%d %H:%M"), "segment": seg,
                                     "option": choice, "note": note})
                st.success("Decision recorded and added to the downloadable brief.")

    st.download_button("Download brief (.md)", brief_markdown(res),
                       file_name=f"clinicops_brief_{(res.get('site') or 'network').replace(' ', '')}.md",
                       mime="text/markdown")

    with st.expander(f"Evidence ({len(res.get('evidence', []))} tool outputs)"):
        for item in res.get("evidence", []):
            st.markdown(f"**[{item['evidence_id']}] {item['tool']}** · args: `{item.get('args')}`")
            st.json({k: v for k, v in item.items() if k not in ("evidence_id", "tool", "args", "inputs")}, expanded=False)
    with st.expander("Agent trace"):
        st.dataframe(pd.DataFrame([{"step": t["step"], "detail": str(t["detail"])} for t in res.get("trace", [])]),
                     hide_index=True, width="stretch")


# ---------------------------------------------------------------------------
# Page: What-if Simulator
# ---------------------------------------------------------------------------
def page_simulator() -> None:
    st.title("What-if Simulator")
    st.caption("Deterministic planning estimate (no AI): what would last week have looked like with these levers?")

    c1, c2 = st.columns(2)
    site = c1.selectbox("Site", cfg.SITES, index=1)
    dept = c2.selectbox("Department", cfg.DEPARTMENTS, index=0)
    cur = kpis.compute_kpis(data, cfg.LAST_WEEK_START, site, dept)
    state = simulator.state_from_kpis(cur, tools.baseline_kpis(data, site, dept))

    st.markdown("**Levers**")
    l1, l2, l3 = st.columns(3)
    add_slots = l1.slider("Extra provider slots / week", 0, 120, 0, step=simulator.SLOTS_PER_SESSION,
                          help=f"{simulator.SLOTS_PER_SESSION} slots = one half-day session")
    add_new = l1.slider("Extra new-patient slots / week", 0, 48, 0, step=simulator.SLOTS_PER_SESSION)
    max_shift = max(0, state.available_slots - state.new_patient_slots)
    shift = l2.slider("Convert return slots → new-patient slots", 0, min(max_shift, 90), 0, step=5)
    current_ns = round(100 * state.no_show_rate * 2) / 2
    ns = l2.slider("No-show rate after intervention (%)", 0.0, 40.0, float(current_ns), step=0.5)
    overbook = l3.slider("Overbooking (% of capacity)", 0, 20, 0)

    sim = simulator.simulate(
        state, add_slots=add_slots, add_new_slots=add_new, shift_to_new=shift,
        no_show_target=None if ns == current_ns else ns / 100, overbook_pct=overbook / 100,
    )
    cur_d, proj = sim["current"], sim["projected"]
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Completed visits", proj["completed_visits"], f"{proj['completed_visits'] - cur_d['completed_visits']:+}", border=True)
    m2.metric("No-show rate", f"{proj['no_show_rate_pct']}%",
              f"{proj['no_show_rate_pct'] - cur_d['no_show_rate_pct']:+.1f} pp", delta_color="inverse", border=True)
    m3.metric("Slot utilization", f"{proj['slot_utilization_pct']}%",
              f"{(proj['slot_utilization_pct'] or 0) - (cur_d['slot_utilization_pct'] or 0):+.1f} pp", border=True)
    m4.metric("New-patient lead time", f"{proj['new_patient_lead_time_days']} days",
              f"{proj['new_patient_lead_time_days'] - cur_d['new_patient_lead_time_days']:+.1f} days",
              delta_color="inverse", border=True)

    i = sim["impact"]
    st.markdown(
        f"**Cost & trade-offs:** {i['extra_provider_sessions']} extra provider sessions · "
        f"{i['return_visit_slots_lost']} return-visit slots converted · "
        f"expected overflow {i['expected_overflow_patients']} patients"
    )
    with st.expander("Assumptions"):
        for a in sim["assumptions"]:
            st.markdown(f"- {a}")


# ---------------------------------------------------------------------------
# Page: About
# ---------------------------------------------------------------------------
def page_about() -> None:
    st.title("About & Method")
    st.markdown(
        "**ClinicOps Decision Agent** helps an outpatient operations manager answer three questions: "
        "*what changed, why, and what should we do first?* It is a CIS 438 Agentic AI Applications capstone."
    )
    st.subheader("Architecture")
    st.code(
        "question / UI action\n"
        "  -> route (rules + clinical guardrail)\n"
        "     -> lookup | triage            (Python tools)\n"
        "     -> investigate: agent <-> tools (LLM chooses tools)  -> ensure_evidence\n"
        "     -> decide: diagnose -> playbook -> simulate options (Python)\n"
        "  -> compose (LLM writes brief; template fallback)\n"
        "  -> validate (numbers traced to evidence; one retry)",
        language="text",
    )
    st.markdown(
        "- **Python computes, the LLM explains.** KPIs, comparisons and simulations are computed in code.\n"
        "- **Deterministic routing.** Early tests showed the course model is reliable at tool calling but "
        "not at intent classification, so routing uses UI actions and rules.\n"
        "- **Clinical guardrail** before any LLM call.\n"
        "- **Human-in-the-loop:** the manager records the final decision."
    )
    st.subheader("KPI definitions")
    st.dataframe(pd.DataFrame([{"KPI": v["label"], "Definition": v["definition"]}
                               for v in cfg.KPI_DEFINITIONS.values()]), hide_index=True, width="stretch")
    st.caption("Meaningful change: counts/days ≥ 10% relative; rates ≥ 3 percentage points.")

    st.subheader("Evaluation")
    summary_path = ROOT / "eval" / "results" / "summary.json"
    if summary_path.exists():
        summary = json.loads(summary_path.read_text(encoding="utf-8"))
        st.markdown(f"Latest run: **{summary.get('mode')} mode**, {summary.get('run_at')}")
        st.dataframe(pd.DataFrame([{"Metric": k.replace("_", " "), "Result": v} for k, v in summary.items()
                                   if k not in ("mode", "run_at", "note")]), hide_index=True, width="stretch")
        if summary.get("mode") == "rules":
            st.caption("Rules mode is a software self-check (templates share rules with the answer key), "
                       "not a measure of the AI agent.")
    else:
        st.info("Run `python eval/run_eval.py --mode llm` on SimonBB to generate evaluation results.")
    st.caption("All data is synthetic. Results describe performance on planted test scenarios, "
               "not real-world impact.")


{"Dashboard": page_dashboard, "AI Operations Analyst": page_analyst,
 "What-if Simulator": page_simulator, "About & Method": page_about}[ss.page]()
