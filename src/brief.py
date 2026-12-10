"""Answer writing: LLM prompt builders + deterministic templates.

The LLM writes the Decision Brief from evidence. If the LLM is unavailable
or fails, the deterministic templates below produce a plainer brief from the
same evidence, so the app never breaks during a demo. The UI shows which
path produced the answer.
"""

from __future__ import annotations

import json

from src import config as cfg

KPI_LABELS = {k: v["label"] for k, v in cfg.KPI_DEFINITIONS.items()}

# ---------------------------------------------------------------------------
# Prompts
# ---------------------------------------------------------------------------
AGENT_SYSTEM_PROMPT = """You are an operations analyst for a FICTIONAL outpatient clinic network.
Your job right now is ONLY to gather evidence by calling tools. Do not write the final report.

Segment to investigate: {site} / {department}. Period: last week (week starting {last_week}).
Question from the manager: "{question}"

How to work:
1. Call compare_periods first (baseline="prior_week").
2. Based on which KPIs changed, call the relevant tools:
   - completed visits or utilization changed -> capacity_check
   - no-show rate changed -> no_show_breakdown
   - new-patient lead time changed -> new_patient_access (and compare_periods with baseline="baseline_avg")
   - always check event_lookup for co-occurring events
3. Use at most {max_tools} tool calls in total. Use the exact site and department names above.
4. When you have enough evidence, reply with the single word DONE."""

COMPOSE_SYSTEM_PROMPT = """You write concise operations briefs for a nontechnical clinic operations manager.
The data is synthetic and fictional.

STRICT RULES
- Use ONLY numbers that appear in the EVIDENCE JSON. Copy them exactly as written (e.g., 23.7%). Never calculate new numbers.
- After every factual claim, cite its evidence ID in square brackets, e.g., [E1].
- Label each driver as "Observed" (a data fact) or "Likely driver" (supported by co-occurring evidence).
- Never claim a confirmed causal relationship. Say "coincides with" or "is consistent with".
- If a KPI did not change meaningfully, say so. Do not invent problems.
- Operations only. Never give clinical or medical advice.
- Dollar figures are illustrative assumptions; say so when you use them.
- Keep it under 250 words. Use Markdown headings exactly as in the format."""

INVESTIGATE_FORMAT = """FORMAT
### Executive Summary
(2 sentences)
### Key Performance Changes
(bullets: KPI, prior -> current, cite)
### Likely Drivers
(bullets starting with **Observed:** or **Likely driver:**)
### Suggested Next Steps
(2-3 operational bullets; say that options can be simulated with "Recommend actions")
### Data Evidence
(list the evidence IDs you used and what each contains)"""

DECIDE_FORMAT = """FORMAT
### Situation
(1-2 sentences: what changed and the likely driver, cite)
### Options Compared
(one bullet per option: name, projected impact, estimated net impact per week from "financials", trade-off, cite its evidence ID)
### Highest Projected Impact
(name the option ranked first by projected impact and the main trade-off; state that the manager makes the final decision)
### Assumptions & Limits
(1-2 bullets from the simulation assumptions)
### Data Evidence
(list the evidence IDs used)"""


def _compact(evidence: list[dict]) -> str:
    """Evidence as compact JSON for the prompt (drops bulky simulator inputs)."""
    slim = []
    for item in evidence:
        item = {k: v for k, v in item.items() if k not in ("inputs", "args")}
        slim.append(item)
    return json.dumps(slim, separators=(",", ":"))


def compose_messages(intent: str, question: str, site: str, department: str, evidence: list[dict]) -> list[tuple[str, str]]:
    fmt = DECIDE_FORMAT if intent == "decide" else INVESTIGATE_FORMAT
    human = (
        f"QUESTION: {question}\nSEGMENT: {site} / {department}\n"
        f"PERIOD: week starting {cfg.LAST_WEEK_START.isoformat()}\n\n"
        f"EVIDENCE JSON:\n{_compact(evidence)}\n\n{fmt}"
    )
    return [("system", COMPOSE_SYSTEM_PROMPT), ("human", human)]


# ---------------------------------------------------------------------------
# Deterministic templates
# ---------------------------------------------------------------------------
def _fmt(row: dict) -> str:
    unit = row["unit"]
    if unit == "%":
        return f"{row['prior']}% -> {row['current']}% ({row['change']:+} pp)"
    return f"{row['prior']} -> {row['current']} {unit} ({row['relative_change_pct']:+}%)"


