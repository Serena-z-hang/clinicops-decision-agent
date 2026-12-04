"""LangGraph workflow for ClinicOps Decision Agent.

Graph (see README for the diagram):

    START -> route --(conditional on intent)--> refuse | clarify | lookup | triage
                                             |-> agent <-> tools   (investigate: LLM ReAct loop)
                                             |      -> ensure_evidence -> compose
                                             |-> decide_plan -> compose   (plan-and-execute in Python)
    lookup/triage/compose -> validate --(retry once if an LLM draft fails)--> compose | END

Where the LLM is used (and only there):
  * agent:   chooses which analytical tools to call and with what arguments
  * compose: writes the brief from the evidence
Everything else (routing, KPIs, diagnosis, simulation, validation) is Python.

If the LLM is missing or errors, the graph still completes: ensure_evidence
runs a deterministic evidence pack and compose falls back to a template.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any, TypedDict

from dotenv import load_dotenv
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langgraph.graph import END, START, StateGraph

from src import brief, config as cfg, pipeline, tools
from src.tools import EvidenceStore

MAX_TOOL_CALLS = 6


class AgentState(TypedDict, total=False):
    question: str
    intent: Any
    site: Any
    department: Any
    metric: Any
    route_note: str
    evidence: list
    trace: list
    path: str
    llm_error: Any
    plan: Any
    answer: str
    answer_source: str
    validation: Any
    compose_attempts: int
    messages: list
    tool_calls_made: int
    goal: str
    reflections: int
    gaps: list
    interactions: list
    ranking: Any
    started_at: float
    finished_at: str


# ---------------------------------------------------------------------------
# Tool schemas exposed to the LLM (OpenAI function format, with enums so the
# model cannot invent site or department names)
# ---------------------------------------------------------------------------
def _spec(name: str, description: str, extra: dict | None = None) -> dict:
    props = {
        "site": {"type": "string", "enum": cfg.SITES},
        "department": {"type": "string", "enum": cfg.DEPARTMENTS},
    }
    props.update(extra or {})
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {"type": "object", "properties": props, "required": ["site", "department"]},
        },
    }


TOOL_SPECS = [
    _spec("compare_periods",
          "Compare the four KPIs of last week with the prior week (baseline='prior_week') or with the "
          "weeks 1-10 average (baseline='baseline_avg'). Flags meaningful changes.",
          {"baseline": {"type": "string", "enum": ["prior_week", "baseline_avg"]}}),
    _spec("capacity_check",
          "Provider capacity last week vs prior week: available slots, new-patient slots, provider absences."),
    _spec("no_show_breakdown", "No-show rate by day and by patient type, last week vs prior week."),
    _spec("new_patient_access",
          "Weekly trend of new-patient slots and new-patient lead time compared with the baseline.",
          {"weeks": {"type": "integer", "minimum": 2, "maximum": 13}}),
    _spec("event_lookup",
          "Operational events logged for the segment in the last 3 weeks. Events are associations, not proven causes."),
    _spec("get_kpi_summary", "The four KPIs and supporting counts for one week.",
          {"week": {"type": "string", "enum": ["last_week", "prior_week"]}}),
]


def make_llm():
    """Course-provided OpenAI-compatible model. Credentials come from the environment.

    Returns None (rule-based mode) when credentials are missing or when the
    environment variable CLINICOPS_DISABLE_LLM=1 is set (used by tests).
    """
    if os.getenv("CLINICOPS_DISABLE_LLM") == "1":
        return None
    from langchain_openai import ChatOpenAI

    load_dotenv(Path.home() / ".env", override=False)
    load_dotenv(override=False)
    if not (os.getenv("OPENAI_API_KEY") and os.getenv("OPENAI_BASE_URL")):
        return None
    return ChatOpenAI(
        model=os.getenv("CLINICOPS_MODEL", "simonbb"),
        temperature=0,
        timeout=60,
        max_retries=1,
        extra_body={"chat_template_kwargs": {"enable_thinking": False}},
    )


def build_graph(data: dict, llm: Any = None):
    """Compile the graph. `llm=None` runs the same graph in rule-based mode."""
    llm_tools = llm.bind_tools(TOOL_SPECS) if llm is not None else None

    # --- LLM tool-calling loop (investigate) -------------------------------
    def agent(state: AgentState) -> dict:
        msgs = list(state.get("messages") or [])
        if not msgs:
            msgs = [
                SystemMessage(content=brief.AGENT_SYSTEM_PROMPT.format(
                    site=state["site"], department=state["department"],
                    last_week=cfg.LAST_WEEK_START.isoformat(),
                    question=state["question"], max_tools=MAX_TOOL_CALLS)),
                HumanMessage(content=state["question"] or "Investigate this segment."),
            ]
        if llm_tools is None:
            return {"messages": msgs, "llm_error": "LLM not configured (rule-based mode)",
                    "trace": pipeline._trace(state, "agent", "skipped: no LLM")}
        try:
            ai = llm_tools.invoke(msgs)
        except Exception as exc:  # keep the app alive on model/network errors
            err = f"{type(exc).__name__}: {exc}"[:200]
            return {"messages": msgs, "llm_error": err, "trace": pipeline._trace(state, "agent", f"error: {err}")}
        calls = [c["name"] for c in (getattr(ai, "tool_calls", None) or [])]
        return {"messages": msgs + [ai],
                "trace": pipeline._trace(state, "agent", f"tool calls: {calls}" if calls else "finished")}

    def agent_next(state: AgentState) -> str:
        msgs = state.get("messages") or []
        last = msgs[-1] if msgs else None
        if isinstance(last, AIMessage) and last.tool_calls and state.get("tool_calls_made", 0) < MAX_TOOL_CALLS:
            return "tools"
        return "ensure_evidence"

    def run_tools(state: AgentState) -> dict:
        store = EvidenceStore(state["evidence"])
        last = state["messages"][-1]
        made = state.get("tool_calls_made", 0)
        replies, names = [], []
        for call in last.tool_calls:
            if made >= MAX_TOOL_CALLS:
                result = {"error": "Tool call limit reached. Reply DONE."}
            else:
                result = tools.run_tool(call["name"], data, store, dict(call.get("args") or {}))
                made += 1
            names.append(f"{call['name']}({result.get('evidence_id', 'error')})")
            replies.append(ToolMessage(content=json.dumps(result, default=str)[:4000], tool_call_id=call["id"]))
        return {"messages": state["messages"] + replies, "evidence": store.as_list(),
                "tool_calls_made": made, "trace": pipeline._trace(state, "tools", names)}

    # --- assemble ------------------------------------------------------------
    g = StateGraph(AgentState)
    g.add_node("route", lambda s: pipeline.route_node(s, data))
    g.add_node("refuse", lambda s: pipeline.refuse_node(s, data))
    g.add_node("clarify", lambda s: pipeline.clarify_node(s, data))
    g.add_node("lookup", lambda s: pipeline.lookup_node(s, data))
    g.add_node("triage", lambda s: pipeline.triage_node(s, data))
    g.add_node("agent", agent)
    g.add_node("tools", run_tools)
    g.add_node("ensure_evidence", lambda s: pipeline.ensure_evidence_node(s, data))
    g.add_node("decide_plan", lambda s: pipeline.decide_plan_node(s, data))
    g.add_node("compose", lambda s: pipeline.compose_node(s, data, llm))
    g.add_node("validate", lambda s: pipeline.validate_node(s, data))

    g.add_edge(START, "route")
    g.add_conditional_edges("route", pipeline.route_decision, {
        "out_of_scope": "refuse", "clarify": "clarify", "lookup": "lookup",
        "triage": "triage", "investigate": "agent", "decide": "decide_plan",
    })
    g.add_edge("refuse", END)
    g.add_edge("clarify", END)
    g.add_edge("lookup", "validate")
    g.add_edge("triage", "validate")
    g.add_conditional_edges("agent", agent_next, {"tools": "tools", "ensure_evidence": "ensure_evidence"})
    g.add_edge("tools", "agent")
    g.add_edge("ensure_evidence", "compose")
    g.add_edge("decide_plan", "compose")
    g.add_edge("compose", "validate")
    g.add_conditional_edges("validate", pipeline.after_validate, {"retry": "compose", "done": END})
    return g.compile()


def run(graph, question: str, intent: str | None = None, site: str | None = None,
        department: str | None = None) -> dict:
    state = pipeline.initial_state(question, intent, site, department)
    state.update({"messages": [], "tool_calls_made": 0})
    result = graph.invoke(state, config={"recursion_limit": 40})
    result.pop("messages", None)  # LangChain message objects are not needed by the UI
    return result


# ===========================================================================
# Stage 2: Operations Agent (goal-driven weekly review)
# ===========================================================================
REVIEW_AGENT_PROMPT = """You are an operations analyst AGENT for a FICTIONAL outpatient clinic network
(sites: {sites}; departments: {departments}). Data is synthetic. Operations only, never clinical advice.

