"""Weekly Operations Review: a one-click, network-wide summary for the
weekly ops meeting. Fully deterministic (no LLM): it reuses the anomaly
scan, the rule-based diagnosis and the simulator, so it is fast and every
number is reproducible.

Outputs Markdown (for GitHub / notes) and a styled HTML page that can be
printed to PDF from the browser.
"""

from __future__ import annotations

import html
from datetime import timedelta

from src import config as cfg
from src import decision, kpis, tools
from src.tools import EvidenceStore


def _money(x: float) -> str:
    return f"-${abs(round(x)):,}" if x < 0 else f"${round(x):,}"


def _kpi_row(label: str, prior, current, unit: str, kind: str) -> dict:
    if kind == "rate":
        p, c = round(100 * prior, 1), round(100 * current, 1)
        delta = f"{c - p:+.1f} pp"
        fmt = lambda v: f"{v}%"  # noqa: E731
    elif kind == "days":
        p, c = round(prior, 1), round(current, 1)
        delta = f"{c - p:+.1f} days"
        fmt = lambda v: f"{v} days"  # noqa: E731
    else:
        p, c = prior, current
        delta = f"{c - p:+,}"
        fmt = lambda v: f"{v:,}"  # noqa: E731
    return {"kpi": label, "prior": fmt(p), "current": fmt(c), "change": delta}


def build_weekly_review(data: dict, decisions: list[dict] | None = None) -> dict:
    """Collect everything the weekly review needs into one dict."""
    cur = kpis.compute_kpis(data, cfg.LAST_WEEK_START)
    pri = kpis.compute_kpis(data, cfg.PRIOR_WEEK_START)
    network = [
        _kpi_row(meta["label"], pri[k], cur[k], "", meta["kind"])
        for k, meta in cfg.KPI_DEFINITIONS.items()
    ]

    scan = tools.scan_anomalies(data)["anomalies"]
    segments: dict[tuple, list] = {}
    for a in scan:  # already ranked by severity
        segments.setdefault((a["site"], a["department"]), []).append(a)

    flagged = []
    for (site, dept), items in segments.items():
        plan = decision.plan_and_simulate(data, EvidenceStore(), site, dept)
        primary = plan["primary_driver"]
        flagged.append({
            "site": site,
            "department": dept,
            "changes": [
                f"{a['kpi_label']}: {a['prior_week']}% → {a['last_week']}%" if a["unit"] == "%"
                else f"{a['kpi_label']}: {a['prior_week']} → {a['last_week']} {a['unit']}" for a in items
            ],
            "driver": primary["label"] if primary else "No driver identified",
            "driver_detail": decision_detail(primary),
            "revenue_at_risk": plan["diagnosis"].get("revenue_at_risk_per_week", 0),
            "options": [
                {
                    "name": o["option"],
                    "visits_recovered": o["impact"]["visits_recovered"],
                    "lead_time": f"{o['current']['new_patient_lead_time_days']} → "
                                 f"{o['projected']['new_patient_lead_time_days']} days",
                    "net_impact": o["financials"]["net_impact_per_week"],
                    "trade_off": o["cost_note"],
                }
                for o in plan["options"]
            ],
            "is_access": bool(primary and primary["driver"] == "new_patient_access"),
        })

    flagged_keys = set(segments)
    normal = [f"{s} / {d}" for s in cfg.SITES for d in cfg.DEPARTMENTS if (s, d) not in flagged_keys]
    end = cfg.LAST_WEEK_START + timedelta(days=6)
    return {
        "title": "ClinicOps Weekly Operations Review",
        "week": f"{cfg.LAST_WEEK_START:%b %d} – {end:%b %d, %Y}",
        "network": network,
        "flagged": flagged,
        "normal": normal,
        "decisions": decisions or [],
        "finance_note": cfg.FINANCE["label"],
    }


def decision_detail(primary: dict | None) -> str:
    if not primary:
        return ""
    from src.brief import DRIVER_SENTENCES  # local import avoids a cycle at module load

    return DRIVER_SENTENCES[primary["driver"]].format(**primary)


