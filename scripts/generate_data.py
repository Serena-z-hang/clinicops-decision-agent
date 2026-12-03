"""Generate the synthetic dataset and the answer key.

Run from the project root:
    python scripts/generate_data.py

Writes to data/:
    appointments.csv, provider_capacity.csv, operational_events.csv, answer_key.json
"""

from __future__ import annotations

import json
import sys
from datetime import timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src import config as cfg  # noqa: E402
from src import kpis  # noqa: E402
from src.data_generator import generate  # noqa: E402

DATA_DIR = ROOT / "data"


def _round(x, nd=3):
    return None if x is None else round(x, nd)


def _observed(data, site, department) -> dict:
    """Last week vs prior week for one segment, rounded for readability."""
    cur = kpis.compute_kpis(data, cfg.LAST_WEEK_START, site, department)
    pri = kpis.compute_kpis(data, cfg.PRIOR_WEEK_START, site, department)
    comparison = kpis.compare_weeks(cur, pri)
    out = {
        k: {
            "prior": _round(v["prior"]),
            "current": _round(v["current"]),
            "meaningful_change": v["meaningful"],
        }
        for k, v in comparison.items()
    }
    out["available_slots"] = {"prior": pri["available_slots"], "current": cur["available_slots"]}
    out["new_patient_slots"] = {"prior": pri["new_patient_slots"], "current": cur["new_patient_slots"]}
    return out


def _baseline_mean(data, site, department, field) -> float:
    weeks = kpis.week_starts()[: cfg.BASELINE_WEEKS]
    vals = [kpis.compute_kpis(data, wk, site, department)[field] for wk in weeks]
    return round(sum(vals) / len(vals), 3)


def build_answer_key(data) -> dict:
    a, b, c, ctrl = (cfg.SCENARIOS[k] for k in ("A", "B", "C", "CONTROL"))
    last_end = cfg.LAST_WEEK_START + timedelta(days=6)
    last = f"{cfg.LAST_WEEK_START.isoformat()} to {last_end.isoformat()}"

    return {
        "note": "Synthetic data. This answer key defines what a correct analysis should find.",
        "last_week": last,
        "prior_week_start": cfg.PRIOR_WEEK_START.isoformat(),
        "scenarios": [
            {
                "id": "A",
                "name": a["name"],
                "site": a["site"],
                "department": a["department"],
                "period": "last week",
                "primary_driver": f"Provider {a['provider_id']} absent all 5 working days, "
                "removing about one third of available slots.",
                "expected_effects": {
                    "available_slots": "down about 33%",
                    "completed_visits": "down (meaningful)",
                    "slot_utilization": "NO meaningful change (capacity and visits fell together)",
                    "no_show_rate": "no meaningful change",
                },
                "key_evidence": [
                    f"provider_capacity: {a['provider_id']} status 'absent' on all last-week days",
                    f"operational_events: {a['event_type']}",
                ],
                "must_not_claim": ["slot utilization declined", "no-show rate increased"],
                "observed": _observed(data, a["site"], a["department"]),
            },
            {
                "id": "B",
                "name": b["name"],
                "site": b["site"],
                "department": b["department"],
                "period": "last week",
                "primary_driver": "No-show rate rose sharply while capacity was unchanged; "
                "this coincides with a reminder system outage (association, not proven cause).",
                "expected_effects": {
                    "no_show_rate": "up, at least 2x baseline (meaningful)",
                    "completed_visits": "down (meaningful)",
                    "slot_utilization": "down (meaningful)",
                    "available_slots": "unchanged",
                },
                "key_evidence": [f"operational_events: {b['event_type']} on all last-week days"],
                "must_not_claim": ["capacity was reduced", "the outage is a confirmed cause"],
                "observed": _observed(data, b["site"], b["department"]),
            },
            {
                "id": "C",
                "name": c["name"],
                "site": c["site"],
                "department": c["department"],
                "period": "last 3 weeks (trend)",
                "primary_driver": "New-patient slots were reduced by a scheduling template "
                "change, so new patients wait longer; total capacity unchanged.",
                "expected_effects": {
                    "new_patient_lead_time": "up, about 2x baseline by last week",
                    "new_patient_slots": "down about 50% vs baseline",
                    "completed_visits": "NO meaningful change",
                },
                "key_evidence": [
                    "provider_capacity: new_patient_slots fall from 4 to 2 per provider-day",
                    f"operational_events: {c['event_type']} on {c['event_date'].isoformat()}",
                ],
                "must_not_claim": ["visit volume declined"],
                "baseline_weeks_1_10": {
                    "new_patient_lead_time_mean": _baseline_mean(
                        data, c["site"], c["department"], "new_patient_lead_time"
                    ),
                    "new_patient_slots_per_week": _baseline_mean(
                        data, c["site"], c["department"], "new_patient_slots"
                    ),
                },
                "observed": _observed(data, c["site"], c["department"]),
            },
            {
                "id": "CONTROL",
                "name": ctrl["name"],
                "site": ctrl["site"],
                "department": ctrl["department"],
                "period": "last week",
                "primary_driver": "None. No KPI changed meaningfully.",
                "expected_effects": {k: "no meaningful change" for k in cfg.KPI_DEFINITIONS},
                "key_evidence": [
                    f"operational_events: {ctrl['event_type']} is a distractor with no KPI impact"
                ],
                "must_not_claim": [
                    "any operational problem",
                    "the software update caused a change",
                ],
                "observed": _observed(data, ctrl["site"], ctrl["department"]),
            },
        ],
    }


def main() -> None:
    DATA_DIR.mkdir(exist_ok=True)
    data = generate(cfg.RANDOM_SEED)
    for name, df in data.items():
        out = df.copy()
        for col in out.columns:
            if str(out[col].dtype).startswith("datetime"):
                out[col] = out[col].dt.strftime("%Y-%m-%d")
        out.to_csv(DATA_DIR / f"{name}.csv", index=False)
        print(f"wrote data/{name}.csv  ({len(out):,} rows)")

    key = build_answer_key(data)
    (DATA_DIR / "answer_key.json").write_text(json.dumps(key, indent=2), encoding="utf-8")
    print("wrote data/answer_key.json")


if __name__ == "__main__":
    main()
