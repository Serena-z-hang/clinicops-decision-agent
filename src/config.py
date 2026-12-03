"""Central configuration for ClinicOps Decision Agent.

Everything that defines the business meaning of the app lives here:
the data window, sites/departments, KPI definitions, change thresholds,
and the planted synthetic scenarios. Other modules import from this file
instead of hard-coding values.

All data is 100% synthetic and fictional. No real patients, no PHI.
"""

from __future__ import annotations

from datetime import date, timedelta

# ---------------------------------------------------------------------------
# Data window
# ---------------------------------------------------------------------------
# Weeks run Monday-Sunday. "Last week" is always relative to DATA_END,
# never to today's date (the dataset is fixed).
DATA_START = date(2026, 8, 31)  # Monday of week 1
DATA_END = date(2026, 11, 29)  # Sunday of week 13
N_WEEKS = 13

LAST_WEEK_START = date(2026, 11, 23)
PRIOR_WEEK_START = LAST_WEEK_START - timedelta(days=7)
BASELINE_WEEKS = 10  # weeks 1-10 contain no planted scenarios

RANDOM_SEED = 438

# ---------------------------------------------------------------------------
# Network structure
# ---------------------------------------------------------------------------
SITES = ["Site 1", "Site 2", "Site 3"]
DEPARTMENTS = ["Pediatrics", "Primary Care"]
DEPT_CODES = {"Pediatrics": "PED", "Primary Care": "PC"}
PROVIDERS_PER_SEGMENT = 3

SLOTS_PER_PROVIDER_DAY = 16
NEW_PATIENT_SLOTS_PER_PROVIDER_DAY = 4  # remaining slots are return visits

APPOINTMENT_STATUSES = ("completed", "no_show", "cancelled")
PATIENT_TYPES = ("new", "returning")


def provider_id(site: str, department: str, index: int) -> str:
    """Build a provider ID such as 'S2-PED-P2'."""
    site_num = site.split()[-1]
    return f"S{site_num}-{DEPT_CODES[department]}-P{index}"


# ---------------------------------------------------------------------------
# Baseline behaviour (weeks without scenarios)
# ---------------------------------------------------------------------------
BASELINE = {
    "fill_rate": 0.92,  # share of available slots that get booked
    "fill_sd": 0.01,
    "cancel_rate": 0.06,  # share of booked appointments cancelled in advance
    "cancel_sd": 0.005,
    "no_show_rate": 0.09,  # no_show / (completed + no_show)
    "no_show_sd": 0.005,
    "new_lead_days": (6, 8),  # inclusive range, days from request to visit
    "return_lead_days": (7, 21),
}

# ---------------------------------------------------------------------------
# Illustrative financial assumptions (NOT real hospital data). Shown in the UI
# and adjustable on the What-if page. Used only to translate visits and
# provider time into a common unit (dollars per week).
# ---------------------------------------------------------------------------
FINANCE = {
    "revenue_per_visit": {"Pediatrics": 165, "Primary Care": 185},  # avg net revenue per completed visit
    "default_revenue_per_visit": 175,
    "provider_session_cost": 1100,  # one half-day float-provider session
    "staff_hour_cost": 32,  # fully loaded front-desk/staff hour
    "label": "Illustrative assumptions for demonstration only, not real financial data.",
}

# ---------------------------------------------------------------------------
# KPI definitions (single source of truth; also shown in the UI)
# ---------------------------------------------------------------------------
KPI_DEFINITIONS = {
    "completed_visits": {
        "label": "Completed Visits",
        "kind": "count",
        "definition": "Number of appointments with status 'completed' "
        "whose appointment_date falls in the period.",
    },
    "no_show_rate": {
        "label": "No-Show Rate",
        "kind": "rate",
        "definition": "no_show / (completed + no_show). Appointments cancelled "
        "in advance are excluded from the denominator.",
    },
    "slot_utilization": {
        "label": "Slot Utilization",
        "kind": "rate",
        "definition": "completed visits / available provider slots. "
        "Note: when capacity falls, utilization can stay flat or rise.",
    },
    "new_patient_lead_time": {
        "label": "New Patient Lead Time (days)",
        "kind": "days",
        "definition": "Mean days between request_date and appointment_date for "
        "new-patient appointments that occurred (completed or no_show), "
        "grouped by the week of the appointment_date.",
    },
}

# A change is "meaningful" if it crosses these thresholds.
THRESHOLDS = {
    "relative": 0.10,  # counts and days: |relative change| >= 10%
    "rate_pp": 0.03,  # rates: |change| >= 3 percentage points
}

# ---------------------------------------------------------------------------
# Planted scenarios (the answer key is generated from these)
# ---------------------------------------------------------------------------
_last_week_days = [LAST_WEEK_START + timedelta(days=i) for i in range(5)]

SCENARIOS = {
    "A": {
        "name": "Provider capacity reduction",
        "site": "Site 2",
        "department": "Pediatrics",
        "provider_id": "S2-PED-P2",
        "dates": _last_week_days,
        "event_type": "provider_absence",
        "event_description": "Provider S2-PED-P2 unavailable (planned leave).",
    },
    "B": {
        "name": "Appointment reminder failure",
        "site": "Site 1",
        "department": "Primary Care",
        "dates": _last_week_days,
        "no_show_rate": 0.24,
        "event_type": "reminder_system_outage",
        "event_description": "Automated SMS appointment reminder system outage.",
    },
    "C": {
        "name": "New patient access bottleneck",
        "site": "Site 3",
        "department": "Pediatrics",
        # week_start -> overrides applied to every provider-day in that week
        "weekly_overrides": {
            date(2026, 11, 9): {"new_patient_slots": 3, "new_lead_days": (9, 13)},
            date(2026, 11, 16): {"new_patient_slots": 2, "new_lead_days": (12, 16)},
            date(2026, 11, 23): {"new_patient_slots": 2, "new_lead_days": (14, 18)},
        },
        "event_date": date(2026, 11, 9),
        "event_type": "scheduling_template_change",
        "event_description": "Scheduling template changed: some new-patient slots "
        "converted to return-visit slots.",
    },
    "CONTROL": {
        "name": "Normal operations (control)",
        "site": "Site 3",
        "department": "Primary Care",
        # A distractor event with no operational impact. The agent should NOT
        # blame it for anything, because no KPI moved.
        "event_date": LAST_WEEK_START + timedelta(days=1),
        "event_type": "software_update",
        "event_description": "Minor EHR software update installed overnight "
        "(no downtime reported).",
    },
}
