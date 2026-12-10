"""Analytical tools used by the agent (and by the deterministic fallback).

Every tool:
  * is plain Python (no LLM inside),
  * computes its numbers with src.kpis,
  * registers its result in an EvidenceStore and returns it with an
    `evidence_id` (E1, E2, ...) so the final answer can cite it.

`graph.py` wraps these functions as LangChain tools; the unit tests call
them directly.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

import pandas as pd

from src import config as cfg
from src import kpis

WEEK_ALIASES = {"last_week": cfg.LAST_WEEK_START, "prior_week": cfg.PRIOR_WEEK_START}

# Direction that counts as "worse" for each KPI (used by the anomaly scan).
BAD_DIRECTION = {
    "completed_visits": -1,
    "no_show_rate": +1,
    "slot_utilization": -1,
    "new_patient_lead_time": +1,
}


# ---------------------------------------------------------------------------
# Evidence store
# ---------------------------------------------------------------------------
class EvidenceStore:
    """Collects every tool result of one request under a sequential ID."""

    def __init__(self, items: list[dict] | None = None) -> None:
        self.items: dict[str, dict] = {}
        for item in items or []:
            self.items[item["evidence_id"]] = item

    def add(self, tool: str, args: dict, result: dict) -> dict:
        eid = f"E{len(self.items) + 1}"
        record = {"evidence_id": eid, "tool": tool, "args": args, **result}
        self.items[eid] = record
        return record

    def as_list(self) -> list[dict]:
        return list(self.items.values())

    def by_tool(self, tool: str) -> list[dict]:
        return [i for i in self.items.values() if i["tool"] == tool]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _resolve_week(week: str | date) -> date:
    if isinstance(week, date):
        return week
    if week in WEEK_ALIASES:
        return WEEK_ALIASES[week]
    return date.fromisoformat(week)


def _validate_segment(site: str | None, department: str | None) -> None:
    if site is not None and site not in cfg.SITES:
        raise ValueError(f"Unknown site '{site}'. Valid: {cfg.SITES}")
    if department is not None and department not in cfg.DEPARTMENTS:
        raise ValueError(f"Unknown department '{department}'. Valid: {cfg.DEPARTMENTS}")


def _r(x: Any, nd: int = 3) -> Any:
    return round(x, nd) if isinstance(x, float) else x


def _pct(x: float | None) -> float | None:
    """Rate -> percentage with one decimal (0.2367 -> 23.7)."""
    return None if x is None else round(100 * x, 1)


def _display_kpis(k: dict) -> dict:
    """KPI dict in the units a manager reads (percentages, 1-decimal days)."""
    return {
        "completed_visits": k["completed_visits"],
        "no_show_rate_pct": _pct(k["no_show_rate"]),
        "slot_utilization_pct": _pct(k["slot_utilization"]),
        "new_patient_lead_time_days": None
        if k["new_patient_lead_time"] is None
        else round(k["new_patient_lead_time"], 1),
        "available_slots": k["available_slots"],
        "new_patient_slots": k["new_patient_slots"],
        "no_shows": k["no_shows"],
        "cancelled": k["cancelled"],
        "providers_absent_days": k["providers_absent_days"],
    }


def baseline_kpis(data: dict, site: str | None, department: str | None) -> dict:
    """Average KPIs over the baseline weeks (weeks 1-10, no scenarios)."""
    rows = [
        kpis.compute_kpis(data, wk, site, department)
        for wk in kpis.week_starts()[: cfg.BASELINE_WEEKS]
    ]
    df = pd.DataFrame(rows)
    numeric = [c for c in df.columns if c not in ("week_start", "site", "department")]
    avg = {c: float(df[c].mean()) for c in numeric}
    avg.update({"week_start": "baseline (weeks 1-10)", "site": rows[0]["site"], "department": rows[0]["department"]})
    return avg


def _change_rows(current: dict, prior: dict) -> list[dict]:
    rows = []
    for kpi_name, r in kpis.compare_weeks(current, prior).items():
        is_rate = r["kind"] == "rate"
        rows.append(
            {
                "kpi": kpi_name,
                "prior": _pct(r["prior"]) if is_rate else _r(r["prior"], 1),
                "current": _pct(r["current"]) if is_rate else _r(r["current"], 1),
                "unit": "%" if is_rate else ("days" if kpi_name == "new_patient_lead_time" else "visits"),
                "change": None
                if r["change"] is None
                else (round(100 * r["change"], 1) if is_rate else round(r["change"], 1)),
                "change_unit": "percentage points" if is_rate else "absolute",
                "relative_change_pct": _pct(r["relative_change"]),
                "meaningful": r["meaningful"],
            }
        )
    return rows


# ---------------------------------------------------------------------------
# Tools
# ---------------------------------------------------------------------------
def get_kpi_summary(
    data: dict, store: EvidenceStore, site: str | None = None,
    department: str | None = None, week: str = "last_week",
) -> dict:
    """The four KPIs plus supporting counts for one week and segment."""
    _validate_segment(site, department)
    wk = _resolve_week(week)
    k = kpis.compute_kpis(data, wk, site, department)
    result = {
        "segment": f"{k['site']} / {k['department']}",
        "week_start": wk.isoformat(),
        "kpis": _display_kpis(k),
    }
    return store.add("get_kpi_summary", {"site": site, "department": department, "week": week}, result)


def compare_periods(
    data: dict, store: EvidenceStore, site: str | None = None,
    department: str | None = None, current: str = "last_week", baseline: str = "prior_week",
) -> dict:
    """Compare KPIs between two periods. baseline may be 'prior_week' or 'baseline_avg'."""
    _validate_segment(site, department)
    cur = kpis.compute_kpis(data, _resolve_week(current), site, department)
    if baseline == "baseline_avg":
        pri = baseline_kpis(data, site, department)
        label = "baseline average (weeks 1-10)"
    else:
        pri = kpis.compute_kpis(data, _resolve_week(baseline), site, department)
        label = _resolve_week(baseline).isoformat()
    result = {
        "segment": f"{cur['site']} / {cur['department']}",
        "current_period": _resolve_week(current).isoformat(),
        "comparison_period": label,
        "changes": _change_rows(cur, pri),
        "thresholds": "counts/days: >=10% relative change; rates: >=3 percentage points",
    }
    return store.add(
        "compare_periods",
        {"site": site, "department": department, "current": current, "baseline": baseline},
        result,
    )


def capacity_check(data: dict, store: EvidenceStore, site: str, department: str) -> dict:
    """Provider capacity last week vs prior week, including absences by provider."""
    _validate_segment(site, department)
    cap = data["provider_capacity"]
    seg = cap[(cap["site"] == site) & (cap["department"] == department)]

    def week_slice(wk: date) -> pd.DataFrame:
        start = pd.Timestamp(wk)
        return seg[(seg["date"] >= start) & (seg["date"] < start + pd.Timedelta(days=7))]

    last, prior = week_slice(cfg.LAST_WEEK_START), week_slice(cfg.PRIOR_WEEK_START)
    absent = last[last["provider_availability_status"] == "absent"]
    absences = (
        absent.groupby("provider_id")["date"]
        .agg(["count", "min", "max"])
        .reset_index()
        .rename(columns={"count": "days_absent"})
    )
    result = {
        "segment": f"{site} / {department}",
        "available_slots": {"prior_week": int(prior["available_slots"].sum()), "last_week": int(last["available_slots"].sum())},
        "new_patient_slots": {"prior_week": int(prior["new_patient_slots"].sum()), "last_week": int(last["new_patient_slots"].sum())},
        "providers_scheduled": int(seg["provider_id"].nunique()),
        "absences_last_week": [
            {
                "provider_id": row.provider_id,
                "days_absent": int(row.days_absent),
                "from": row.min.date().isoformat(),
                "to": row.max.date().isoformat(),
            }
            for row in absences.itertuples()
        ],
    }
    prior_slots = result["available_slots"]["prior_week"]
    result["available_slots_change_pct"] = (
        None if prior_slots == 0 else round(100 * (result["available_slots"]["last_week"] - prior_slots) / prior_slots, 1)
    )
    return store.add("capacity_check", {"site": site, "department": department}, result)


def no_show_breakdown(data: dict, store: EvidenceStore, site: str, department: str) -> dict:
    """No-show rate by day (last week) and by patient type (last vs prior week)."""
    _validate_segment(site, department)
    appts = data["appointments"]
    seg = appts[(appts["site"] == site) & (appts["department"] == department)]

    def rate(df: pd.DataFrame) -> float | None:
        occurred = df[df["appointment_status"].isin(["completed", "no_show"])]
        if len(occurred) == 0:
            return None
        return _pct((occurred["appointment_status"] == "no_show").mean())

    def in_week(df: pd.DataFrame, wk: date) -> pd.DataFrame:
        start = pd.Timestamp(wk)
        return df[(df["appointment_date"] >= start) & (df["appointment_date"] < start + pd.Timedelta(days=7))]

    last, prior = in_week(seg, cfg.LAST_WEEK_START), in_week(seg, cfg.PRIOR_WEEK_START)
    result = {
        "segment": f"{site} / {department}",
        "no_show_rate_pct": {"prior_week": rate(prior), "last_week": rate(last)},
        "by_day_last_week": [
            {"date": d.date().isoformat(), "no_show_rate_pct": rate(g)}
            for d, g in last.groupby("appointment_date")
        ],
        "by_patient_type": {
            pt: {"prior_week": rate(prior[prior["patient_type"] == pt]), "last_week": rate(last[last["patient_type"] == pt])}
            for pt in cfg.PATIENT_TYPES
        },
    }
    return store.add("no_show_breakdown", {"site": site, "department": department}, result)


def new_patient_access(data: dict, store: EvidenceStore, site: str, department: str, weeks: int = 6) -> dict:
    """Weekly trend of new-patient slots and lead time vs the baseline average."""
    _validate_segment(site, department)
    weeks = max(2, min(weeks, cfg.N_WEEKS))
    base = baseline_kpis(data, site, department)
    trend = []
    for wk in kpis.week_starts()[-weeks:]:
        k = kpis.compute_kpis(data, wk, site, department)
        trend.append(
            {
                "week_start": wk.isoformat(),
                "new_patient_slots": k["new_patient_slots"],
                "new_patient_lead_time_days": None if k["new_patient_lead_time"] is None else round(k["new_patient_lead_time"], 1),
            }
        )
    result = {
        "segment": f"{site} / {department}",
        "baseline": {
            "new_patient_slots_per_week": round(base["new_patient_slots"], 1),
            "new_patient_lead_time_days": round(base["new_patient_lead_time"], 1),
        },
        "weekly_trend": trend,
    }
    return store.add("new_patient_access", {"site": site, "department": department, "weeks": weeks}, result)


def event_lookup(data: dict, store: EvidenceStore, site: str | None = None, department: str | None = None, weeks: int = 3) -> dict:
    """Operational events logged in the last N weeks for a segment.

    Events show what happened at the same time. They do not prove causation.
    """
    _validate_segment(site, department)
    ev = data["operational_events"]
    start = pd.Timestamp(cfg.LAST_WEEK_START - timedelta(days=7 * (weeks - 1)))
    mask = ev["date"] >= start
    if site:
        mask &= ev["site"] == site
    if department:
        mask &= ev["department"] == department
    found = ev[mask]
    grouped = (
        found.groupby(["event_type", "event_description", "site", "department"])["date"]
        .agg(["min", "max", "count"])
        .reset_index()
    )
    result = {
        "segment": f"{site or 'All sites'} / {department or 'All departments'}",
        "window_start": start.date().isoformat(),
        "events": [
            {
                "event_type": r.event_type,
                "description": r.event_description,
                "site": r.site,
                "department": r.department,
                "first_date": r.min.date().isoformat(),
                "last_date": r.max.date().isoformat(),
                "days_logged": int(r.count),
            }
            for r in grouped.itertuples()
        ],
        "note": "Events co-occurring with a KPI change are associations, not proven causes.",
    }
    return store.add("event_lookup", {"site": site, "department": department, "weeks": weeks}, result)


def scan_anomalies(data: dict, store: EvidenceStore | None = None) -> dict:
    """Network-wide scan: meaningful week-over-week changes in the 'bad' direction.

    Severity = relative change of last week vs the baseline average, so
    a 3-week trend (scenario C) is not under-rated by a small final step.
    """
    anomalies = []
    for site in cfg.SITES:
        for dept in cfg.DEPARTMENTS:
            cur = kpis.compute_kpis(data, cfg.LAST_WEEK_START, site, dept)
            pri = kpis.compute_kpis(data, cfg.PRIOR_WEEK_START, site, dept)
            base = baseline_kpis(data, site, dept)
            for kpi_name, r in kpis.compare_weeks(cur, pri).items():
                if not r["meaningful"] or r["change"] is None:
                    continue
                if (r["change"] > 0) != (BAD_DIRECTION[kpi_name] > 0):
                    continue
                vs_base = (cur[kpi_name] - base[kpi_name]) / base[kpi_name] if base[kpi_name] else None
                is_rate = cfg.KPI_DEFINITIONS[kpi_name]["kind"] == "rate"
                anomalies.append(
                    {
                        "site": site,
                        "department": dept,
                        "kpi": kpi_name,
                        "kpi_label": cfg.KPI_DEFINITIONS[kpi_name]["label"],
                        "prior_week": _pct(r["prior"]) if is_rate else round(r["prior"], 1),
                        "last_week": _pct(r["current"]) if is_rate else round(r["current"], 1),
                        "unit": "%" if is_rate else ("days" if kpi_name == "new_patient_lead_time" else "visits"),
                        "change_vs_baseline_pct": _pct(vs_base),
                        # rates: percentage-point change vs baseline (easier to read than a relative %)
                        "change_vs_baseline_pp": round(100 * (cur[kpi_name] - base[kpi_name]), 1) if is_rate else None,
                        "severity": abs(vs_base) if vs_base is not None else 0.0,
                    }
                )
    anomalies.sort(key=lambda a: a["severity"], reverse=True)
    for a in anomalies:
        a["severity"] = round(a["severity"], 3)
    result = {"week_start": cfg.LAST_WEEK_START.isoformat(), "anomalies": anomalies}
    if store is not None:
        return store.add("scan_anomalies", {}, result)
    return result


# Registry used by the graph and the fallback path.
SEGMENT_TOOLS = {
    "get_kpi_summary": get_kpi_summary,
    "compare_periods": compare_periods,
    "capacity_check": capacity_check,
    "no_show_breakdown": no_show_breakdown,
    "new_patient_access": new_patient_access,
    "event_lookup": event_lookup,
}


def run_tool(name: str, data: dict, store: EvidenceStore, args: dict) -> dict:
    """Execute a tool by name. Errors are returned as data, not raised,
    so the agent can read them and recover."""
    func = SEGMENT_TOOLS.get(name)
    if func is None:
        return {"error": f"Unknown tool '{name}'. Available: {list(SEGMENT_TOOLS)}"}
    try:
        return func(data, store, **args)
    except (TypeError, ValueError) as exc:
        return {"error": str(exc)}


def evidence_pack(data: dict, store: EvidenceStore, site: str, department: str) -> list[dict]:
    """Deterministic fallback: run the standard set of tools for a segment."""
    return [
        compare_periods(data, store, site, department, "last_week", "prior_week"),
        compare_periods(data, store, site, department, "last_week", "baseline_avg"),
        capacity_check(data, store, site, department),
        no_show_breakdown(data, store, site, department),
        new_patient_access(data, store, site, department),
        event_lookup(data, store, site, department),
    ]


def kpi_table(data: dict, store: EvidenceStore, metric: str | None = None, week: str = "last_week",
              site: str | None = None) -> dict:
    """One KPI for every site/department (optionally one site), sorted high to low."""
    _validate_segment(site, None)
    metric = metric or "completed_visits"
    if metric not in cfg.KPI_DEFINITIONS:
        raise ValueError(f"Unknown metric '{metric}'.")
    wk = _resolve_week(week)
    key = {
        "completed_visits": "completed_visits",
        "no_show_rate": "no_show_rate_pct",
        "slot_utilization": "slot_utilization_pct",
        "new_patient_lead_time": "new_patient_lead_time_days",
    }[metric]
    unit = {"no_show_rate_pct": "%", "slot_utilization_pct": "%", "new_patient_lead_time_days": " days"}.get(key, " visits")
    rows = []
    for s in [site] if site else cfg.SITES:
        for dept in cfg.DEPARTMENTS:
            k = _display_kpis(kpis.compute_kpis(data, wk, s, dept))
            rows.append({"segment": f"{s} / {dept}", "site": s, "department": dept, key: k[key]})
    rows.sort(key=lambda r: r[key] if r[key] is not None else -1, reverse=True)
    result = {"metric": metric, "week_start": wk.isoformat(), "sort_key": key, "unit": unit, "rows": rows}
    return store.add("kpi_table", {"metric": metric, "week": week, "site": site}, result)
