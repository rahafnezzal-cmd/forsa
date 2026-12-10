"""Day 4 · 2.3: code graders, one per component from your 2.1 audit.

Every grader has the same signature:

    grader(case, response, spans) -> Grade | None

case      one line of dev_cases.jsonl. Its "expected" block holds:
            status                 "ok" or "no_match"
            acceptable_source_ids  recommending ANY source of these opportunities is correct
            excluded_source_ids    {source_id: reason}: recommending these is wrong, even
                                   next to an acceptable source in the same recommendation
            uncertain_source_ids   {source_id: reason}: availability unknown; a recommendation
                                   made only of these is not graded (always empty in no_match cases)
response  the DiscoveryResponse your workflow.discover() returned
spans     {span name: attributes} for this case's trace; the last span wins when a name
          repeats. spans.all(name) returns every span with that name, in order.

Return None when the case has nothing to check for this metric (e.g. no acceptable IDs).
Put the expected and the actual value in `reason`: it is printed under every failing case.
"""
from __future__ import annotations

import json
from dataclasses import dataclass


@dataclass
class Grade:
    metric: str
    score: float  # 0..1
    reason: str = ""  # "expected X, got Y"


def tool_inputs(spans, tool_name: str) -> list[dict]:
    """Arguments of every call to `tool_name`, for any framework that records tool spans.

    LangChain, LangGraph and PydanticAI all record `tool.name` and the arguments as JSON in
    `input.value`. Without a framework, record them yourself on a custom span with the same keys.
    Exception: LangChain records a tool with ONE argument as the bare value, not JSON; that
    call comes back as {"raw": value}. Print tool_inputs(...) once to see what yours returns.
    """
    calls = []
    for attributes in spans.all_spans():
        if attributes.get("tool.name") == tool_name:
            value = attributes.get("input.value") or "{}"
            try:
                parsed = json.loads(value)
            except json.JSONDecodeError:
                parsed = None
            calls.append(parsed if isinstance(parsed, dict) else {"raw": value})
    return calls


# --- Given: is the outcome right? ---------------------------------------------------

def grade_status(case, response, spans):
    expected = case["expected"]["status"]
    got = response.status.value
    return Grade("e2e.status", float(got == expected), f"expected {expected!r}, got {got!r}")


# --- Given: are the recommended sources the labelled ones? ---


def grade_sources(case, response, spans):
    if response.status.value != "ok":
        return None
    expected = case["expected"]
    accepted = set(expected["acceptable_source_ids"])
    excluded = set(expected["excluded_source_ids"])
    uncertain = set(expected["uncertain_source_ids"])
    seen_accepted = False
    problems = []
    for rec in response.recommendations:
        ids = set(rec.source_ids)
        unrecognized = ids - accepted - excluded - uncertain
        if ids & excluded:
            problems.append("excluded: " + ", ".join(sorted(ids & excluded)))
        if unrecognized:
            problems.append("unrecognized: " + ", ".join(sorted(unrecognized)))
        if ids & accepted and not ids & excluded and not unrecognized:
            seen_accepted = True
    if accepted and not seen_accepted:
        problems.append("no labeled acceptable source returned")
    return Grade("e2e.source_evidence", float(not problems), "; ".join(problems))


GRADERS = [grade_status, grade_sources]

# --- Your graders: add one per component of YOUR design (Day 4), then list it above. ---


# --- FURSAH graders: one per component of the design (backend/DESIGN.md) -----------
#
# Component            span it reads                     metric
# read_request (LLM)   reader.read_request               reader.constraints
# rules (code)         tool.search_opportunities         rules.no_excluded
# search (BM25)        tool.search_opportunities         search.recall
# searcher agent       agent.searcher                    agent.searcher_keeps
# coordinator loop     agent.searcher + response         workflow.no_lost_results
# answer (code)        response                          answer.uncertain_flagged
# validation (code)    validation.recommendations        answer.grounded
# whole run (cost)     llm.complete                      cost.llm_calls

MAX_MODEL_CALLS = 6  # reader 1 + searcher 2 + coordinator 2 + verifier 1 (DESIGN.md stop rules)


def _text(value) -> str:
    """An enum's value or a plain string (the response keeps some statuses as str)."""
    return getattr(value, "value", value)


def _found_sources(spans) -> set[str]:
    return {s for a in spans.all("tool.search_opportunities") for s in a.get("search.source_ids", [])}


def _kept_sources(spans) -> set[str]:
    return {s for a in spans.all("agent.searcher") for s in a.get("searcher.kept_source_ids", [])}