DRIVER_SENTENCES = {
    "capacity_reduction": "available provider slots fell {slots_lost_pct}% "
    "({slots_lost} slots), with {provider_absent_days} provider-days of absence",
    "no_show_spike": "the no-show rate is {no_show_rate_pct}% vs a baseline of {baseline_no_show_rate_pct}%",
    "new_patient_access": "new-patient lead time is {new_patient_lead_time_days} days vs a baseline of "
    "{baseline_lead_time_days}, while new-patient slots fell to {new_patient_slots} per week "
    "(baseline {baseline_new_patient_slots})",
}


def template_investigate(site: str, department: str, evidence: list[dict]) -> str:
    by_tool = {}
    for item in evidence:
        by_tool.setdefault(item["tool"], []).append(item)
    cmp = next((e for e in by_tool.get("compare_periods", []) if e["args"].get("baseline") == "prior_week"), None)
    diag = (by_tool.get("diagnose") or [None])[0]
    events = (by_tool.get("event_lookup") or [None])[0]

    changed = [r for r in cmp["changes"] if r["meaningful"]] if cmp else []
    stable = [r for r in cmp["changes"] if not r["meaningful"]] if cmp else []
    drivers = diag["drivers"] if diag else []

    lines = ["### Executive Summary"]
    if changed:
        names = ", ".join(KPI_LABELS[r["kpi"]] for r in changed)
        lines.append(f"Last week at {site} / {department}, these KPIs changed meaningfully: {names} [{cmp['evidence_id']}].")
    else:
        lines.append(
            f"Last week at {site} / {department}, no KPI changed meaningfully versus the prior week"
            + (f" [{cmp['evidence_id']}]." if cmp else ".")
            + " No operational issue is indicated."
        )
    if drivers:
        lines.append(f"The pattern is consistent with: {drivers[0]['label'].lower()} [{diag['evidence_id']}].")

    lines.append("\n### Key Performance Changes")
    for r in changed:
        lines.append(f"- **{KPI_LABELS[r['kpi']]}**: {_fmt(r)} [{cmp['evidence_id']}]")
    for r in stable:
        lines.append(f"- {KPI_LABELS[r['kpi']]}: no meaningful change [{cmp['evidence_id']}]")

    lines.append("\n### Likely Drivers")
    if drivers:
        for d in drivers:
            lines.append(f"- **Likely driver:** {d['label']}: " + DRIVER_SENTENCES[d["driver"]].format(**d) + f" [{diag['evidence_id']}].")
    else:
        lines.append("- **Observed:** no KPI pattern points to an operational problem.")
    if events and events["events"]:
        for ev in events["events"]:
            impact = "coincides with the changes above" if changed else "no KPI impact is visible"
            lines.append(
                f"- **Observed:** event '{ev['event_type']}' logged {ev['first_date']} to {ev['last_date']} "
                f"({impact}; association, not proven cause) [{events['evidence_id']}]."
            )

    lines.append("\n### Suggested Next Steps")
    if drivers:
        lines.append("- Use **Recommend actions** to simulate operational options for this segment.")
        lines.append("- Confirm the driver with the clinic manager before acting.")
    else:
        lines.append("- No action needed; keep monitoring next week's KPIs.")

    lines.append("\n### Data Evidence")
    for item in evidence:
        lines.append(f"- [{item['evidence_id']}] {item['tool']}")
    return "\n".join(lines)


