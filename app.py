"""ClinicOps Decision Agent - Streamlit app.

Run:  streamlit run app.py
On SimonBB use your assigned port, e.g.:
      streamlit run app.py --server.port <port> --server.address 0.0.0.0
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

from src import config as cfg
from src import kpis, report, review, simulator, tools
from src.pipeline import run_deterministic

ROOT = Path(__file__).resolve().parent
MAX_AI_QUESTIONS = 20  # per browser session, protects the shared course model
PAGES = ["Dashboard", "Operations Agent", "AI Operations Analyst", "What-if Simulator", "Weekly Review",
         "About & Method"]
EXAMPLES = [
    "What should the operations manager investigate first?",
    "Why did pediatric visits drop at Site 2 last week?",
    "Why did no-shows spike at Site 1 Primary Care?",
    "What should we do about the new-patient backlog at Site 3?",
    "Anything unusual at Site 3 Primary Care last week?",
]
TEAL, RED, AMBER, GREEN, SLATE = "#0F766E", "#DC2626", "#D97706", "#16A34A", "#64748B"

st.set_page_config(page_title="ClinicOps Decision Agent", page_icon="🏥", layout="wide")

st.markdown(
    """
<style>
.block-container {padding-top: 1.6rem; max-width: 1250px;}
.hero {background: linear-gradient(120deg, #0F766E 0%, #115E59 55%, #134E4A 100%);
       color: #fff; border-radius: 14px; padding: 22px 28px; margin-bottom: 18px;}
.hero-title {font-size: 1.75rem; font-weight: 700; letter-spacing: -0.01em;}
.hero-sub {opacity: .9; margin-top: 4px; font-size: 1rem;}
.chips {margin-top: 12px;}
.chip {display: inline-block; background: rgba(255,255,255,.16); border: 1px solid rgba(255,255,255,.25);
       border-radius: 999px; padding: 3px 12px; font-size: .82rem; margin: 0 6px 6px 0;}
.chip.warn {background: rgba(251,191,36,.25); border-color: rgba(251,191,36,.6);}
.sev {display: inline-block; border-radius: 6px; padding: 1px 8px; font-size: .75rem; font-weight: 700;
      color: #fff; margin-right: 8px; vertical-align: middle;}
.seg-title {font-weight: 700; font-size: 1.05rem;}
.muted {color: #64748B; font-size: .88rem;}
.kpi-change {font-size: .92rem; margin-top: 2px;}
[data-testid="stHeaderActionElements"] {display: none;}
.section-label {text-transform: uppercase; letter-spacing: .06em; font-size: .75rem; color: #64748B;
                font-weight: 700; margin: 6px 0 2px 0;}
</style>
""",
    unsafe_allow_html=True,
)


# ---------------------------------------------------------------------------
# Data and engine
# ---------------------------------------------------------------------------
@st.cache_data(show_spinner=False)
def load_data() -> dict:
    return kpis.load_data()


@st.cache_data(show_spinner=False, ttl=3600)
def model_description() -> str | None:
    """Real model name from the endpoint's /models list (None if unavailable)."""
    try:
        from src.model_info import describe_model

        return describe_model(timeout=4)
    except Exception:
        return None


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


@st.cache_resource(show_spinner=False)
def get_review_engine():
    """(graph_module, llm_review_graph, rules_review_graph); graphs are None if LangGraph is missing."""
    try:
        from src import graph as G
    except ImportError:
        return None, None, None
    try:
        llm = G.make_llm()
    except Exception:
        llm = None
    d = load_data()
    return G, (G.build_review_graph(d, llm) if llm is not None else None), G.build_review_graph(d, None)


@st.cache_resource(show_spinner=False)
def review_cache() -> dict:
    """Finished agent runs, shared across sessions, so a warmed-up demo replays instantly."""
    return {}


@st.cache_data(show_spinner=False)
def cached_scan() -> list[dict]:
    return tools.scan_anomalies(load_data())["anomalies"]


try:
    data = load_data()
except FileNotFoundError:
    st.error("Data files not found in the `data/` folder. From the project root run "
             "`python scripts/generate_data.py`, then refresh this page.")
    st.stop()
graph_module, llm_graph, rules_graph, engine_status = get_engine()
MODEL_LABEL = model_description() if llm_graph is not None else None

ss = st.session_state
ss.setdefault("page", PAGES[0])
ss.setdefault("ai_count", 0)
ss.setdefault("pending", None)
ss.setdefault("last_result", None)
ss.setdefault("decisions", [])

LAST_END = cfg.LAST_WEEK_START + timedelta(days=6)
WEEK_LABEL = f"{cfg.LAST_WEEK_START:%b %d} – {LAST_END:%b %d, %Y}"


def start_agent() -> None:
    ss.page = "Operations Agent"
    ss.agent_autorun = True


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
    st.markdown(f"**Last week:** {WEEK_LABEL}")
    st.markdown(f"**Engine:** {engine_status}")
    if MODEL_LABEL:
        st.caption(f"Model: {MODEL_LABEL}")
    st.toggle("Use AI model", key="use_llm", value=True, disabled=llm_graph is None,
              help="Turn off to use the rule-based pipeline (same tools and data, template answers). "
                   "Useful as a demo backup if the course model is slow.")
    st.markdown(f"**AI questions used:** {ss.ai_count} / {MAX_AI_QUESTIONS}")
    st.divider()
    st.caption("⚠️ 100% synthetic, fictional data for an educational demo. "
               "Operations analytics only. No clinical advice.")


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------
def hero(title: str, subtitle: str) -> None:
    engine_chip = "AI agent on" if (llm_graph is not None and ss.get("use_llm", True)) else "Rule-based mode"
    st.markdown(
        f"""<div class="hero"><div class="hero-title">{title}</div>
        <div class="hero-sub">{subtitle}</div>
        <div class="chips"><span class="chip">Week of {WEEK_LABEL}</span>
        <span class="chip">3 sites · 2 departments · 13 weeks</span>
        <span class="chip">{engine_chip}</span>
        <span class="chip warn">Synthetic data</span></div></div>""",
        unsafe_allow_html=True,
    )


def _seg_label(site, dept) -> str:
    return f"{site or 'All sites'} / {dept or 'All departments'}"


def _money(x: float) -> str:
    return f"-${abs(round(x)):,}" if x < 0 else f"${round(x):,}"


def md_safe(text: str) -> str:
    """Escape '$' so Streamlit does not render text between two dollar signs as LaTeX math."""
    return text.replace("$", "\\$")


def _fmt_change(a: dict) -> str:
    unit = a["unit"]
    if unit == "%":
        return f"{a['prior_week']}% → {a['last_week']}%"
    return f"{a['prior_week']} → {a['last_week']} {unit}"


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


def heatmap(metric: str):
    """Site x department grid colored by how much worse/better last week was."""
    kind = cfg.KPI_DEFINITIONS[metric]["kind"]
    bad = tools.BAD_DIRECTION[metric]
    rows = []
    for s in cfg.SITES:
        for d in cfg.DEPARTMENTS:
            c = kpis.compute_kpis(data, cfg.LAST_WEEK_START, s, d)[metric]
            p = kpis.compute_kpis(data, cfg.PRIOR_WEEK_START, s, d)[metric]
            if kind == "rate":
                change = 100 * (c - p)
                label = f"{100 * c:.1f}%\n({change:+.1f} pp)"
                score = bad * change / (100 * cfg.THRESHOLDS["rate_pp"])
            else:
                change = 100 * (c - p) / p if p else 0.0
                value = f"{c:,.0f}" if kind == "count" else f"{c:.1f} d"
                label = f"{value}\n({change:+.1f}%)"
                score = bad * change / (100 * cfg.THRESHOLDS["relative"])
            rows.append({"Site": s, "Department": d, "label": label, "score": max(-3.0, min(3.0, score)),
                         "status": "Worse" if score >= 1 else ("Better" if score <= -1 else "Normal")})
    df = pd.DataFrame(rows)
    base = alt.Chart(df).encode(
        x=alt.X("Department:N", title=None, axis=alt.Axis(labelFontSize=13, labelAngle=0, orient="top")),
        y=alt.Y("Site:N", title=None, axis=alt.Axis(labelFontSize=13)),
    )
    rect = base.mark_rect(cornerRadius=8, stroke="white", strokeWidth=4).encode(
        color=alt.Color("score:Q", legend=None,
                        scale=alt.Scale(domain=[-3, 0, 3], range=[GREEN, "#F8FAFC", RED], interpolate="rgb")),
        tooltip=["Site", "Department", "status"],
    )
    text = base.mark_text(fontSize=14, fontWeight="bold", lineBreak="\n", color="#0F172A").encode(text="label:N")
    return (rect + text).properties(height=260)


def trend_chart(metric: str, site, dept):
    """Weekly line with the normal range (baseline mean ± 2 SD) and last week highlighted."""
    kind = cfg.KPI_DEFINITIONS[metric]["kind"]
    weekly = kpis.weekly_kpis(data, site, dept)
    values = weekly[metric] * (100 if kind == "rate" else 1)
    df = pd.DataFrame({"Week": pd.to_datetime(weekly["week_start"]), "Value": values.round(2)})
    base_vals = df["Value"].iloc[: cfg.BASELINE_WEEKS]
    mean, sd = float(base_vals.mean()), float(base_vals.std() or 0)
    band = pd.DataFrame({"Week": [df["Week"].min(), df["Week"].max()],
                         "lo": [mean - 2 * sd] * 2, "hi": [mean + 2 * sd] * 2})
    unit = " (%)" if kind == "rate" else (" (days)" if kind == "days" else "")
    title = cfg.KPI_DEFINITIONS[metric]["label"].replace(" (days)", "") + unit
    area = alt.Chart(band).mark_area(opacity=0.14, color=TEAL).encode(x="Week:T", y="lo:Q", y2="hi:Q")
    line = alt.Chart(df).mark_line(point=True, color=TEAL, strokeWidth=2.5).encode(
        x=alt.X("Week:T", title=None, axis=alt.Axis(format="%b %d")),
        y=alt.Y("Value:Q", title=title, scale=alt.Scale(zero=False)),
        tooltip=[alt.Tooltip("Week:T", format="%b %d"), "Value:Q"],
    )
    last = alt.Chart(df.tail(1)).mark_point(size=220, color=RED, filled=True).encode(x="Week:T", y="Value:Q")
    return (area + line + last).properties(height=300)


def readable_weekly(site, dept) -> pd.DataFrame:
    w = kpis.weekly_kpis(data, site, dept)
    return pd.DataFrame({
        "Week of": pd.to_datetime(w["week_start"]).dt.strftime("%b %d"),
        "Completed visits": w["completed_visits"],
        "No-show rate": (100 * w["no_show_rate"]).round(1).astype(str) + "%",
        "Slot utilization": (100 * w["slot_utilization"]).round(1).astype(str) + "%",
        "New-patient lead time (days)": w["new_patient_lead_time"].round(1),
        "Available slots": w["available_slots"],
        "New-patient slots": w["new_patient_slots"],
        "No-shows": w["no_shows"],
        "Cancelled": w["cancelled"],
    })


# ---------------------------------------------------------------------------
# Page: Dashboard
# ---------------------------------------------------------------------------
def page_dashboard() -> None:
    hero("ClinicOps Decision Agent",
         "Find what changed, understand why, and decide what to do first, for a fictional "
         "tech-enabled outpatient network.")
    cta1, cta2 = st.columns([1.3, 2.7])
    cta1.button("🤖 Run the Operations Agent", type="primary", width="stretch", on_click=start_agent)
    cta2.caption("The agent reviews last week on its own: it scans the network, investigates flagged clinics, "
                 "simulates options and ranks what to fix first.")

    f1, f2 = st.columns(2)
    site = f1.selectbox("Site", ["All sites"] + cfg.SITES)
    dept = f2.selectbox("Department", ["All departments"] + cfg.DEPARTMENTS)
    site = None if site == "All sites" else site
    dept = None if dept == "All departments" else dept
    kpi_cards(site, dept)

    left, right = st.columns([1.05, 1])
    with left:
        st.subheader("Where things changed")
        metric_hm = st.selectbox("KPI for the map", list(cfg.KPI_DEFINITIONS),
                                 format_func=lambda k: cfg.KPI_DEFINITIONS[k]["label"], key="hm_metric")
        st.altair_chart(heatmap(metric_hm))
        st.caption("Last week vs prior week. Red = worse, green = better; color saturates at 3× the "
                   "'meaningful change' threshold.")
    with right:
        st.subheader("Flagged this week")
        scan = cached_scan()
        if not scan:
            st.success("No meaningful negative changes last week.")
        grouped: dict[tuple, list] = {}
        for a in scan:
            grouped.setdefault((a["site"], a["department"]), []).append(a)
        for (s, d), items in grouped.items():
            sev = max(a["severity"] for a in items)
            level, color = ("HIGH", RED) if sev >= 1 else (("MEDIUM", AMBER) if sev >= 0.3 else ("LOW", SLATE))
            with st.container(border=True):
                details = "<br>".join(f"{a['kpi_label']}: <b>{_fmt_change(a)}</b>" for a in items)
                st.markdown(
                    f"<span class='sev' style='background:{color}'>{level}</span>"
                    f"<span class='seg-title'>{s} / {d}</span><div class='kpi-change'>{details}</div>",
                    unsafe_allow_html=True,
                )
                b1, b2 = st.columns(2)
                b1.button("Investigate", key=f"inv-{s}-{d}", on_click=go_analyze, width="stretch",
                          args=(f"Investigate {s} {d}: what changed last week and why?", "investigate", s, d))
                b2.button("Recommend actions", key=f"dec-{s}-{d}", type="primary", on_click=go_analyze,
                          width="stretch", args=(f"Recommend operational actions for {s} {d}.", "decide", s, d))
        st.caption("Rule-based scan: meaningful week-over-week changes in the unfavorable direction, "
                   "ranked by size of change vs the baseline (weeks 1–10).")

    st.subheader("Weekly trend")
    metric = st.selectbox("KPI", list(cfg.KPI_DEFINITIONS),
                          format_func=lambda k: cfg.KPI_DEFINITIONS[k]["label"], key="trend_metric")
    st.altair_chart(trend_chart(metric, site, dept))
    st.caption(f"{_seg_label(site, dept)} · shaded band = normal range (baseline mean ± 2 SD, weeks 1–10) · "
               "red dot = last week")
    with st.expander("Weekly KPI table"):
        st.dataframe(readable_weekly(site, dept), hide_index=True, width="stretch")



# ---------------------------------------------------------------------------
# Page: Operations Agent (Stage 2)
# ---------------------------------------------------------------------------
STEP_ICONS = {"goal": "🎯", "agent": "🧠", "tool": "🔧", "reflect": "🪞", "finalize": "🧩", "compose": "📝",
              "validate": "🔎"}


def step_line(t: dict) -> str:
    icon = STEP_ICONS.get(t.get("step"), "•")
    if t.get("step") == "tool":
        args = ", ".join(f"{k}={v}" for k, v in (t.get("args") or {}).items())
        who = " · *auto-completed*" if t.get("auto") else ""
        return md_safe(f"{icon} `{t['tool']}({args})` → **{t.get('evidence_id') or 'error'}** {t['summary']}{who}")
    if t.get("step") == "goal":
        return md_safe(f"{icon} **Goal received:** {t['detail']}")
    if t.get("step") == "agent":
        return md_safe(f"{icon} **Agent:** {t['detail']}")
    if t.get("step") == "reflect":
        return md_safe(f"{icon} **Self-check:** {t['detail']}")
    if t.get("step") == "validate":
        return f"{icon} **Evidence check:** " + ("passed" if t["detail"] == "passed" else "warnings")
    return md_safe(f"{icon} **{t['step'].title()}:** {t.get('detail', '')}")


def review_loop_dot(res: dict) -> str:
    agent_calls = res.get("tool_calls_made", 0)
    auto = sum(1 for t in res.get("trace", []) if t.get("auto"))
    used_llm = res.get("path", "") != "fallback"
    on = f'fillcolor="{TEAL}", fontcolor="white", color="{TEAL}"'
    off = 'fillcolor="#F1F5F9", fontcolor="#94A3B8", color="#E2E8F0"'
    return "\n".join([
        'digraph G { rankdir=LR; bgcolor="transparent"; nodesep=0.3;',
        'node [shape=box, style="rounded,filled", fontname="Helvetica", fontsize=10, margin="0.18,0.08"];',
        f'goal [label="Manager goal", {on}];',
        f'agent [label="Agent (LLM)\\nplans next step", {on if used_llm else off}];',
        f'tools [label="11 analytics tools\\n{agent_calls} calls by agent", {on if used_llm else off}];',
        f'chk [label="Self-check\\nfind gaps", {on if res.get("reflections") else off}];',
        f'fin [label="Finalize\\n{auto} steps auto-completed", {on}];',
        f'comp [label="Compose brief", {on}]; val [label="Validate\\nnumbers + evidence IDs", {on}];',
        'goal -> agent; agent -> tools [label=" call", fontsize=9]; tools -> agent [label=" result", fontsize=9];',
        'agent -> chk [label=" DONE", fontsize=9]; chk -> agent [label=" gaps", fontsize=9];',
        'chk -> fin [label=" complete", fontsize=9]; fin -> comp -> val;}',
    ])


def priority_matrix(rows: list[dict]):
    df = pd.DataFrame([{"Segment": r["segment"], "Urgency (0-5)": r["urgency_score"],
                        "Revenue at risk ($/wk)": r["revenue_at_risk_per_week"], "Priority": r["priority_score"],
                        "Rank": f"#{r['rank']}"} for r in rows])
    y_max = max(1, float(df["Revenue at risk ($/wk)"].max())) * 1.3
    base = alt.Chart(df).encode(
        x=alt.X("Urgency (0-5):Q", scale=alt.Scale(domain=[-0.5, 6.5]), axis=alt.Axis(values=[0, 1, 2, 3, 4, 5])),
        y=alt.Y("Revenue at risk ($/wk):Q", scale=alt.Scale(domain=[-0.08 * y_max, y_max])),
    )
    pts = base.mark_circle(opacity=0.85, color=TEAL).encode(
        size=alt.Size("Priority:Q", scale=alt.Scale(range=[300, 1800]), legend=None),
        tooltip=["Segment", "Urgency (0-5)", "Revenue at risk ($/wk)", "Priority"])
    labels = base.mark_text(dy=-26, fontSize=12, fontWeight="bold").encode(text="Segment:N")
    return (pts + labels).properties(height=300)


def run_agent_live(goal: str) -> dict:
    G, llm_graph, rules_graph = get_review_engine()
    use_llm = bool(ss.get("use_llm", True)) and llm_graph is not None
    key = (goal.strip(), use_llm)
    cache = review_cache()
    if key in cache:
        st.toast("Replayed a finished run (cached).")
        return cache[key]
    shown = 0
    with st.status("Agent is working on the goal…", expanded=True) as status:
        if G is None:
            result = review.run_review_deterministic(data, goal)
            for t in result["trace"]:
                st.markdown(step_line(t))
        else:
            graph = llm_graph if use_llm else rules_graph
            result = None
            for _, state in G.stream_review(graph, goal):
                for t in state["trace"][shown:]:
                    st.markdown(step_line(t))
                shown = len(state["trace"])
                result = state
            result = dict(result)
            result.pop("messages", None)
        status.update(label="Review complete", state="complete", expanded=False)
    result["engine"] = "LLM agent" if use_llm else "Rule-based"
    result["asked_at"] = datetime.now().strftime("%Y-%m-%d %H:%M")
    cache[key] = result
    return result


def page_agent() -> None:
    hero("Operations Agent",
         "Give the agent a goal. It plans its own steps, calls analytics tools, simulates options and ranks "
         "what to fix first. Python computes every number; you make the decision.")
    goal = st.text_area("Goal for the agent", value=review.DEFAULT_GOAL, height=80)
    b1, b2 = st.columns([1, 3])
    clicked = b1.button("Run the agent", type="primary", width="stretch")
    b2.caption("Try other goals, e.g. *Find the clinic where patients are waiting longest and how to fix it.* "
               + ("" if llm_graph is not None else "Rule-based mode: steps run automatically without the AI model."))
    if clicked or ss.pop("agent_autorun", False):
        if ss.ai_count >= MAX_AI_QUESTIONS:
            st.warning(f"Session limit of {MAX_AI_QUESTIONS} AI requests reached. Refresh the page to start over.")
        else:
            ss.ai_count += 1
            ss.review_result = run_agent_live(goal)

    res = ss.get("review_result")
    if not res:
        st.info("Press **Run the agent** to watch it work step by step.")
        return

    auto = sum(1 for t in res["trace"] if t.get("auto"))
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Tool calls by the agent", res.get("tool_calls_made", 0), border=True)
    m2.metric("Steps auto-completed", auto, border=True)
    m3.metric("Evidence items", len(res["evidence"]), border=True)
    m4.metric("Evidence check", "Passed" if res["validation"]["passed"] else "Warnings", border=True)
    st.caption(f"Engine: {res.get('engine')} · evidence path: `{res.get('path')}` · written by: "
               f"`{res.get('answer_source')}`" + (f" · LLM note: {res['llm_error']}" if res.get("llm_error") else ""))

    rows = res["ranking"]["ranking"]
    st.subheader("What to fix first")
    left, right = st.columns([1.25, 1])
    with left:
        for r in rows:
            with st.container(border=True):
                st.markdown(f"<span class='sev' style='background:{TEAL}'>#{r['rank']}</span>"
                            f"<span class='seg-title'>{r['segment']}</span> · {r['driver']}",
                            unsafe_allow_html=True)
                st.progress(min(1.0, r["priority_score"] / 10),
                            text=f"Priority {r['priority_score']}/10 = urgency {r['urgency_score']} + impact {r['impact_score']}")
                lines = []
                if r["revenue_at_risk_per_week"]:
                    lines.append(f"Revenue at risk: **{_money(r['revenue_at_risk_per_week'])}/wk** (illustrative)")
                bn, bo = r["best_net_option"], r["best_operational_option"]
                if bo and "access" in r["driver"].lower():
                    lines.append(f"Largest access gain: **{bo['option']}** → lead time {bo['lead_time_after_days']} days")
                if bn:
                    lines.append(f"Best net impact: **{bn['option']}** ({_money(bn['net_impact_per_week'])}/wk)")
                if bo and "access" not in r["driver"].lower() and bn and bo["option"] != bn["option"]:
                    lines.append(f"Most visits recovered: **{bo['option']}** ({bo['visits_recovered']:+})")
                st.markdown(md_safe("  \n".join(lines)))
    with right:
        st.altair_chart(priority_matrix(rows))
        st.caption("Priority matrix: right = more urgent (bigger change vs baseline); up = more weekly revenue "
                   "at risk (illustrative). Bubble size = priority score.")

    st.subheader("How the agent loop ran")
    st.graphviz_chart(review_loop_dot(res))
    st.caption("Teal = parts that ran in this review. In rule-based mode the LLM boxes stay grey and every step "
               "is auto-completed by Python.")

    st.subheader("Agent brief")
    with st.container(border=True):
        st.markdown(md_safe(res["answer"]))

    with st.container(border=True):
        st.markdown("**Manager decision** (human-in-the-loop): the agent recommends, you decide.")
        choices = [f"{r['segment']}: {(r['best_net_option'] or r['best_operational_option'] or {}).get('option', 'review further')}"
                   for r in rows] + ["Defer / need more information"]
        rid = res.get("asked_at", "")
        choice = st.radio("Approve the first action", choices, key=f"agent_choice-{rid}")
        note = st.text_input("Note (owner, timing, follow-up)", key=f"agent_note-{rid}")
        if st.button("Record decision", key=f"agent_record-{rid}"):
            seg, _, opt = choice.partition(": ")
            ss.decisions.append({"time": datetime.now().strftime("%Y-%m-%d %H:%M"), "segment": seg,
                                 "option": opt or choice, "note": note})
            st.success("Decision recorded. It appears in the Weekly Review.")

    with st.expander(f"Agent execution trace ({len(res['trace'])} steps)"):
        for t in res["trace"]:
            st.markdown(step_line(t))
    with st.expander(f"Interaction log ({len(res['interactions'])} events: user↔agent, agent↔tool)"):
        st.dataframe(pd.DataFrame(res["interactions"]), hide_index=True, width="stretch")
        st.download_button("Download interaction log (JSON)",
                           json.dumps(res["interactions"], indent=2, default=str),
                           file_name="clinicops_agent_interactions.json", mime="application/json")
    with st.expander(f"Evidence ({len(res['evidence'])} tool outputs)"):
        for item in res["evidence"]:
            st.markdown(md_safe(f"**[{item['evidence_id']}] {item['tool']}** · args: `{item.get('args')}`"))
            st.json({k: v for k, v in item.items() if k not in ("evidence_id", "tool", "args")}, expanded=False)

# ---------------------------------------------------------------------------
# Page: AI Operations Analyst
# ---------------------------------------------------------------------------
GRAPH_NODES = {
    "route": "Route\\n(rules + guardrail)", "refuse": "Refuse\\n(guardrail)", "clarify": "Clarify",
    "lookup": "Lookup\\n(KPI tools)", "triage": "Triage\\n(anomaly scan)",
    "agent": "Agent\\n(LLM selects tools)", "tools": "Tools\\n(Python analytics)",
    "ensure_evidence": "Ensure evidence\\n(fallback if needed)", "decide_plan": "Diagnose → simulate\\n(Python)",
    "compose": "Compose brief", "validate": "Validate\\nnumbers + evidence IDs",
}
GRAPH_EDGES = [("route", "refuse"), ("route", "clarify"), ("route", "lookup"), ("route", "triage"),
               ("route", "agent"), ("route", "decide_plan"), ("agent", "tools"), ("tools", "agent"),
               ("agent", "ensure_evidence"), ("ensure_evidence", "compose"), ("decide_plan", "compose"),
               ("lookup", "validate"), ("triage", "validate"), ("compose", "validate"), ("validate", "compose")]


def workflow_dot(trace: list[dict]) -> str:
    """Graphviz source of the LangGraph workflow with this run's path highlighted."""
    mapping = {"plan_and_simulate": "decide_plan"}
    path = [mapping.get(t["step"], t["step"]) for t in trace if mapping.get(t["step"], t["step"]) in GRAPH_NODES]
    visited, taken = set(path), set(zip(path, path[1:]))
    lines = ['digraph G {', 'rankdir=LR; bgcolor="transparent"; nodesep=0.25; ranksep=0.45;',
             'node [shape=box, style="rounded,filled", fontname="Helvetica", fontsize=10, margin="0.15,0.06"];',
             'edge [arrowsize=0.6];']
    for node, label in GRAPH_NODES.items():
        if node in visited:
            lines.append(f'{node} [label="{label}", fillcolor="{TEAL}", fontcolor="white", color="{TEAL}"];')
        else:
            lines.append(f'{node} [label="{label}", fillcolor="#F1F5F9", fontcolor="#94A3B8", color="#E2E8F0"];')
    for a, b in GRAPH_EDGES:
        extra = ', constraint=false, label="retry", fontsize=9, fontcolor="#94A3B8"' if (a, b) == ("validate", "compose") else ""
        if (a, b) in taken:
            lines.append(f'{a} -> {b} [color="{TEAL}", penwidth=2.4{extra}];')
        else:
            lines.append(f'{a} -> {b} [color="#CBD5E1", style=dashed{extra}];')
    lines.append("}")
    return "\n".join(lines)


def brief_markdown(result: dict) -> str:
    v = result.get("validation") or {}
    seg = _seg_label(result.get("site"), result.get("department"))
    lines = [
        "# ClinicOps Decision Brief",
        f"_Generated {result.get('asked_at', '')} · synthetic data · educational demo_",
        "",
        f"**Question:** {result['question']}",
        f"**Segment:** {seg}",
        f"**Route:** {result.get('intent')} · **Answer source:** {result.get('answer_source')} · "
        f"**Engine:** {result.get('engine', '')}",
        "",
        result.get("answer", ""),
        "",
        f"**Evidence check:** {'passed' if v.get('passed') else 'see warnings'} "
        f"({v.get('checked_numbers', 0)} numbers checked)",
    ]
    for d in ss.decisions:
        if d["segment"] == seg:
            lines.append(f"\n**Manager decision ({d['time']}):** {d['option']}. Note: {d['note'] or '-'}")
    lines.append("\n## Evidence appendix\n```json\n"
                 + json.dumps(result.get("evidence", []), indent=2, default=str) + "\n```")
    return "\n".join(lines)


def options_chart(plan: dict):
    primary = plan["primary_driver"]["driver"]
    rows = []
    for o in plan["options"]:
        if primary == "new_patient_access":
            effect, axis = -o["impact"]["lead_time_change_days"], "Lead-time reduction (days)"
        else:
            effect, axis = o["impact"]["visits_recovered"], "Visits recovered per week"
        rows.append({"Option": o["option"], "Effect": effect, "NetUSD": o["financials"]["net_impact_per_week"]})
    df = pd.DataFrame(rows)
    effect = alt.Chart(df).mark_bar(cornerRadiusEnd=4, color=TEAL).encode(
        x=alt.X("Effect:Q", title=axis), y=alt.Y("Option:N", sort="-x", title=None),
        tooltip=["Option", "Effect"],
    ).properties(height=150, title="Projected operational effect")
    money = alt.Chart(df).mark_bar(cornerRadiusEnd=4).encode(
        x=alt.X("NetUSD:Q", title="Net impact per week ($, illustrative)"),
        y=alt.Y("Option:N", sort="-x", title=None),
        color=alt.condition("datum.NetUSD >= 0", alt.value(TEAL), alt.value(RED)),
        tooltip=["Option", alt.Tooltip("NetUSD:Q", title="Net $/week", format=",.0f")],
    ).properties(height=150, title="Estimated net impact (illustrative $)")
    return effect, money


def page_analyst() -> None:
    hero("AI Operations Analyst",
         "Ask a question or use a Dashboard button. Python tools compute every number; the AI chooses "
         "tools and explains the evidence; you make the decision.")

    st.markdown("<div class='section-label'>Try an example</div>", unsafe_allow_html=True)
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
    main, side = st.columns([2.1, 1])
    with main:
        st.markdown(md_safe(f"**Question:** {res['question']}"))
        with st.container(border=True):
            st.markdown(md_safe(res.get("answer", "")))
    with side:
        st.markdown("<div class='section-label'>At a glance</div>", unsafe_allow_html=True)
        with st.container(border=True):
            st.markdown(f"**Route:** `{res.get('intent')}`  \n**Segment:** {seg}  \n"
                        f"**Engine:** {res.get('engine', '')}  \n**Evidence path:** `{res.get('path', '-')}`  \n"
                        f"**Written by:** `{res.get('answer_source', '-')}`  \n"
                        f"**Tool outputs:** {len(res.get('evidence', []))}")
        v = res.get("validation")
        if v:
            if v["passed"]:
                st.success(f"Evidence check passed: {v['checked_numbers']} numbers traced to tool outputs.")
            else:
                st.warning("Evidence check warnings: "
                           f"unsupported numbers {v['unsupported_numbers'] or 'none'}; "
                           f"unknown evidence IDs {v['unknown_evidence_ids'] or 'none'}; "
                           f"citations present: {v['has_citations']}.")
        if res.get("route_note"):
            st.caption(res["route_note"])
        if res.get("llm_error"):
            st.caption(f"LLM note: {res['llm_error']}")
        st.download_button("Download brief (.md)", brief_markdown(res),
                           file_name=f"clinicops_brief_{(res.get('site') or 'network').replace(' ', '')}.md",
                           mime="text/markdown")

    plan = res.get("plan")
    if res.get("intent") == "decide" and plan and plan.get("options"):
        st.subheader("Options compared (simulated in Python)")
        c1, c2 = st.columns(2)
        effect_chart, money_chart = options_chart(plan)
        c1.altair_chart(effect_chart)
        c2.altair_chart(money_chart)
        rows = [{
            "Option": o["option"],
            "Completed visits (proj.)": o["projected"]["completed_visits"],
            "Visits recovered": o["impact"]["visits_recovered"],
            "New-pt lead time (proj., days)": o["projected"]["new_patient_lead_time_days"],
            "Revenue recovered": _money(o["financials"]["revenue_recovered_per_week"]),
            "Direct cost": _money(o["financials"]["direct_cost_per_week"]),
            "Net impact / week": _money(o["financials"]["net_impact_per_week"]),
            "Trade-off": o["cost_note"],
            "Evidence": o["evidence_id"],
        } for o in plan["options"]]
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
        st.caption(cfg.FINANCE["label"] + " Adjust them on the What-if Simulator page.")

        with st.container(border=True):
            st.markdown("**Manager decision** (human-in-the-loop): the AI recommends, you decide.")
            rid = f"{res.get('site')}-{res.get('department')}-{res.get('asked_at')}"  # fresh widgets per result
            choice = st.radio("Choose an option", [o["option"] for o in plan["options"]] + ["Defer / need more information"],
                              key=f"decision_choice-{rid}")
            note = st.text_input("Note (owner, timing, follow-up)", key=f"decision_note-{rid}")
            if st.button("Record decision", key=f"record-{rid}"):
                ss.decisions.append({"time": datetime.now().strftime("%Y-%m-%d %H:%M"), "segment": seg,
                                     "option": choice, "note": note})
                st.success("Decision recorded. It appears in the downloadable brief and the Weekly Review.")

    with st.expander("How the agent worked on this question", expanded=True):
        st.graphviz_chart(workflow_dot(res.get("trace", [])))
        st.caption("Teal = steps this run actually executed. Dashed = paths not taken.")
    with st.expander(f"Evidence ({len(res.get('evidence', []))} tool outputs)"):
        for item in res.get("evidence", []):
            st.markdown(f"**[{item['evidence_id']}] {item['tool']}** · args: `{item.get('args')}`")
            st.json({k: v for k, v in item.items() if k not in ("evidence_id", "tool", "args", "inputs")}, expanded=False)
    with st.expander("Agent trace (step log)"):
        st.dataframe(pd.DataFrame([{"step": t["step"], "detail": str(t["detail"])} for t in res.get("trace", [])]),
                     hide_index=True, width="stretch")


# ---------------------------------------------------------------------------
# Page: What-if Simulator
# ---------------------------------------------------------------------------
def page_simulator() -> None:
    hero("What-if Simulator",
         "Deterministic planning estimate (no AI): what would last week have looked like with these levers?")

    c1, c2 = st.columns(2)
    site = c1.selectbox("Site", cfg.SITES, index=1)
    dept = c2.selectbox("Department", cfg.DEPARTMENTS, index=0)
    cur = kpis.compute_kpis(data, cfg.LAST_WEEK_START, site, dept)
    state = simulator.state_from_kpis(cur, tools.baseline_kpis(data, site, dept))

    st.markdown("<div class='section-label'>Levers</div>", unsafe_allow_html=True)
    l1, l2, l3 = st.columns(3)
    add_slots = l1.slider("Extra provider slots / week", 0, 120, 0, step=simulator.SLOTS_PER_SESSION,
                          help=f"{simulator.SLOTS_PER_SESSION} slots = one half-day session")
    add_new = l1.slider("Extra new-patient slots / week", 0, 48, 0, step=simulator.SLOTS_PER_SESSION)
    max_shift = max(0, state.available_slots - state.new_patient_slots)
    shift = l2.slider("Convert return slots → new-patient slots", 0, min(max_shift, 90), 0, step=5)
    current_ns = round(100 * state.no_show_rate * 2) / 2
    ns = l2.slider("No-show rate after intervention (%)", 0.0, 40.0, float(current_ns), step=0.5)
    overbook = l3.slider("Overbooking (% of capacity)", 0, 20, 0)
    staff_hours = l3.slider("Extra staff hours / week", 0, 40, 0)

    fin = cfg.FINANCE
    with st.expander("Financial assumptions (illustrative, adjustable)"):
        f1, f2, f3 = st.columns(3)
        rpv = f1.number_input("Revenue per completed visit ($)", 50, 600,
                              int(fin["revenue_per_visit"].get(dept, fin["default_revenue_per_visit"])), step=5)
        session_cost = f2.number_input("Cost per provider session ($)", 200, 5000, int(fin["provider_session_cost"]), step=50)
        hour_cost = f3.number_input("Cost per staff hour ($)", 10, 200, int(fin["staff_hour_cost"]), step=1)
        st.caption(fin["label"])

    sim = simulator.simulate(
        state, add_slots=add_slots, add_new_slots=add_new, shift_to_new=shift,
        no_show_target=None if ns == current_ns else ns / 100, overbook_pct=overbook / 100,
        staff_hours=staff_hours, revenue_per_visit=rpv, provider_session_cost=session_cost,
        staff_hour_cost=hour_cost,
    )
    cur_d, proj, money = sim["current"], sim["projected"], sim["financials"]
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Completed visits", proj["completed_visits"], f"{proj['completed_visits'] - cur_d['completed_visits']:+}", border=True)
    m2.metric("No-show rate", f"{proj['no_show_rate_pct']}%",
              f"{proj['no_show_rate_pct'] - cur_d['no_show_rate_pct']:+.1f} pp", delta_color="inverse", border=True)
    m3.metric("Slot utilization", f"{proj['slot_utilization_pct']}%",
              f"{(proj['slot_utilization_pct'] or 0) - (cur_d['slot_utilization_pct'] or 0):+.1f} pp", border=True)
    m4.metric("New-patient lead time", f"{proj['new_patient_lead_time_days']} days",
              f"{proj['new_patient_lead_time_days'] - cur_d['new_patient_lead_time_days']:+.1f} days",
              delta_color="inverse", border=True)

    g1, g2 = st.columns(2)
    comp = pd.DataFrame([
        {"Scenario": "Last week (actual)", "Metric": "Completed visits", "Value": cur_d["completed_visits"]},
        {"Scenario": "With levers", "Metric": "Completed visits", "Value": proj["completed_visits"]},
        {"Scenario": "Last week (actual)", "Metric": "New-patient lead time (days)", "Value": cur_d["new_patient_lead_time_days"]},
        {"Scenario": "With levers", "Metric": "New-patient lead time (days)", "Value": proj["new_patient_lead_time_days"]},
    ])
    for col, metric in ((g1, "Completed visits"), (g2, "New-patient lead time (days)")):
        chart = alt.Chart(comp[comp["Metric"] == metric]).mark_bar(cornerRadiusEnd=4).encode(
            x=alt.X("Value:Q", title=metric), y=alt.Y("Scenario:N", title=None, sort=None),
            color=alt.Color("Scenario:N", legend=None,
                            scale=alt.Scale(domain=["Last week (actual)", "With levers"], range=["#94A3B8", TEAL])),
            tooltip=["Scenario", "Value"],
        ).properties(height=130)
        col.altair_chart(chart)

    d1, d2, d3 = st.columns(3)
    d1.metric("Revenue recovered / week", _money(money["revenue_recovered_per_week"]), border=True)
    d2.metric("Direct cost / week", _money(money["direct_cost_per_week"]), border=True)
    d3.metric("Net impact / week", _money(money["net_impact_per_week"]), border=True)

    i = sim["impact"]
    st.markdown(f"**Trade-offs:** {i['extra_provider_sessions']} extra provider sessions · "
                f"{i['return_visit_slots_lost']} return-visit slots converted · "
                f"expected overflow {i['expected_overflow_patients']} patients")
    with st.expander("Assumptions"):
        for a in sim["assumptions"]:
            st.markdown(md_safe(f"- {a}"))


# ---------------------------------------------------------------------------
# Page: Weekly Review
# ---------------------------------------------------------------------------
def preview_markdown(md: str) -> str:
    """In-page preview: drop the H1 title (the hero already shows it) and shrink headings."""
    out = []
    for line in md.splitlines():
        if line.startswith("# "):
            continue
        if line.startswith("### "):
            line = "##### " + line[4:]
        elif line.startswith("## "):
            line = "#### " + line[3:]
        out.append(line)
    return "\n".join(out)


def page_weekly_review() -> None:
    hero("Weekly Operations Review",
         "A one-page, network-wide summary for the weekly ops meeting: what changed, likely drivers, "
         "simulated options and recorded decisions.")
    review = report.build_weekly_review(data, ss.decisions)
    d1, d2, _ = st.columns([1, 1, 2])
    d1.download_button("Download (HTML, print to PDF)", report.render_html(review),
                       file_name="clinicops_weekly_review.html", mime="text/html", type="primary")
    d2.download_button("Download (Markdown)", report.render_markdown(review),
                       file_name="clinicops_weekly_review.md", mime="text/markdown")
    st.caption("Built deterministically from the anomaly scan, rule-based diagnosis and simulator, so it is "
               "instant and reproducible. Decisions recorded on the AI Analyst page are included.")
    with st.container(border=True):
        st.markdown(md_safe(preview_markdown(report.render_markdown(review))))


# ---------------------------------------------------------------------------
# Page: About
# ---------------------------------------------------------------------------
def page_about() -> None:
    hero("About & Method",
         "How ClinicOps Decision Agent works, what it measures, and how it was evaluated.")
    st.subheader("Business problem")
    st.markdown(
        "Outpatient operations managers must answer three questions every week: **what changed, why, and "
        "what should we do first?** Network totals hide clinic-level problems, and capacity loss, no-shows "
        "and access bottlenecks look alike on a dashboard but need different fixes."
    )
    st.subheader("Architecture")
    st.graphviz_chart(workflow_dot([{"step": s} for s in ("route", "agent", "tools", "agent", "ensure_evidence",
                                                          "compose", "validate")]))
    st.caption("Highlighted: the investigate path. Decide uses diagnose → simulate (Python) → compose → validate.")
    st.markdown(
        "- **Python computes, the LLM explains.** KPIs, comparisons and simulations are computed in code; "
        "a validator checks that every number in an answer appears in a tool output.\n"
        "- **Tested before trusted.** Smoke tests showed the course model is reliable at tool calling but "
        "not at intent classification, so routing uses UI actions and rules.\n"
        "- **Clinical guardrail** before any LLM call.\n"
        "- **Graceful degradation:** without a model, the same graph runs with template answers.\n"
        "- **Human-in-the-loop:** the manager records the final decision."
    )
    st.subheader("KPI definitions")
    st.dataframe(pd.DataFrame([{"KPI": v["label"], "Definition": v["definition"]}
                               for v in cfg.KPI_DEFINITIONS.values()]), hide_index=True, width="stretch")
    st.caption("Meaningful change: counts/days ≥ 10% relative; rates ≥ 3 percentage points. "
               + cfg.FINANCE["label"])

    st.subheader("System status")
    st.markdown(f"- **Engine:** {engine_status}\n- **Model:** {MODEL_LABEL or 'not connected (rule-based mode)'}\n"
                f"- **Framework:** LangGraph + LangChain · Streamlit")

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
    st.caption("All data is synthetic. Results describe performance on planted test scenarios, not real-world impact.")


{"Dashboard": page_dashboard, "Operations Agent": page_agent, "AI Operations Analyst": page_analyst, "What-if Simulator": page_simulator,
 "Weekly Review": page_weekly_review, "About & Method": page_about}[ss.page]()
