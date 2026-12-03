"""Synthetic data generator for a fictional outpatient clinic network.

Produces three tables:
  - appointments:      one row per booked appointment
  - provider_capacity: one row per provider per working day
  - operational_events: dated events (some cause scenarios, one is a distractor)

Design choices
--------------
* Low, controlled noise. Counts come from daily rates with small random
  jitter, converted to whole numbers with *error-diffusion rounding* (the
  rounding remainder is carried forward within each clinic segment). This keeps
  normal weeks stable, so the planted scenarios are the only meaningful changes
  and the answer key stays valid.
* Simplification: when a provider is absent, no appointments exist for them
  that day (we do not model rescheduling).
"""

from __future__ import annotations

import math
from datetime import date, timedelta

import numpy as np
import pandas as pd

from src import config as cfg


def _week_start(d: date) -> date:
    return d - timedelta(days=d.weekday())


class _CarryRounder:
    """Error-diffusion rounding: carries each rounding remainder forward.

    Over many days the running total of rounded counts stays within 1 of the
    running total of expected counts, so weekly totals are very stable.
    """

    def __init__(self) -> None:
        self._carry: dict[tuple, float] = {}

    def __call__(self, key: tuple, x: float) -> int:
        total = x + self._carry.get(key, 0.0)
        n = math.floor(total)
        self._carry[key] = total - n
        return int(n)


def _clip(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, x))


def _working_days() -> list[date]:
    days = []
    d = cfg.DATA_START
    while d <= cfg.DATA_END:
        if d.weekday() < 5:  # Monday-Friday
            days.append(d)
        d += timedelta(days=1)
    return days


def generate(seed: int = cfg.RANDOM_SEED) -> dict[str, pd.DataFrame]:
    """Generate all tables. Same seed -> identical data."""
    rng = np.random.default_rng(seed)
    base = cfg.BASELINE
    sc_a, sc_b, sc_c = cfg.SCENARIOS["A"], cfg.SCENARIOS["B"], cfg.SCENARIOS["C"]

    rounder = _CarryRounder()
    capacity_rows: list[dict] = []
    appointment_rows: list[dict] = []
    appt_counter = 0

    for day in _working_days():
        wk = _week_start(day)
        for site in cfg.SITES:
            for dept in cfg.DEPARTMENTS:
                segment = (site, dept)
                c_override = (
                    sc_c["weekly_overrides"].get(wk)
                    if segment == (sc_c["site"], sc_c["department"])
                    else None
                )
                b_active = segment == (sc_b["site"], sc_b["department"]) and day in sc_b["dates"]

                for i in range(1, cfg.PROVIDERS_PER_SEGMENT + 1):
                    pid = cfg.provider_id(site, dept, i)
                    absent = pid == sc_a["provider_id"] and day in sc_a["dates"]

                    if absent:
                        available, new_slots = 0, 0
                    else:
                        available = cfg.SLOTS_PER_PROVIDER_DAY
                        new_slots = (
                            c_override["new_patient_slots"]
                            if c_override
                            else cfg.NEW_PATIENT_SLOTS_PER_PROVIDER_DAY
                        )

                    capacity_rows.append(
                        {
                            "date": day,
                            "site": site,
                            "department": dept,
                            "provider_id": pid,
                            "available_slots": available,
                            "new_patient_slots": new_slots,
                            "provider_availability_status": "absent" if absent else "available",
                        }
                    )
                    if absent:
                        continue

                    # --- bookings -------------------------------------------------
                    fill = _clip(rng.normal(base["fill_rate"], base["fill_sd"]), 0.80, 1.0)
                    return_slots = available - new_slots
                    n_new = min(new_slots, rounder((site, dept, "new"), new_slots * fill))
                    n_ret = min(return_slots, rounder((site, dept, "ret"), return_slots * fill))
                    patient_types = ["new"] * n_new + ["returning"] * n_ret
                    n_booked = len(patient_types)
                    if n_booked == 0:
                        continue

                    # --- statuses -------------------------------------------------
                    p_cancel = _clip(rng.normal(base["cancel_rate"], base["cancel_sd"]), 0.0, 0.2)
                    n_cancel = rounder((site, dept, "cancel"), n_booked * p_cancel)
                    ns_mean = sc_b["no_show_rate"] if b_active else base["no_show_rate"]
                    p_no_show = _clip(rng.normal(ns_mean, base["no_show_sd"]), 0.0, 0.5)
                    n_no_show = rounder((site, dept, "no_show"), (n_booked - n_cancel) * p_no_show)
                    n_completed = n_booked - n_cancel - n_no_show
                    statuses = (
                        ["cancelled"] * n_cancel
                        + ["no_show"] * n_no_show
                        + ["completed"] * n_completed
                    )
                    statuses = list(rng.permutation(statuses))

                    # --- lead times -----------------------------------------------
                    new_lo, new_hi = (
                        c_override["new_lead_days"] if c_override else base["new_lead_days"]
                    )
                    ret_lo, ret_hi = base["return_lead_days"]

                    for ptype, status in zip(patient_types, statuses):
                        if ptype == "new":
                            lead = int(rng.integers(new_lo, new_hi + 1))
                        else:
                            lead = int(rng.integers(ret_lo, ret_hi + 1))
                        appt_counter += 1
                        appointment_rows.append(
                            {
                                "appointment_id": f"A{appt_counter:06d}",
                                "site": site,
                                "department": dept,
                                "request_date": day - timedelta(days=lead),
                                "appointment_date": day,
                                "patient_type": ptype,
                                "appointment_status": str(status),
                                "provider_id": pid,
                            }
                        )

    events = _build_events()

    appointments = pd.DataFrame(appointment_rows)
    capacity = pd.DataFrame(capacity_rows)
    for df, cols in (
        (appointments, ["request_date", "appointment_date"]),
        (capacity, ["date"]),
        (events, ["date"]),
    ):
        for col in cols:
            df[col] = pd.to_datetime(df[col])

    return {"appointments": appointments, "provider_capacity": capacity, "operational_events": events}


def _build_events() -> pd.DataFrame:
    rows = []
    for key in ("A", "B"):
        sc = cfg.SCENARIOS[key]
        for d in sc["dates"]:
            rows.append(
                {
                    "date": d,
                    "site": sc["site"],
                    "department": sc["department"],
                    "event_type": sc["event_type"],
                    "event_description": sc["event_description"],
                }
            )
    for key in ("C", "CONTROL"):
        sc = cfg.SCENARIOS[key]
        rows.append(
            {
                "date": sc["event_date"],
                "site": sc["site"],
                "department": sc["department"],
                "event_type": sc["event_type"],
                "event_description": sc["event_description"],
            }
        )
    return pd.DataFrame(rows).sort_values("date").reset_index(drop=True)
