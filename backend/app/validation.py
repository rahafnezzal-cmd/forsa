"""Block: check every recommendation against the evidence before it is shown.

Spec
----
validate_recommendations(recs, candidates) -> list[Recommendation]

Input:  the Recommendations your workflow (or agent) wants to show, and the
        Candidates this request actually found.
Output: the same recommendations, unchanged, when every one is backed by the
        data. Otherwise raise EvidenceValidationError with a log message that
        says which recommendation and why.

Rules:
- opportunity_id must be one of the candidates.
- every source_id must belong to that same candidate's opportunity.
- title, location, delivery_mode and deadline must match the candidate's
  settled facts (None where the data says nothing).
- no opportunity recommended twice; at most 3 recommendations.
- a candidate whose availability is not "open" or "unknown" is never shown;
  an "unknown" one is shown only with eligibility_status "uncertain" and a
  caveat that says what is unknown.

A model can invent an ID, a source or a fact; this is where you catch it.

Check: checks/test_validation.py.

Added rule (stricter, not looser): the same holds for the constraint verdict.
A candidate that fails a constraint is never shown, and one whose constraints
are "unknown" (e.g. the fee is not stated) is shown only as "uncertain" with a
caveat: "confirmed" would claim something the data does not say.
"""
from __future__ import annotations

from typing import Any

from .infrastructure.errors import EvidenceValidationError
from .models import Candidate
from .schemas import EligibilityStatus, Recommendation

MAX_RECOMMENDATIONS = 3
SHOWABLE = {"open", "unknown"}


def _iso(value: Any) -> str | None:
    return value.isoformat() if value is not None else None


def expected_facts(c: Candidate) -> dict[str, Any]:
    """What a recommendation must say about each checked field: the settled fact, or None."""
    o = c.opportunity
    return {
        "title": o.value("title"),
        "location": o.value("city"),
        "delivery_mode": o.value("delivery_mode"),
        # A deadline with a time is the precise one; the repository shows the same.
        "deadline": _iso(o.value("deadline_instant") or o.value("deadline_date")),
    }


def problems_with(rec: Recommendation, c: Candidate) -> list[str]:
    """Every reason this recommendation is not backed by its candidate (empty = fine)."""
    found: list[str] = []
    own = set(c.opportunity.source_ids)
    foreign = [s for s in rec.source_ids if s not in own]
    if foreign:
        found.append(f"source_ids {foreign} do not belong to it")

    for field, expected in expected_facts(c).items():
        said = getattr(rec, field)
        if said != expected:
            found.append(f"{field} is {said!r} but the data says {expected!r}")

    uncertain = rec.eligibility_status == EligibilityStatus.UNCERTAIN
    has_caveat = any(text.strip() for text in rec.caveats)
    if c.availability.state not in SHOWABLE:
        found.append(f"availability is {c.availability.state!r}: it cannot be registered for")
    elif c.availability.state == "unknown" and not (uncertain and has_caveat):
        found.append("availability is unknown: it must be 'uncertain' with a caveat")

    if c.constraints.verdict == "fails":
        found.append(f"it fails a constraint: {c.constraints.reasons}")
    elif c.constraints.verdict == "unknown" and not (uncertain and has_caveat):
        unknown = c.constraints.unknowns + c.constraints.missing_profile_fields
        found.append(f"constraints are unknown ({unknown}): it must be 'uncertain' with a caveat")
    return found


def validate_recommendations(recs: list[Recommendation], candidates: list[Candidate]) -> list[Recommendation]:
    if len(recs) > MAX_RECOMMENDATIONS:
        raise EvidenceValidationError(f"{len(recs)} recommendations; at most {MAX_RECOMMENDATIONS} may be shown")

    by_id = {c.opportunity.opportunity_id: c for c in candidates}
    seen: set[str] = set()
    for position, rec in enumerate(recs, start=1):
        label = f"recommendation {position} ({rec.opportunity_id})"
        if rec.opportunity_id in seen:
            raise EvidenceValidationError(f"{label}: recommended twice")
        seen.add(rec.opportunity_id)

        candidate = by_id.get(rec.opportunity_id)
        if candidate is None:
            raise EvidenceValidationError(f"{label}: not among the {len(candidates)} candidates of this search")
        problems = problems_with(rec, candidate)
        if problems:
            raise EvidenceValidationError(f"{label}: " + "; ".join(problems))
    return recs