# ---------------------------------------------------------------------------
# Renderers
# ---------------------------------------------------------------------------
def render_markdown(r: dict) -> str:
    out = [f"# {r['title']}", f"**Week:** {r['week']}  ", "_Synthetic data · educational demo · operations only_", ""]
    out += ["## Network KPIs", "", "| KPI | Prior week | Last week | Change |", "|---|---|---|---|"]
    out += [f"| {k['kpi']} | {k['prior']} | {k['current']} | {k['change']} |" for k in r["network"]]
    out += ["", f"## Flagged segments ({len(r['flagged'])})", ""]
    for i, f in enumerate(r["flagged"], 1):
        out.append(f"### {i}. {f['site']} / {f['department']}: {f['driver']}")
        out.append("- **What changed:** " + "; ".join(f["changes"]))
        out.append(f"- **Likely driver:** {f['driver_detail']}")
        if f["revenue_at_risk"]:
            out.append(f"- **Weekly visit revenue at risk:** {_money(f['revenue_at_risk'])} (illustrative)")
        out.append("- **Options (simulated):**")
        for o in f["options"]:
            effect = o["lead_time"] if f["is_access"] else f"{o['visits_recovered']:+} visits"
            out.append(f"  - {o['name']}: {effect}; est. net {_money(o['net_impact'])}/week. {o['trade_off']}")
        out.append("")
    out += ["## No meaningful change", "", ", ".join(r["normal"]) or "None", ""]
    if r["decisions"]:
        out += ["## Decisions recorded", ""]
        out += [f"- {d['time']} · {d['segment']}: **{d['option']}**. {d.get('note') or ''}" for d in r["decisions"]]
        out.append("")
    out += ["---", f"_{r['finance_note']} Projections are planning estimates based on last week, not forecasts._"]
    return "\n".join(out)


CSS = """
body{font-family:-apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif;color:#0f172a;max-width:900px;margin:32px auto;padding:0 24px;line-height:1.5}
header{border-bottom:3px solid #0f766e;padding-bottom:12px;margin-bottom:24px}
h1{margin:0;font-size:26px} .sub{color:#475569;font-size:14px}
h2{color:#0f766e;font-size:18px;margin-top:28px}
table{border-collapse:collapse;width:100%;font-size:14px} th,td{border-bottom:1px solid #e2e8f0;padding:8px;text-align:left}
th{background:#f1f5f9}
.card{border:1px solid #e2e8f0;border-left:5px solid #dc2626;border-radius:8px;padding:14px 18px;margin:14px 0}
.card h3{margin:0 0 6px 0;font-size:16px} .muted{color:#64748b;font-size:13px}
.tag{display:inline-block;background:#ccfbf1;color:#115e59;border-radius:999px;padding:2px 10px;font-size:12px;margin-right:6px}
footer{margin-top:32px;color:#64748b;font-size:12px;border-top:1px solid #e2e8f0;padding-top:10px}
@media print{body{margin:0}}
"""


def render_html(r: dict) -> str:
    e = html.escape
    rows = "".join(
        f"<tr><td>{e(k['kpi'])}</td><td>{e(k['prior'])}</td><td>{e(k['current'])}</td><td>{e(k['change'])}</td></tr>"
        for k in r["network"]
    )
    cards = []
    for i, f in enumerate(r["flagged"], 1):
        opt_rows = []
        for o in f["options"]:
            effect = o["lead_time"] if f["is_access"] else f"{o['visits_recovered']:+} visits"
            opt_rows.append(
                f"<tr><td>{e(o['name'])}</td><td>{e(effect)}</td>"
                f"<td>{e(_money(o['net_impact']))}/wk</td><td class='muted'>{e(o['trade_off'])}</td></tr>"
            )
        opts = "".join(opt_rows)
        risk = (f"<span class='tag'>Revenue at risk {e(_money(f['revenue_at_risk']))}/wk (illustrative)</span>"
                if f["revenue_at_risk"] else "")
        cards.append(
            f"<div class='card'><h3>{i}. {e(f['site'])} / {e(f['department'])}: {e(f['driver'])}</h3>"
            f"<div>{risk}</div><p><b>What changed:</b> {e('; '.join(f['changes']))}<br>"
            f"<b>Likely driver:</b> {e(f['driver_detail'])}</p>"
            f"<table><tr><th>Option (simulated)</th><th>Projected effect</th><th>Est. net impact</th><th>Trade-off</th></tr>{opts}</table></div>"
        )
    decisions = ""
    if r["decisions"]:
        items = "".join(
            f"<li>{e(d['time'])} · {e(d['segment'])}: <b>{e(d['option'])}</b>. {e(d.get('note') or '')}</li>"
            for d in r["decisions"]
        )
        decisions = f"<h2>Decisions recorded</h2><ul>{items}</ul>"
    return (
        f"<!DOCTYPE html><html><head><meta charset='utf-8'><title>{e(r['title'])}</title><style>{CSS}</style></head><body>"
        f"<header><h1>{e(r['title'])}</h1><div class='sub'>Week of {e(r['week'])} · "
        f"synthetic data · educational demo · operations only</div></header>"
        f"<h2>Network KPIs</h2><table><tr><th>KPI</th><th>Prior week</th><th>Last week</th><th>Change</th></tr>{rows}</table>"
        f"<h2>Flagged segments ({len(r['flagged'])})</h2>{''.join(cards)}"
        f"<h2>No meaningful change</h2><p>{e(', '.join(r['normal']) or 'None')}</p>{decisions}"
        f"<footer>{e(r['finance_note'])} Projections are planning estimates based on last week, not forecasts. "
        f"Generated by ClinicOps Decision Agent.</footer></body></html>"
    )