The operations manager's goal: "{goal}"
"Last week" means the week starting {last_week}.

You decide which tools to call and in what order. A thorough review usually:
- finds where KPIs changed across the network,
- investigates each flagged clinic segment with evidence (comparisons, capacity, no-shows, access, events),
- identifies the likely driver for each flagged segment,
- looks up the operations playbook for each driver and simulates the options worth considering,
- ranks the actions with rank_actions.
Skip segments that were not flagged unless the goal asks about them. You may call several tools in one turn.
Budget: at most {max_calls} tool calls. Never invent numbers; rely only on tool results.
When rank_actions has been called after your last simulation, reply with the single word DONE.
A self-check runs when you reply DONE; if it lists gaps, continue with tool calls to close them."""


def _fn(name: str, description: str, props: dict | None = None, required: list | None = None) -> dict:
    return {"type": "function", "function": {"name": name, "description": description,
            "parameters": {"type": "object", "properties": props or {}, "required": required or []}}}


def review_tool_specs() -> list[dict]:
    from src import review

    seg = {"site": {"type": "string", "enum": cfg.SITES},
           "department": {"type": "string", "enum": cfg.DEPARTMENTS}}
    return [
        _fn("scan_anomalies", "Network-wide scan: meaningful week-over-week KPI changes in the unfavorable "
            "direction for every site/department, ranked by size vs baseline."),
        *TOOL_SPECS,
        _fn("diagnose_segment", "Driver analysis for one segment (capacity reduction, no-show spike, new-patient "
            "access bottleneck) plus weekly visit revenue at risk.", seg, ["site", "department"]),
        _fn("lookup_playbook", "Operations playbook: standard interventions for a driver.",
            {"driver": {"type": "string", "enum": review.DRIVERS}}, ["driver"]),
        _fn("simulate_intervention", "Simulate one playbook option for one segment: projected visits, lead time, "
            "revenue, cost and net impact per week (illustrative $).",
            {**seg, "option_id": {"type": "string", "enum": review.OPTION_IDS}}, ["site", "department", "option_id"]),
        _fn("rank_actions", "Rank flagged segments by urgency + business impact using the simulations so far."),
    ]


def build_review_graph(data: dict, llm: Any = None):
    """Compile the Operations Agent graph. llm=None -> rule-based review."""
    from src import review

    llm_tools = llm.bind_tools(review_tool_specs()) if llm is not None else None

    def start(state: dict) -> dict:
        return {"interactions": review.log_interaction(state, "user→agent", state["goal"]),
                "trace": state["trace"] + [{"step": "goal", "detail": state["goal"]}]}

    def agent(state: dict) -> dict:
        msgs = list(state.get("messages") or [])
        if not msgs:
            msgs = [SystemMessage(content=REVIEW_AGENT_PROMPT.format(
                        sites=", ".join(cfg.SITES), departments=", ".join(cfg.DEPARTMENTS), goal=state["goal"],
                        last_week=cfg.LAST_WEEK_START.isoformat(), max_calls=review.MAX_REVIEW_TOOL_CALLS)),
                    HumanMessage(content=state["goal"])]
        if llm_tools is None:
            return {"messages": msgs, "llm_error": "LLM not configured (rule-based mode)",
                    "trace": state["trace"] + [{"step": "agent", "detail": "skipped: no LLM (rule-based mode)"}]}
        t0 = time.time()
        try:
            ai = llm_tools.invoke(msgs)
        except Exception as exc:
            err = f"{type(exc).__name__}: {exc}"[:200]
            return {"messages": msgs, "llm_error": err, "trace": state["trace"] + [{"step": "agent", "detail": f"error: {err}"}]}
        calls = [f"{c['name']}({', '.join(f'{k}={v}' for k, v in (c.get('args') or {}).items())})"
                 for c in (getattr(ai, "tool_calls", None) or [])]
        note = "decided to call: " + "; ".join(calls) if calls else "finished planning"
        return {"messages": msgs + [ai],
                "interactions": review.log_interaction(state, "agent (LLM)", note, latency_s=round(time.time() - t0, 2)),
                "trace": state["trace"] + [{"step": "agent", "detail": note}]}

    def agent_next(state: dict) -> str:
        msgs = state.get("messages") or []
        last = msgs[-1] if msgs else None
        if state.get("llm_error"):
            return "finalize"
        if isinstance(last, AIMessage) and last.tool_calls and state.get("tool_calls_made", 0) < review.MAX_REVIEW_TOOL_CALLS:
            return "tools"
        if llm_tools is not None and state.get("reflections", 0) < review.MAX_REFLECTIONS:
            return "reflect"
        return "finalize"

    def reflect(state: dict) -> dict:
        out = review.reflect_node(state, data)
        if out["gaps"]:
            note = ("Self-check: the review is not complete yet. Missing:\n- " + "\n- ".join(out["gaps"])
                    + "\nContinue with tool calls to close these gaps, then reply DONE.")
            out["messages"] = list(state["messages"]) + [HumanMessage(content=note)]
        return out

    def after_reflect(state: dict) -> str:
        return "agent" if state.get("gaps") else "finalize"

    def run_tools(state: dict) -> dict:
        store = EvidenceStore(state["evidence"])
        made, replies = state.get("tool_calls_made", 0), []
        trace, interactions = list(state["trace"]), list(state["interactions"])
        for call in state["messages"][-1].tool_calls:
            args = dict(call.get("args") or {})
            if made >= review.MAX_REVIEW_TOOL_CALLS:
                rec = {"error": "Tool call budget reached. Reply DONE."}
            else:
                rec = review.run_review_tool(call["name"], data, store, args)
                made += 1
            trace.append(review.trace_tool(state, rec, call["name"], args, auto=False))
            interactions.append({"t": round(time.time() - state.get("started_at", time.time()), 2),
                                 "type": "agent→tool", "content": f"{call['name']}({args}) → "
                                 f"{rec.get('evidence_id', 'error')}: {review.summarize(rec)}"})
            replies.append(ToolMessage(content=json.dumps(rec, default=str)[:4000], tool_call_id=call["id"]))
        return {"messages": state["messages"] + replies, "evidence": store.as_list(), "tool_calls_made": made,
                "trace": trace, "interactions": interactions}

    g = StateGraph(AgentState)
    g.add_node("start", start)
    g.add_node("agent", agent)
    g.add_node("tools", run_tools)
    g.add_node("reflect", reflect)
    g.add_node("finalize", lambda s: review.finalize_node(s, data))
    g.add_node("compose", lambda s: review.compose_review_node(s, data, llm))
    g.add_node("validate", lambda s: review.validate_review_node(s, data))
    g.add_edge(START, "start")
    g.add_edge("start", "agent")
    g.add_conditional_edges("agent", agent_next, {"tools": "tools", "reflect": "reflect", "finalize": "finalize"})
    g.add_conditional_edges("reflect", after_reflect, {"agent": "agent", "finalize": "finalize"})
    g.add_edge("tools", "agent")
    g.add_edge("finalize", "compose")
    g.add_edge("compose", "validate")
    g.add_conditional_edges("validate", review.after_validate, {"retry": "compose", "done": END})
    return g.compile()


def review_initial_state(goal: str | None = None) -> dict:
    from src import review

    return review.initial_review_state(goal or review.DEFAULT_GOAL)


def stream_review(graph, goal: str | None = None):
    """Yield (node_name, merged_state) after each node, for a live trace in the UI."""
    state = review_initial_state(goal)
    for update in graph.stream(state, config={"recursion_limit": 80}, stream_mode="updates"):
        for node, upd in update.items():
            if upd:
                state.update(upd)
            yield node, state


def run_review(graph, goal: str | None = None) -> dict:
    state = None
    for _, state in stream_review(graph, goal):
        pass
    state = dict(state)
    state.pop("messages", None)
    return state
