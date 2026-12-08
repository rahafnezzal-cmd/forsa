"""Block: the actions your code or an agent may take.

Every tool returns plain JSON-ready dicts and names the source_ids behind
what it returns, so a later step (or a grader) can check them. An agent sees
only what a tool returns: put the facts it needs, with their quotes, in the
result.

Spec
----
search_opportunities(repository, filters, profile, now, top_k=10) -> list[dict]
    Run the rules and the ranking: availability (rules.availability),
    constraints (rules.constraints), then search.retrieval on filters.topic.
    Leave out what cannot be registered for or fails a constraint; keep
    "unknown" ones and say so. Each item: opportunity_id, title, source_ids,
    availability state and reason, constraint verdict, unknowns, score. Use
    these exact keys: opportunity_id, title, source_ids, availability_state,
    availability_reason, constraint_verdict, unknowns, score.

get_opportunity_details(opportunity_id, candidates) -> dict
    The settled facts of one candidate, each with its quote and source_id.
    An opportunity_id that is not among `candidates` (the ones this request
    found) raises ToolExecutionError: a tool never reaches outside the search.
    Shape: opportunity_id, source_ids and facts, where facts maps a field name
    to {value, quote, source_id}. Dates are written as ISO text. A field the
    data does not state is left out of facts: an unknown fee is not 0.

check_deadline(repository, opportunity_id, now) -> dict
    opportunity_id, state, reason, can_register, source_ids.
    An unknown ID raises ToolExecutionError.

Check: checks/test_tools.py.
"""
from __future__ import annotations

from datetime import date, datetime
from typing import Any

from .infrastructure.errors import ToolExecutionError
from .models import Candidate, Fact, Opportunity, SearchFilters
from .repository import OpportunityRepository
from .rules.availability import availability
from .rules.constraints import check_constraints
from .schemas import UserProfile
from .search.retrieval import search, tokens

SHOWABLE = {"open", "unknown"}  # any other availability state cannot be registered for


def find_candidates(repository: OpportunityRepository, filters: SearchFilters, profile: UserProfile,
                    now: datetime, top_k: int = 10) -> list[Candidate]:
    """The rules, then the ranking. Same work as search_opportunities, kept as Candidates for the workflow."""
    passed: list[Candidate] = []
    for opp in repository.all():
        state = availability(opp, now)
        if state.state not in SHOWABLE:
            continue
        verdict = check_constraints(opp, filters, profile)
        if verdict.verdict == "fails":
            continue
        passed.append(Candidate(opp, state, verdict))

    if tokens(filters.topic):
        ranked = search(filters.topic, passed, top_k=len(passed))
    else:
        ranked = passed  # no topic words: the filters alone decide, nothing to rank on

    # Higher topic score first; on a tie, what is known to fit before what is uncertain.
    certainty = {"fits": 0, "unknown": 1}
    ranked = sorted(ranked, key=lambda c: (-c.score, certainty[c.constraints.verdict],
                                           c.availability.state != "open", c.opportunity.opportunity_id))
    return ranked[:max(top_k, 0)]


def candidate_summary(c: Candidate) -> dict:
    return {
        "opportunity_id": c.opportunity.opportunity_id,
        "title": c.opportunity.value("title"),
        "source_ids": list(c.opportunity.source_ids),
        "availability_state": c.availability.state,
        "availability_reason": c.availability.reason,
        "constraint_verdict": c.constraints.verdict,
        "unknowns": list(c.constraints.unknowns),
        "missing_profile_fields": list(c.constraints.missing_profile_fields),
        "score": c.score,
    }


def search_opportunities(repository: OpportunityRepository, filters: SearchFilters, profile: UserProfile,
                         now: datetime, top_k: int = 10) -> list[dict]:
    return [candidate_summary(c) for c in find_candidates(repository, filters, profile, now, top_k)]


def json_value(value: Any) -> Any:
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, list):
        return [json_value(v) for v in value]
    return value


def source_of(opp: Opportunity, name: str, fact: Fact) -> str:
    """The announcement a settled fact was quoted from: the latest one stating it with that quote."""
    for announcement in reversed(opp.announcements):
        stated = announcement.facts.get(name)
        if stated is not None and stated.quote == fact.quote:
            return announcement.source_id
    for announcement in reversed(opp.announcements):
        if fact.quote in announcement.content:
            return announcement.source_id
    raise ToolExecutionError(f"{opp.opportunity_id}: the quote for {name} is in none of its announcements")


def get_opportunity_details(opportunity_id: str, candidates: list[Candidate]) -> dict:
    found = next((c for c in candidates if c.opportunity.opportunity_id == opportunity_id), None)
    if found is None:
        raise ToolExecutionError(f"{opportunity_id!r} is not among the {len(candidates)} candidates of this search")
    opp = found.opportunity
    facts = {
        name: {"value": json_value(fact.value), "quote": fact.quote, "source_id": source_of(opp, name, fact)}
        for name, fact in opp.facts.items()
        if fact.value is not None  # unknown stays out, never 0 or ""
    }
    return {
        "opportunity_id": opp.opportunity_id,
        "source_ids": list(opp.source_ids),
        "facts": facts,
        "conflicts": {name: json_value(values) for name, values in opp.conflict_values.items()},
    }


def check_deadline(repository: OpportunityRepository, opportunity_id: str, now: datetime) -> dict:
    opp = repository.get(opportunity_id)
    if opp is None:
        raise ToolExecutionError(f"{opportunity_id!r} is not in the store")
    state = availability(opp, now)
    return {
        "opportunity_id": opp.opportunity_id,
        "state": state.state,
        "reason": state.reason,
        "can_register": state.can_register,
        "source_ids": list(opp.source_ids),
    }
