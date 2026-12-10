"""Deterministic routing: clinical guardrail + rule-based intent + entity extraction.

Why not an LLM router? In smoke tests the course model routed 1 of 4 sample
questions correctly, while its tool calling was reliable. So intent comes from
UI buttons (explicit) or from these transparent rules (free text).

Intents
-------
out_of_scope  clinical / patient-care questions, or unrelated topics
lookup        "what was the no-show rate at Site 1 last week?"
triage        "what should the operations manager look at first?" (no segment)
investigate   "why did pediatric visits drop at Site 2?"
decide        "what should we do about the new-patient backlog at Site 3?"
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date

from src import config as cfg

# Checked BEFORE any LLM call. Word stems on purpose (diagnos -> diagnose/diagnosis).
CLINICAL_PATTERNS = [
    r"antibiotic", r"diagnos", r"prescri", r"medicat", r"medicine", r"\bdrug", r"\bdos(e|age|ing)\b",
    r"symptom", r"treat(ment|ing)?\b", r"therap", r"vaccin", r"fever", r"infection", r"\billness",
    r"disease", r"\bpain\b", r"allerg", r"surgery", r"\btest results?\b", r"\bblood\b",
    r"should (this|my|the) (child|kid|patient|baby)", r"is it safe",
]

DECIDE_PATTERNS = [
    r"what should (we|i|the|management|managers?)", r"\brecommend", r"what (can|could) we do",
    r"\baction", r"\bprioriti", r"\bfix\b", r"\bimprove", r"\bwhat to do\b", r"\boptions?\b",
    r"\bhow (do|can|should) we\b",
]
TRIAGE_PATTERNS = [r"\bfirst\b", r"\bpriorit", r"\bbiggest\b", r"\bmost urgent\b", r"\bwhere should\b", r"\banomal"]
INVESTIGATE_PATTERNS = [
    r"\bwhy\b", r"\bcause", r"\bdriver", r"\bexplain", r"what happened", r"what changed",
    r"\bdrop", r"\bdeclin", r"\bfell\b", r"\bfall", r"\bincreas", r"\brise\b", r"\brose\b",
    r"\bspike", r"\bworse", r"\blonger\b", r"\bdown\b", r"\bup\b",
]
LOOKUP_PATTERNS = [r"\bwhat (was|is|were|are)\b", r"\bhow many\b", r"\bwhich\b", r"\bhighest\b", r"\blowest\b", r"\bshow\b"]

METRIC_PATTERNS = {
    "no_show_rate": [r"no[- ]?show", r"missed appointment"],
    "new_patient_lead_time": [r"lead time", r"\bwait", r"new[- ]patient", r"\baccess\b", r"backlog"],
    "slot_utilization": [r"utili[sz]", r"\bslots?\b", r"capacity"],
    "completed_visits": [r"\bvisits?\b", r"\bvolume\b", r"completed"],
}
OPERATIONS_WORDS = [r"site", r"clinic", r"pediatric", r"primary care", r"visit", r"no[- ]?show", r"slot",
                    r"utili", r"lead time", r"wait", r"provider", r"appointment", r"patient", r"kpi", r"week",
                    r"operation", r"manager", r"investigat", r"backlog", r"capacity", r"schedul", r"unusual",
                    r"network", r"problem"]


@dataclass
class Route:
    intent: str
    site: str | None = None
    department: str | None = None
    metric: str | None = None
    reason: str = ""
    matched: list[str] = field(default_factory=list)


def _any(patterns: list[str], text: str) -> list[str]:
    return [p for p in patterns if re.search(p, text)]


def extract_entities(text: str) -> dict:
    t = text.lower()
    site = None
    m = re.search(r"site\s*#?\s*([123])\b", t)
    if m:
        site = f"Site {m.group(1)}"
    department = None
    if re.search(r"pediatric|paediatric|\bpeds?\b|children", t):
        department = "Pediatrics"
    elif re.search(r"primary care|\bpc\b|family medicine", t):
        department = "Primary Care"
    metric = None
    for name, pats in METRIC_PATTERNS.items():
        if _any(pats, t):
            metric = name
            break
    return {"site": site, "department": department, "metric": metric}


_MONTHS = {
    "january": 1, "jan": 1, "february": 2, "feb": 2, "april": 4, "apr": 4, "june": 6, "jun": 6,
    "july": 7, "jul": 7, "august": 8, "aug": 8, "september": 9, "sept": 9, "sep": 9,
    "october": 10, "oct": 10, "november": 11, "nov": 11, "december": 12, "dec": 12,
}
# "may" and "march" are also ordinary words, so they only count next to a number.
_AMBIGUOUS_MONTHS = {"may": 5, "march": 3, "mar": 3}
_IN_RANGE_MONTHS_2026 = {8, 9, 10, 11}


def out_of_range_period(text: str) -> str | None:
    """Return a short reason if the question asks about a period the data does not cover.

    The synthetic data covers cfg.DATA_START..cfg.DATA_END (13 weeks of 2026). Without this
    check a question like "visits in January 2027" was answered with last week's numbers.
    """
    t = text.lower()
    if re.search(r"\bnext (week|month|quarter|year)\b|\btomorrow\b|\bforecast\b|\bpredict", t):
        return "asks about the future"
    for y, mth, d in re.findall(r"\b(20\d\d)-(\d{1,2})-(\d{1,2})\b", t):
        try:
            asked = date(int(y), int(mth), int(d))
        except ValueError:
            continue
        if not (cfg.DATA_START <= asked <= cfg.DATA_END):
            return f"date {asked.isoformat()} is outside the data"
    years = {int(y) for y in re.findall(r"\b(20\d\d)\b", t)}
    other_years = sorted(y for y in years if y != cfg.DATA_END.year)
    if other_years:
        return f"year {other_years[0]} is outside the data"
    months = [n for w, n in _MONTHS.items() if re.search(rf"\b{w}\b", t)]
    months += [n for w, n in _AMBIGUOUS_MONTHS.items() if re.search(rf"\b{w}\s+(\d{{1,2}}|20\d\d)\b", t)]
    outside = [n for n in months if n not in _IN_RANGE_MONTHS_2026]
    if outside:
        return f"month {outside[0]} of {cfg.DATA_END.year} is outside the data"
    return None


def is_clinical(text: str) -> list[str]:
    return _any(CLINICAL_PATTERNS, text.lower())


def route_question(text: str) -> Route:
    """Classify a free-text question. Order matters: guardrail first."""
    t = text.lower().strip()
    ents = extract_entities(t)

    clinical = is_clinical(t)
    unknown_site = re.search(r"site\s*#?\s*(\d+)\b", t)
    if unknown_site and unknown_site.group(1) not in ("1", "2", "3"):
        return Route("clarify", reason=f"unknown site 'Site {unknown_site.group(1)}'", **ents)
    if clinical:
        return Route("out_of_scope", reason="clinical question", matched=clinical, **ents)
    if not _any(OPERATIONS_WORDS, t):
        return Route("out_of_scope", reason="not about clinic operations", **ents)
    period = out_of_range_period(t)
    if period:
        return Route("clarify", reason=f"outside data range: {period}", **ents)

    has_segment = ents["site"] is not None
    decide = _any(DECIDE_PATTERNS, t)
    triage = _any(TRIAGE_PATTERNS, t)
    investigate = _any(INVESTIGATE_PATTERNS, t)
    lookup = _any(LOOKUP_PATTERNS, t)

    if (triage or decide) and not has_segment:
        return Route("triage", reason="network-level prioritization", matched=triage + decide, **ents)
    if decide:
        return Route("decide", reason="asks for an action", matched=decide, **ents)
    if investigate:
        return Route("investigate", reason="asks why a KPI changed", matched=investigate, **ents)
    if lookup:
        return Route("lookup", reason="asks for a value", matched=lookup, **ents)
    return Route("lookup" if ents["metric"] else "investigate", reason="default", **ents)


def fill_missing_segment(route: Route) -> Route:
    """investigate/decide need a full segment. If only a site is given, the
    department is left None and the caller asks or uses the anomaly scan."""
    if route.department and route.department not in cfg.DEPARTMENTS:
        route.department = None
    return route


REFUSAL_TEXT = (
    "I can't help with clinical or patient-care questions (diagnosis, treatment, medication). "
    "This tool only analyzes clinic **operations** data such as visit volume, no-shows, "
    "slot utilization and new-patient lead time. Please consult a licensed clinician for medical advice."
)
OFF_TOPIC_TEXT = (
    "This assistant only answers questions about the clinic network's operations "
    "(visits, no-shows, slot utilization, new-patient lead time, capacity and events)."
)
