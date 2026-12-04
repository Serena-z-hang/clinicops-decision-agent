"""Rule-based diagnosis and intervention playbook (the 'decide' route).

Why rules instead of the LLM here?
Smoke tests showed the course model is reliable at calling tools but not at
classification. Choosing *which* interventions to consider is a
classification step, so it is done by transparent rules. The LLM then
explains the trade-offs between simulated options, and a human decides.
"""

from __future__ import annotations

from src import config as cfg
from src import kpis
from src.simulator import SLOTS_PER_SESSION, simulate, state_from_kpis
from src.tools import EvidenceStore, baseline_kpis

# Which driver each playbook option belongs to (used by the agent's simulate tool).
OPTION_DRIVER = {
    "backfill_full": "capacity_reduction", "backfill_partial": "capacity_reduction",
    "no_action_monitor": "capacity_reduction",
    "restore_reminders": "no_show_spike", "manual_reminder_calls": "no_show_spike",
    "targeted_overbooking": "no_show_spike",
    "restore_template": "new_patient_access", "partial_template_restore": "new_patient_access",
    "add_new_patient_sessions": "new_patient_access",
}

DRIVER_LABELS = {
    "capacity_reduction": "Provider capacity reduction",
    "no_show_spike": "No-show rate increase",
    "new_patient_access": "New-patient access bottleneck",
}


def diagnose(data: dict, site: str, department: str) -> list[dict]:
    """Detect likely drivers for one segment from KPI patterns.

    Returns a list (possibly empty) of drivers with the numbers behind them.
    """
    cur = kpis.compute_kpis(data, cfg.LAST_WEEK_START, site, department)
    pri = kpis.compute_kpis(data, cfg.PRIOR_WEEK_START, site, department)
    base = baseline_kpis(data, site, department)
    drivers = []

    lost = pri["available_slots"] - cur["available_slots"]
    if pri["available_slots"] and lost / pri["available_slots"] >= cfg.THRESHOLDS["relative"]:
        drivers.append(
            {
                "driver": "capacity_reduction",
                "label": DRIVER_LABELS["capacity_reduction"],
                "slots_lost": lost,
                "slots_lost_pct": round(100 * lost / pri["available_slots"], 1),
                "provider_absent_days": cur["providers_absent_days"],
                "severity": lost / pri["available_slots"],
            }
        )

    ns_jump = cur["no_show_rate"] - base["no_show_rate"]
    if ns_jump >= cfg.THRESHOLDS["rate_pp"]:
        drivers.append(
            {
                "driver": "no_show_spike",
                "label": DRIVER_LABELS["no_show_spike"],
                "no_show_rate_pct": round(100 * cur["no_show_rate"], 1),
                "baseline_no_show_rate_pct": round(100 * base["no_show_rate"], 1),
                "severity": ns_jump / base["no_show_rate"],
            }
        )

    lead_ratio = cur["new_patient_lead_time"] / base["new_patient_lead_time"]
    if lead_ratio >= 1 + 2 * cfg.THRESHOLDS["relative"] and cur["new_patient_slots"] < 0.9 * base["new_patient_slots"]:
        drivers.append(
            {
                "driver": "new_patient_access",
                "label": DRIVER_LABELS["new_patient_access"],
                "new_patient_lead_time_days": round(cur["new_patient_lead_time"], 1),
                "baseline_lead_time_days": round(base["new_patient_lead_time"], 1),
                "new_patient_slots": cur["new_patient_slots"],
                "baseline_new_patient_slots": round(base["new_patient_slots"], 1),
                "severity": lead_ratio - 1,
            }
        )

    drivers.sort(key=lambda d: d["severity"], reverse=True)
    for d in drivers:
        d["severity"] = round(d["severity"], 3)
    return drivers


