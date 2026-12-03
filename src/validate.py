"""Evidence validator: checks that an answer only uses numbers and evidence IDs
that actually came from tool outputs.

This is the last node of the graph. It does not rewrite the answer; it
attaches a pass/warn result that the UI shows next to the Decision Brief.

Limitations (stated honestly in the UI/README):
  * Small integers (0-10) are ignored because they often appear as counts
    in prose ("two options", "3 weeks"), list numbers or site names.
  * Dates, evidence IDs (E3) and site numbers are stripped before checking.
  * A number that appears in the evidence but is used in the wrong context
    would still pass; this is a traceability check, not a meaning check.
"""

from __future__ import annotations

import re
from typing import Any, Iterable

NUMBER_RE = re.compile(r"(?<![\w.])[-+]?\d{1,3}(?:,\d{3})+(?:\.\d+)?|(?<![\w.])[-+]?\d+(?:\.\d+)?")
EVIDENCE_ID_RE = re.compile(r"\bE(\d+)\b")
DATE_RE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
SITE_RE = re.compile(r"\b(Site|site|week|weeks|Week|Weeks)\s+\d+\b")
PROVIDER_RE = re.compile(r"\bS\d-[A-Z]+-P\d\b")


def _walk_numbers(obj: Any) -> Iterable[float]:
    if isinstance(obj, bool):
        return
    if isinstance(obj, (int, float)):
        yield float(obj)
    elif isinstance(obj, dict):
        for v in obj.values():
            yield from _walk_numbers(v)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            yield from _walk_numbers(v)
    elif isinstance(obj, str):
        for m in NUMBER_RE.finditer(DATE_RE.sub(" ", obj)):
            yield float(m.group().replace(",", ""))


def allowed_numbers(evidence: list[dict]) -> set[float]:
    """Every number in the evidence, plus its common display forms."""
    allowed: set[float] = set()
    for item in evidence:
        for x in _walk_numbers(item):
            for v in (x, abs(x)):
                allowed.update({v, round(v, 1), round(v, 0), round(v, 2)})
                if abs(v) <= 1:  # a rate stored as a fraction -> percent forms
                    allowed.update({round(100 * v, 1), round(100 * v, 0)})
    return allowed


def _is_supported(x: float, allowed: set[float]) -> bool:
    if x in allowed:
        return True
    return any(abs(x - a) <= 0.051 or (a and abs(x - a) / abs(a) <= 0.005) for a in allowed)


def validate_answer(answer: str, evidence: list[dict]) -> dict:
    """Return {'passed', 'unsupported_numbers', 'unknown_evidence_ids', 'checked_numbers'}."""
    known_ids = {item["evidence_id"] for item in evidence}
    cited = {f"E{m.group(1)}" for m in EVIDENCE_ID_RE.finditer(answer)}
    unknown_ids = sorted(cited - known_ids)

    text = DATE_RE.sub(" ", answer)
    text = EVIDENCE_ID_RE.sub(" ", text)
    text = SITE_RE.sub(" ", text)
    text = PROVIDER_RE.sub(" ", text)

    allowed = allowed_numbers(evidence)
    checked, unsupported = [], []
    for m in NUMBER_RE.finditer(text):
        x = float(m.group().replace(",", ""))
        if x.is_integer() and 0 <= abs(x) <= 10:
            continue
        checked.append(x)
        if not _is_supported(x, allowed):
            unsupported.append(m.group())

    return {
        "passed": not unsupported and not unknown_ids and bool(cited),
        "unsupported_numbers": unsupported,
        "unknown_evidence_ids": unknown_ids,
        "cited_evidence_ids": sorted(cited, key=lambda e: int(e[1:])),
        "checked_numbers": len(checked),
        "has_citations": bool(cited),
    }
