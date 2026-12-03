"""KPI layer: the only place where the four KPIs are calculated.

The LLM never computes these numbers. Tools call these functions and pass
the results (with evidence IDs) to the LLM for explanation.
"""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import pandas as pd

from src import config as cfg

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def load_data(data_dir: Path | str = DATA_DIR) -> dict[str, pd.DataFrame]:
    """Load the three CSV tables with parsed dates."""
    data_dir = Path(data_dir)
    appointments = pd.read_csv(
        data_dir / "appointments.csv", parse_dates=["request_date", "appointment_date"]
    )
    capacity = pd.read_csv(data_dir / "provider_capacity.csv", parse_dates=["date"])
    events = pd.read_csv(data_dir / "operational_events.csv", parse_dates=["date"])
    return {"appointments": appointments, "provider_capacity": capacity, "operational_events": events}


def _filter(df: pd.DataFrame, site: str | None, department: str | None) -> pd.DataFrame:
    mask = pd.Series(True, index=df.index)
    if site:
        mask &= df["site"] == site
    if department:
        mask &= df["department"] == department
    return df[mask]


def _in_week(series: pd.Series, week_start: date) -> pd.Series:
    start = pd.Timestamp(week_start)
    end = start + pd.Timedelta(days=7)
    return (series >= start) & (series < end)


def _safe_div(num: float, den: float) -> float | None:
    return None if den == 0 else num / den


def compute_kpis(
    data: dict[str, pd.DataFrame],
    week_start: date,
    site: str | None = None,
    department: str | None = None,
) -> dict:
    """Compute the four KPIs plus supporting counts for one week and segment.

    site / department = None means "all".
    """
    appts = _filter(data["appointments"], site, department)
    appts = appts[_in_week(appts["appointment_date"], week_start)]
    cap = _filter(data["provider_capacity"], site, department)
    cap = cap[_in_week(cap["date"], week_start)]

    status_counts = appts["appointment_status"].value_counts()
    completed = int(status_counts.get("completed", 0))
    no_show = int(status_counts.get("no_show", 0))
    cancelled = int(status_counts.get("cancelled", 0))
    available = int(cap["available_slots"].sum())
    new_slots = int(cap["new_patient_slots"].sum())

    new_occurred = appts[
        (appts["patient_type"] == "new")
        & appts["appointment_status"].isin(["completed", "no_show"])
    ]
    lead_days = (new_occurred["appointment_date"] - new_occurred["request_date"]).dt.days

    return {
        "week_start": week_start.isoformat(),
        "site": site or "All sites",
        "department": department or "All departments",
        # --- the four KPIs ---
        "completed_visits": completed,
        "no_show_rate": _safe_div(no_show, completed + no_show),
        "slot_utilization": _safe_div(completed, available),
        "new_patient_lead_time": float(lead_days.mean()) if len(lead_days) else None,
        # --- supporting evidence ---
        "no_shows": no_show,
        "cancelled": cancelled,
        "booked": completed + no_show + cancelled,
        "available_slots": available,
        "new_patient_slots": new_slots,
        "providers_absent_days": int((cap["provider_availability_status"] == "absent").sum()),
        "new_patient_visits_measured": int(len(lead_days)),
        "new_patient_lead_time_median": float(lead_days.median()) if len(lead_days) else None,
    }


def week_starts() -> list[date]:
    return [cfg.DATA_START + timedelta(days=7 * i) for i in range(cfg.N_WEEKS)]


def weekly_kpis(
    data: dict[str, pd.DataFrame], site: str | None = None, department: str | None = None
) -> pd.DataFrame:
    """One row of KPIs per week for a segment (used for trend charts)."""
    return pd.DataFrame([compute_kpis(data, wk, site, department) for wk in week_starts()])


def is_meaningful_change(kpi: str, current: float | None, prior: float | None) -> bool:
    """Apply the thresholds defined in config.THRESHOLDS."""
    if current is None or prior is None:
        return False
    if cfg.KPI_DEFINITIONS[kpi]["kind"] == "rate":
        return abs(current - prior) >= cfg.THRESHOLDS["rate_pp"]
    if prior == 0:
        return current != 0
    return abs(current - prior) / abs(prior) >= cfg.THRESHOLDS["relative"]


def compare_weeks(current: dict, prior: dict) -> dict:
    """Compare KPI dicts from two weeks. Returns change and a meaningful flag per KPI."""
    result = {}
    for kpi, meta in cfg.KPI_DEFINITIONS.items():
        cur, pri = current[kpi], prior[kpi]
        change = None if cur is None or pri is None else cur - pri
        rel = None if change is None or not pri else change / pri
        result[kpi] = {
            "current": cur,
            "prior": pri,
            "change": change,
            "relative_change": rel,
            "kind": meta["kind"],
            "meaningful": is_meaningful_change(kpi, cur, pri),
        }
    return result