def candidate_options(driver: dict, data: dict, site: str, department: str) -> list[dict]:
    """Playbook: map a driver to 2-3 interventions with concrete lever values."""
    cur = kpis.compute_kpis(data, cfg.LAST_WEEK_START, site, department)
    base = baseline_kpis(data, site, department)
    kind = driver["driver"]

    if kind == "capacity_reduction":
        lost = driver["slots_lost"]
        return [
            {"id": "backfill_full", "name": "Backfill with float-provider sessions",
             "levers": {"add_slots": lost},
             "cost_note": f"{round(lost / SLOTS_PER_SESSION, 1)} extra provider sessions"},
            {"id": "backfill_partial", "name": "Partial backfill (half of lost capacity)",
             "levers": {"add_slots": lost // 2},
             "cost_note": f"{round((lost // 2) / SLOTS_PER_SESSION, 1)} extra provider sessions"},
            {"id": "no_action_monitor", "name": "No action (absence is temporary); monitor backlog",
             "levers": {},
             "cost_note": "No extra cost; lost visits are deferred, not recovered"},
        ]
    if kind == "no_show_spike":
        current_rate, base_rate = cur["no_show_rate"], base["no_show_rate"]
        calls_hours = round(cur["booked"] * 4 / 60, 1)  # ~4 minutes per reminder call
        return [
            {"id": "restore_reminders", "name": "Restore automated reminders",
             "levers": {"no_show_target": base_rate},
             "cost_note": "Depends on vendor/IT fix; no clinical capacity needed"},
            {"id": "manual_reminder_calls", "name": "Manual reminder calls until the system is fixed",
             "levers": {"no_show_target": current_rate - 0.5 * (current_rate - base_rate),
                        "staff_hours": calls_hours},
             "cost_note": f"About {calls_hours} staff hours per week (assumes calls close half the gap)"},
            {"id": "targeted_overbooking", "name": "Targeted overbooking (10% of capacity)",
             "levers": {"overbook_pct": 0.10},
             "cost_note": "No extra staff; risk of crowding if more patients show than expected"},
        ]
    if kind == "new_patient_access":
        gap = max(0, round(base["new_patient_slots"]) - cur["new_patient_slots"])
        return [
            {"id": "restore_template", "name": "Restore the previous new-patient template",
             "levers": {"shift_to_new": gap},
             "cost_note": f"{gap} return-visit slots per week converted back to new-patient slots"},
            {"id": "partial_template_restore", "name": "Partial restore (half of the gap)",
             "levers": {"shift_to_new": gap // 2},
             "cost_note": f"{gap // 2} return-visit slots per week converted"},
            {"id": "add_new_patient_sessions", "name": "Add dedicated new-patient sessions",
             "levers": {"add_new_slots": 2 * SLOTS_PER_SESSION},
             "cost_note": "2 extra provider sessions per week; no return-visit slots lost"},
        ]
    return []


def plan_and_simulate(data: dict, store: EvidenceStore, site: str, department: str) -> dict:
    """Diagnose -> pick playbook options -> simulate each -> rank by projected impact.

    Every simulation is registered as evidence so the brief can cite it.
    """
    drivers = diagnose(data, site, department)
    cur = kpis.compute_kpis(data, cfg.LAST_WEEK_START, site, department)
    pri = kpis.compute_kpis(data, cfg.PRIOR_WEEK_START, site, department)
    visits_lost = max(0, pri["completed_visits"] - cur["completed_visits"])
    rpv = cfg.FINANCE["revenue_per_visit"].get(department, cfg.FINANCE["default_revenue_per_visit"])
    diag_record = store.add("diagnose", {"site": site, "department": department}, {
        "drivers": drivers,
        "visits_lost_vs_prior_week": visits_lost,
        "revenue_at_risk_per_week": visits_lost * rpv,
        "revenue_per_visit_assumption": rpv,
        "finance_note": cfg.FINANCE["label"],
    })
    if not drivers:
        return {"diagnosis": diag_record, "primary_driver": None, "options": []}

    primary = drivers[0]
    state = state_from_kpis(cur, baseline_kpis(data, site, department))

    options = []
    for opt in candidate_options(primary, data, site, department):
        sim = simulate(state, **opt["levers"])
        record = store.add(
            "simulate_intervention",
            {"site": site, "department": department, "option": opt["name"]},
            {"option": opt["name"], "cost_note": opt["cost_note"], **sim},
        )
        options.append(record)

    if primary["driver"] == "new_patient_access":
        options.sort(key=lambda o: o["impact"]["lead_time_change_days"])  # most negative first
    else:
        options.sort(key=lambda o: o["impact"]["visits_recovered"], reverse=True)
    return {"diagnosis": diag_record, "primary_driver": primary, "options": options}