def template_decide(site: str, department: str, plan: dict, evidence: list[dict]) -> str:
    diag = plan["diagnosis"]
    primary = plan["primary_driver"]
    if not primary:
        return (
            "### Situation\n"
            f"No operational driver was detected for {site} / {department} last week [{diag['evidence_id']}], "
            "so no intervention is recommended.\n\n### Data Evidence\n"
            + "\n".join(f"- [{e['evidence_id']}] {e['tool']}" for e in evidence)
        )
    lines = [
        "### Situation",
        f"At {site} / {department}, the likely driver is **{primary['label'].lower()}**: "
        + DRIVER_SENTENCES[primary["driver"]].format(**primary)
        + f" [{diag['evidence_id']}]."
        + (f" About {diag['visits_lost_vs_prior_week']} fewer visits than the prior week, roughly "
           f"{_money(diag['revenue_at_risk_per_week'])} of weekly visit revenue at risk "
           f"(illustrative assumptions) [{diag['evidence_id']}]." if diag.get("visits_lost_vs_prior_week") else ""),
        "\n### Options Compared",
    ]
    for o in plan["options"]:
        imp = o["impact"]
        if primary["driver"] == "new_patient_access":
            effect = f"new-patient lead time {o['current']['new_patient_lead_time_days']} -> {o['projected']['new_patient_lead_time_days']} days"
        else:
            effect = f"completed visits {o['current']['completed_visits']} -> {o['projected']['completed_visits']} ({imp['visits_recovered']:+} visits)"
        f = o["financials"]
        money = (f"est. net impact {_money(f['net_impact_per_week'])}/week "
                 f"(revenue {_money(f['revenue_recovered_per_week'])}, cost {_money(f['direct_cost_per_week'])})")
        lines.append(f"- **{o['option']}**: {effect}; {money}. Trade-off: {o['cost_note']} [{o['evidence_id']}]")
    top = plan["options"][0]
    # assumptions: [0] estimate, [1] fill rate, [2] cancellations, [3] lead time
    pick = {"capacity_reduction": 1, "no_show_spike": 2, "new_patient_access": 3}[primary["driver"]]
    lines += [
        "\n### Highest Projected Impact",
        f"**{top['option']}** ranks first on projected impact [{top['evidence_id']}]. "
        f"Trade-off: {top['cost_note']}. The operations manager makes the final decision.",
        "\n### Assumptions & Limits",
        f"- {top['assumptions'][0]}",
        f"- {top['assumptions'][pick]}",
        f"- {top['assumptions'][-1]}",
        "\n### Data Evidence",
    ]
    lines += [f"- [{e['evidence_id']}] {e['tool']}" for e in evidence]
    return "\n".join(lines)


def _money(x: float) -> str:
    """$1,234 / -$1,234 (ASCII minus so the validator reads the number)."""
    return f"-${abs(round(x)):,}" if x < 0 else f"${round(x):,}"


def template_lookup(record: dict, metric: str | None) -> str:
    if "kpis" in record:  # single segment
        k = record["kpis"]
        return (
            f"**{record['segment']}**, week starting {record['week_start']} [{record['evidence_id']}]:\n\n"
            f"- Completed visits: {k['completed_visits']}\n"
            f"- No-show rate: {k['no_show_rate_pct']}%\n"
            f"- Slot utilization: {k['slot_utilization_pct']}%\n"
            f"- New-patient lead time: {k['new_patient_lead_time_days']} days"
        )
    rows = record["rows"]
    key = record["sort_key"]
    label = KPI_LABELS.get(metric or "", "KPIs")
    lines = [f"**{label} by segment**, week starting {record['week_start']} [{record['evidence_id']}]:\n"]
    for r in rows:
        lines.append(f"- {r['segment']}: {r[key]}{record['unit']}")
    lines.append(f"\nHighest: **{rows[0]['segment']}** ({rows[0][key]}{record['unit']}).")
    return "\n".join(lines)


def template_triage(record: dict) -> str:
    anomalies = record["anomalies"]
    if not anomalies:
        return f"No meaningful negative KPI changes last week [{record['evidence_id']}]. No action needed."
    lines = [f"**Where to look first** (week starting {record['week_start']}, ranked by size of change vs baseline) [{record['evidence_id']}]:\n"]
    segments: dict[str, list[dict]] = {}
    for a in anomalies:  # already sorted by severity
        segments.setdefault(f"{a['site']} / {a['department']}", []).append(a)
    for i, (seg, items) in enumerate(segments.items(), 1):
        parts = []
        for a in items:
            if a["unit"] == "%":
                change = f"{a['prior_week']}% -> {a['last_week']}%"
                vs_base = f"{a['change_vs_baseline_pp']:+} pp vs baseline"
            else:
                change = f"{a['prior_week']} -> {a['last_week']} {a['unit']}"
                vs_base = f"{a['change_vs_baseline_pct']:+}% vs baseline"
            parts.append(f"{a['kpi_label']} {change} ({vs_base})")
        lines.append(f"{i}. **{seg}**: " + "; ".join(parts))
    top = anomalies[0]
    lines.append(f"\nSuggested first step: investigate **{top['site']} / {top['department']}**.")
    return "\n".join(lines)
