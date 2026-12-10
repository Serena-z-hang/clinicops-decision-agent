"""What-if simulator for operational interventions (deterministic, no LLM).

This is a transparent PLANNING ESTIMATE, not a forecast. It takes last week's
observed numbers for one clinic segment and asks: "if we pull lever X, what
would last week have looked like?" Every assumption is returned with the
result so the UI and the Decision Brief can show it.

Levers
------
add_slots        extra provider slots per week (e.g., a float provider)
add_new_slots    extra slots reserved for new patients (adds capacity)
shift_to_new     return-visit slots converted to new-patient slots (no new capacity)
no_show_target   assumed no-show rate after the intervention (e.g., reminders restored)
overbook_pct     extra bookings as a share of capacity, to absorb expected no-shows
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

from src import config as cfg

SLOTS_PER_SESSION = 8  # one half-day provider session


@dataclass
class SegmentState:
    """Observed numbers for one segment and week, plus baseline references."""

    site: str
    department: str
    available_slots: int
    booked: int
    cancelled: int
    no_shows: int
    completed: int
    new_patient_slots: int
    new_patient_lead_time: float
    baseline_no_show_rate: float
    baseline_fill_rate: float
    baseline_new_patient_lead_time: float

    @property
    def no_show_rate(self) -> float:
        occurred = self.completed + self.no_shows
        return self.no_shows / occurred if occurred else 0.0

    @property
    def fill_rate(self) -> float:
        return self.booked / self.available_slots if self.available_slots else self.baseline_fill_rate

    @property
    def cancel_rate(self) -> float:
        return self.cancelled / self.booked if self.booked else 0.0


def state_from_kpis(current: dict, baseline: dict) -> SegmentState:
    """Build a SegmentState from kpis.compute_kpis() output and tools.baseline_kpis()."""
    base_fill = baseline["booked"] / baseline["available_slots"] if baseline["available_slots"] else 0.9
    return SegmentState(
        site=current["site"],
        department=current["department"],
        available_slots=current["available_slots"],
        booked=current["booked"],
        cancelled=current["cancelled"],
        no_shows=current["no_shows"],
        completed=current["completed_visits"],
        new_patient_slots=current["new_patient_slots"],
        new_patient_lead_time=current["new_patient_lead_time"] or baseline["new_patient_lead_time"],
        baseline_no_show_rate=baseline["no_show_rate"],
        baseline_fill_rate=base_fill,
        baseline_new_patient_lead_time=baseline["new_patient_lead_time"],
    )


def simulate(
    state: SegmentState,
    add_slots: int = 0,
    add_new_slots: int = 0,
    shift_to_new: int = 0,
    no_show_target: float | None = None,
    overbook_pct: float = 0.0,
    staff_hours: float = 0.0,
    revenue_per_visit: float | None = None,
    provider_session_cost: float | None = None,
    staff_hour_cost: float | None = None,
) -> dict:
    """Project last week's KPIs under the given levers.

    staff_hours: extra staff time the intervention needs per week (e.g., manual calls).
    The three money arguments default to the illustrative values in config.FINANCE.
    """
    if min(add_slots, add_new_slots, shift_to_new) < 0 or overbook_pct < 0:
        raise ValueError("Levers must be non-negative.")
    return_slots = state.available_slots - state.new_patient_slots
    shift_to_new = min(shift_to_new, return_slots)

    fill = state.fill_rate if state.available_slots else state.baseline_fill_rate
    ns_rate = state.no_show_rate if no_show_target is None else no_show_target

    capacity = state.available_slots + add_slots + add_new_slots
    extra_capacity = add_slots + add_new_slots
    bookings = min(capacity, state.booked + extra_capacity * fill) + overbook_pct * capacity
    occurred = bookings * (1 - state.cancel_rate)
    shows = occurred * (1 - ns_rate)
    completed = min(capacity, shows)
    overflow = max(0.0, shows - capacity)

    new_slots_after = state.new_patient_slots + shift_to_new + add_new_slots
    if new_slots_after > 0 and state.new_patient_slots > 0:
        lead_after = state.new_patient_lead_time * state.new_patient_slots / new_slots_after
        lead_after = max(lead_after, state.baseline_new_patient_lead_time)
        if new_slots_after == state.new_patient_slots:
            lead_after = state.new_patient_lead_time
    else:
        lead_after = state.new_patient_lead_time

    fin = cfg.FINANCE
    rpv = revenue_per_visit if revenue_per_visit is not None else fin["revenue_per_visit"].get(
        state.department, fin["default_revenue_per_visit"])
    session_cost = provider_session_cost if provider_session_cost is not None else fin["provider_session_cost"]
    hour_cost = staff_hour_cost if staff_hour_cost is not None else fin["staff_hour_cost"]
    sessions = extra_capacity / SLOTS_PER_SESSION

    current = {
        "completed_visits": state.completed,
        "no_show_rate_pct": round(100 * state.no_show_rate, 1),
        "slot_utilization_pct": round(100 * state.completed / state.available_slots, 1) if state.available_slots else None,
        "new_patient_lead_time_days": round(state.new_patient_lead_time, 1),
    }
    projected = {
        "completed_visits": round(completed),
        "no_show_rate_pct": round(100 * ns_rate, 1),
        "slot_utilization_pct": round(100 * completed / capacity, 1) if capacity else None,
        "new_patient_lead_time_days": round(lead_after, 1),
    }
    visits_recovered = projected["completed_visits"] - current["completed_visits"]
    revenue = round(visits_recovered * rpv)
    direct_cost = round(sessions * session_cost + staff_hours * hour_cost)
    financials = {
        "revenue_recovered_per_week": revenue,
        "direct_cost_per_week": direct_cost,
        "net_impact_per_week": revenue - direct_cost,
        "assumptions": {
            "revenue_per_visit": rpv,
            "provider_session_cost": session_cost,
            "staff_hour_cost": hour_cost,
            "staff_hours_per_week": round(staff_hours, 1),
        },
        "label": fin["label"],
    }
    return {
        "segment": f"{state.site} / {state.department}",
        "levers": {
            "add_slots": add_slots,
            "add_new_slots": add_new_slots,
            "shift_to_new": shift_to_new,
            "no_show_target_pct": None if no_show_target is None else round(100 * no_show_target, 1),
            "overbook_pct": round(100 * overbook_pct, 1),
        },
        "current": current,
        "projected": projected,
        "financials": financials,
        "impact": {
            "visits_recovered": visits_recovered,
            "lead_time_change_days": round(projected["new_patient_lead_time_days"] - current["new_patient_lead_time_days"], 1),
            "extra_provider_sessions": round(extra_capacity / SLOTS_PER_SESSION, 1),
            "return_visit_slots_lost": shift_to_new,
            "expected_overflow_patients": round(overflow, 1),
        },
        "assumptions": [
            "Planning estimate based on last week's observed numbers, not a forecast.",
            f"New capacity fills at last week's booking rate ({round(100 * fill, 1)}%).",
            f"Advance-cancellation rate stays at {round(100 * state.cancel_rate, 1)}%.",
            "New-patient demand is constant; lead time scales inversely with new-patient "
            "slots and cannot fall below the baseline lead time "
            f"({round(state.baseline_new_patient_lead_time, 1)} days).",
            f"One provider session = {SLOTS_PER_SESSION} slots.",
            f"Dollar figures use illustrative assumptions: ${rpv:,.0f} revenue per visit, "
            f"${session_cost:,.0f} per provider session, ${hour_cost:,.0f} per staff hour.",
        ],
        "inputs": asdict(state),
    }