def grade_reader_constraints(case, response, spans):
    """Did read_request keep every hard constraint the case gives (city, mode, type, budget, dates)?"""
    asked = case.get("constraints") or {}
    reader = spans.get("reader.read_request")
    if not asked or reader is None:
        return None
    problems = []
    for key, attribute in (("location_preference", "reader.cities"), ("delivery_modes", "reader.delivery_modes"),
                           ("opportunity_types", "reader.opportunity_types")):
        missing = set(asked.get(key) or []) - set(reader.get(attribute) or [])
        if missing:
            problems.append(f"{key}: expected {sorted(missing)}, got {reader.get(attribute) or []}")
    if asked.get("max_budget_sar") is not None and reader.get("reader.max_budget_sar") != float(asked["max_budget_sar"]):
        problems.append(f"budget: expected {asked['max_budget_sar']}, got {reader.get('reader.max_budget_sar')}")
    for key in ("available_from", "available_to"):
        if asked.get(key) and reader.get(f"reader.{key}") != asked[key]:
            problems.append(f"{key}: expected {asked[key]}, got {reader.get(f'reader.{key}')}")
    if not reader.get("reader.topic"):
        problems.append("topic: expected words, got none")
    return Grade("reader.constraints", float(not problems), "; ".join(problems))


def grade_rules_exclusion(case, response, spans):
    """No excluded source may come out of the search tool: the rules remove it before any agent sees it."""
    if not spans.all("tool.search_opportunities"):
        return None
    excluded = case["expected"]["excluded_source_ids"]
    leaked = sorted(_found_sources(spans) & set(excluded))
    reason = ", ".join(f"{s} ({excluded[s]})" for s in leaked)
    return Grade("rules.no_excluded", float(not leaked), f"expected none, got {reason}" if leaked else "")


def grade_search_recall(case, response, spans):
    """Did the search tool find at least one acceptable source (in any search round)?"""
    accepted = set(case["expected"]["acceptable_source_ids"])
    if not accepted or not spans.all("tool.search_opportunities"):
        return None
    found = _found_sources(spans)
    return Grade("search.recall", float(bool(found & accepted)),
                 "" if found & accepted else f"expected one of {sorted(accepted)}, found {sorted(found)[:10]}")


def grade_searcher_keeps(case, response, spans):
    """When the tool found an acceptable source, did the searcher agent keep one?"""
    found_ok = _found_sources(spans) & set(case["expected"]["acceptable_source_ids"])
    if not found_ok or not spans.all("agent.searcher"):
        return None
    kept = _kept_sources(spans)
    return Grade("agent.searcher_keeps", float(bool(kept & found_ok)),
                 "" if kept & found_ok else f"expected to keep one of {sorted(found_ok)}, kept {sorted(kept)}")


def grade_no_lost_results(case, response, spans):
    """Coordinator loop: once the searcher kept something, the run must not end in no_match."""
    kept = _kept_sources(spans)
    if not kept:
        return None
    got = _text(response.status)
    return Grade("workflow.no_lost_results", float(got == "ok"),
                 "" if got == "ok" else f"expected ok (kept {sorted(kept)[:5]}), got {got!r}")


def grade_uncertain_flagged(case, response, spans):
    """A result whose availability is unknown is shown as uncertain, with a caveat (never 'confirmed')."""
    if response.status.value != "ok" or not response.recommendations:
        return None
    labelled_uncertain = set(case["expected"]["uncertain_source_ids"])
    problems = []
    for rec in response.recommendations:
        unsure = _text(rec.application_status) == "unknown" or set(rec.source_ids) <= labelled_uncertain
        if unsure and (_text(rec.eligibility_status) != "uncertain" or not rec.caveats):
            problems.append(f"{rec.opportunity_id}: expected uncertain with a caveat, "
                            f"got {_text(rec.eligibility_status)} with {len(rec.caveats)} caveats")
    return Grade("answer.uncertain_flagged", float(not problems), "; ".join(problems))


def grade_grounded(case, response, spans):
    """Every recommended source came from this request's tool results, and validation passed."""
    if response.status.value != "ok" or not response.recommendations:
        return None
    found = _found_sources(spans)
    shown = {s for rec in response.recommendations for s in rec.source_ids}
    problems = []
    if shown - found:
        problems.append(f"sources not from the tool: {sorted(shown - found)}")
    validation = spans.get("validation.recommendations")
    if validation is None or validation.get("validation.passed") is not True:
        problems.append("expected validation.passed=True, got " + str(None if validation is None else validation.get("validation.passed")))
    return Grade("answer.grounded", float(not problems), "; ".join(problems))


def grade_model_calls(case, response, spans):
    """Cost: the run stays within the design's model-call budget. Tokens are reported in the reason."""
    calls = spans.all("llm.complete")
    if not calls:
        return None
    tokens = sum(a.get("llm.token_count.total", 0) for a in calls)
    return Grade("cost.llm_calls", float(len(calls) <= MAX_MODEL_CALLS),
                 f"expected <= {MAX_MODEL_CALLS} calls, got {len(calls)} ({tokens} tokens)")


GRADERS += [grade_reader_constraints, grade_rules_exclusion, grade_search_recall, grade_searcher_keeps,
            grade_no_lost_results, grade_uncertain_flagged, grade_grounded, grade_model_calls]
