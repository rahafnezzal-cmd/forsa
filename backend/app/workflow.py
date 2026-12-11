"""The design layer: turn a request into a reply, your way.

Call the blocks in any order, directly in code or through one or several
agents that use the tools. Write your choice in backend/DESIGN.md.

Spec
----
async discover(request, deps) -> DiscoveryResponse
    request: DiscoveryRequest (schemas.py): query, profile, constraints,
             request_id, constraint_resolution.
    deps:    AppDependencies: settings, repository, tracer, now (the fixed
             today), extras (yours).
    Reply with exactly one status (schemas.DiscoveryResponse enforces it):
    - ok:         1 to 3 recommendations, each validated (validation.py).
    - no_match:   nothing fits; say why in `message`.
    - needs_info: the query and the form conflict, or a required profile field
                  is missing; list them in `missing_fields`, set
                  constraint_conflict when it is a conflict.
    - error:      raise an error from infrastructure/errors.py instead; the
                  server builds the reply.
    Echo request.request_id. Finish within settings.workflow_timeout_seconds
    (raise WorkflowTimeoutError otherwise). Use deps.now for "today".

application_is_ready(deps) -> bool
    True when your design can answer: for example, the model key is set and
    the repository is ready. The server's /ready check calls it.

Check: the 24 cases in evals/ (python -m evals.run_eval) and
checks/test_workflow_contract.py.

Design (Rahaf's choice: several agents, centralized; see backend/DESIGN.md)
------
1. read_request (model) turns the Arabic query + form into SearchFilters.
   A query/form conflict -> needs_info, before any search.
2. Coordinator agent loop (at most 2 searches, 1 verification):
   searcher agent (search tool -> shortlist) and verifier agent
   (details + deadline tools -> up to 3 picks with an Arabic reason).
3. Code builds each Recommendation from the data (never from model text),
   adds caveats for what is unknown, and validate_recommendations checks them.
If an agent fails or time runs short, the code takes the step itself
(the tool ranking), so one bad model answer does not lose the search.
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from typing import Any

from .agents.common import AgentFailure, Clock
from .agents.coordinator import MAX_SEARCHES, Coordinator
from .agents.searcher import SHORTLIST, Searcher
from .agents.verifier import MAX_PICKS, Verifier
from .infrastructure.dependencies import AppDependencies
from .infrastructure.observability import start_span
from .infrastructure.errors import EvidenceValidationError, WorkflowTimeoutError
from .llm.client import ModelClient
from .models import Candidate, SearchFilters
from .schemas import DiscoveryRequest, DiscoveryResponse, EligibilityStatus, Recommendation
from .search.retrieval import tokens, topic_coverage
from .tools import candidate_summary
from .understanding.request_reading import read_request
from .validation import validate_recommendations

logger = logging.getLogger(__name__)

# --- words the user reads -------------------------------------------------------

FIELD_WORDS = {
    "cities": "المدينة", "opportunity_types": "نوع الفرصة", "delivery_modes": "طريقة الحضور",
    "max_budget_sar": "حد الرسوم", "max_duration_days": "المدة", "available_from": "تاريخ البداية",
    "available_to": "تاريخ النهاية",
}
UNKNOWN_WORDS = {
    "fee_sar": "الإعلان لا يذكر الرسوم، فلا نعرف هل هي ضمن حدّك.",
    "required_skills": "الإعلان لا يذكر المهارات المطلوبة.",
    "city": "الإعلان لا يذكر المدينة بوضوح.",
    "start_date": "الإعلان لا يذكر تاريخ البداية.",
    "end_date": "الإعلان لا يذكر تاريخ النهاية.",
    "duration_days": "الإعلان لا يذكر مدة الفرصة.",
    "delivery_mode": "الإعلان لا يذكر طريقة الحضور.",
    "opportunity_type": "الإعلان لا يذكر نوع الفرصة بوضوح.",
    "physical_attendance_required": "الإعلان لا يوضح هل الحضور الشخصي مطلوب.",
}
MISSING_PROFILE_WORDS = {"skills": "لم تذكر مهاراتك في ملفك، والفرصة تتطلب مهارات محددة."}
AVAILABILITY_UNKNOWN = "لم يُذكر في الإعلان هل التسجيل مفتوح؛ تأكد من الجهة المنظمة."


# --- the reply ------------------------------------------------------------------

def caveats_for(c: Candidate) -> list[str]:
    """What is uncertain about a candidate, in words. Written by code from the rules' results."""
    notes = []
    if c.availability.state == "unknown":
        notes.append(AVAILABILITY_UNKNOWN)
    notes += [UNKNOWN_WORDS.get(f, f"معلومة غير مذكورة في الإعلان: {f}") for f in c.constraints.unknowns]
    notes += [MISSING_PROFILE_WORDS.get(f, f"معلومة ناقصة في ملفك: {f}") for f in c.constraints.missing_profile_fields]
    if c.opportunity.conflicts:
        notes.append("الإعلانات المنشورة عن هذه الفرصة تختلف في بعض التفاصيل؛ تأكد منها لدى الجهة المنظمة.")
    return list(dict.fromkeys(notes))


def source_ids(candidates: list[Candidate]) -> list[str]:
    return [s for c in candidates for s in c.opportunity.source_ids]


def filter_attributes(filters: SearchFilters) -> dict:
    """What read_request understood, as span attributes (short values only, no profile data)."""
    attributes = {
        "reader.topic": filters.topic,
        "reader.cities": filters.cities,
        "reader.opportunity_types": filters.opportunity_types,
        "reader.delivery_modes": filters.delivery_modes,
        "reader.conflicts": filters.conflicts,
        "output.value": "، ".join(filters.readable),
    }
    if filters.max_budget_sar is not None:
        attributes["reader.max_budget_sar"] = float(filters.max_budget_sar)
    for name in ("available_from", "available_to"):
        if getattr(filters, name):
            attributes[f"reader.{name}"] = getattr(filters, name).isoformat()
    return attributes


def default_reason(c: Candidate) -> str:
    title = c.opportunity.value("title")
    return f"«{title}» تطابق موضوع بحثك واجتازت شروط طلبك."


UNCERTAIN_CAP = 85.0  # an uncertain result never looks like a perfect fit


def relevance(c: Candidate, topic: str | None, certain: bool) -> float | None:
    """0-100: how much of the asked topic this opportunity covers (not a rank among results)."""
    coverage = topic_coverage(topic, c.opportunity)
    if coverage is None:
        return None
    score = 100 * coverage
    return round(score if certain else min(score, UNCERTAIN_CAP), 1)


def build_recommendation(c: Candidate, reason: str, topic: str | None) -> Recommendation:
    o = c.opportunity
    deadline = o.value("deadline_instant") or o.value("deadline_date")
    caveats = caveats_for(c)
    certain = c.availability.state == "open" and c.constraints.verdict == "fits" and not caveats
    return Recommendation(
        opportunity_id=o.opportunity_id,
        title=o.value("title"),
        opportunity_type=o.value("opportunity_type"),
        location=o.value("city"),
        delivery_mode=o.value("delivery_mode"),
        deadline=deadline.isoformat() if deadline else None,
        application_status=c.availability.state,
        eligibility_status=EligibilityStatus.CONFIRMED if certain else EligibilityStatus.UNCERTAIN,
        reason=reason.strip() or default_reason(c),
        caveats=caveats,
        source_ids=list(o.source_ids),
        relevance_score=relevance(c, topic, certain),
        next_action=f"قدّم قبل {deadline.isoformat()[:10]}" if deadline else "تأكد من موعد التقديم لدى الجهة المنظمة",
    )


def no_match_message(filters: SearchFilters) -> str:
    asked = "، ".join(filters.readable) or "طلبك"
    return (f"لم نجد فرصة مفتوحة للتسجيل تطابق: {asked}. "
            "جرّب موضوعًا أعم أو خفّف أحد الشروط (المدينة، النوع، الرسوم، التواريخ).")


# --- the run --------------------------------------------------------------------

class Run:
    """One request, start to finish. Synchronous: it runs in a worker thread."""

    def __init__(self, request: DiscoveryRequest, deps: AppDependencies) -> None:
        self.request, self.deps = request, deps
        s = deps.settings
        self.llm = ModelClient(s.openrouter_api_key, s.model, s.model_timeout_seconds)
        self.clock = Clock(s.workflow_timeout_seconds - 3, s.model_timeout_seconds)

    def trace(self, step: str, component: str, outcome: str, started: float, ids: list[str] | None = None) -> None:
        self.deps.tracer.emit(request_id=self.request.request_id, step=step, component=component, outcome=outcome,
                              elapsed_ms=(time.perf_counter() - started) * 1000, evidence_ids=ids)

    def reply(self, **fields: Any) -> DiscoveryResponse:
        return DiscoveryResponse(request_id=self.request.request_id, **fields)

    def go(self) -> DiscoveryResponse:
        r = self.request
        started = time.perf_counter()
        with start_span("reader.read_request", **{"openinference.span.kind": "CHAIN", "input.value": r.query}) as span:
            filters = read_request(r.query, r.profile, r.constraints, self.llm, r.constraint_resolution)
            span.set_attributes(filter_attributes(filters))
        self.trace("read_request", "reader", "conflict" if filters.conflicts else "success", started)

        if filters.conflicts:
            return self.reply(
                status="needs_info",
                message="طلبك المكتوب يختلف عن اختياراتك في النموذج. أيهما نعتمد؟",
                missing_fields=filters.conflicts,
                missing_explanations=[f"{FIELD_WORDS.get(f, f)}: النص يقول شيئًا والنموذج يقول شيئًا آخر."
                                      for f in filters.conflicts],
                interpreted_filters=filters.readable,
                constraint_conflict=True,
            )

        chosen, pool = self.coordinate(filters)
        if not chosen:
            return self.reply(status="no_match", message=no_match_message(filters),
                              interpreted_filters=filters.readable)

        recs = [build_recommendation(c, reason, filters.topic) for c, reason in chosen]
        started = time.perf_counter()
        with start_span("validation.recommendations", **{"openinference.span.kind": "GUARDRAIL",
                                                          "validation.source_ids": [s for x in recs for s in x.source_ids]}) as span:
            try:
                recs = validate_recommendations(recs, pool)
                span.set_attribute("validation.passed", True)
            except EvidenceValidationError:
                span.set_attribute("validation.passed", False)
                self.trace("validate", "validation", "rejected", started)
                raise  # never loosen validation: the server answers with an error code
        self.trace("validate", "validation", "success", started, [s for x in recs for s in x.source_ids])
        found = {1: "وجدنا فرصة واحدة", 2: "وجدنا فرصتين"}.get(len(recs), f"وجدنا {len(recs)} فرص")
        return self.reply(status="ok", message=f"{found} تناسب طلبك.",
                          recommendations=recs, interpreted_filters=filters.readable)

    # -- the coordinator loop ------------------------------------------------------

    def coordinate(self, filters: SearchFilters) -> tuple[list[tuple[Candidate, str]], list[Candidate]]:
        """([(candidate, reason)] up to 3, every candidate this request found)."""
        r, deps = self.request, self.deps
        coordinator = Coordinator(self.llm)
        searcher = Searcher(self.llm, deps.repository, r.profile, deps.now)
        verifier = Verifier(self.llm, deps.repository, deps.now)

        pool: dict[str, Candidate] = {}
        shortlist: list[Candidate] = []
        words: str | None = None
        hint = ""
        searches = 0

        while True:
            # -- searcher: run the tool, then keep what is on topic
            started = time.perf_counter()
            searches += 1
            arguments = {"topic": filters.topic, "other_words": words}
            with start_span("tool.search_opportunities", **{
                    "openinference.span.kind": "TOOL", "tool.name": "search_opportunities",
                    "input.value": json.dumps(arguments, ensure_ascii=False), "search.round": searches}) as span:
                results = searcher.run_tool(filters, words)
                span.set_attribute("search.opportunity_ids", [c.opportunity.opportunity_id for c in results])
                span.set_attribute("search.source_ids", source_ids(results))
                span.set_attribute("output.value", json.dumps(
                    [{"id": c.opportunity.opportunity_id, "score": c.score} for c in results], ensure_ascii=False))
            for c in results:
                pool.setdefault(c.opportunity.opportunity_id, c)
            with start_span("agent.searcher", **{"openinference.span.kind": "AGENT", "search.round": searches,
                                                  "input.value": filters.topic}) as span:
                kept = self.keep(searcher, filters.topic, results, hint)
                span.set_attribute("searcher.kept_ids", [c.opportunity.opportunity_id for c in kept])
                span.set_attribute("searcher.kept_source_ids", source_ids(kept))
            # Another search may add to what was kept, never take it away: what an earlier
            # round kept still fits the request (it once ended in no_match after a good first round).
            shortlist = list({c.opportunity.opportunity_id: c for c in shortlist + kept}.values())
            self.trace(f"search_{searches}", "searcher", f"{len(results)} found, {len(shortlist)} kept", started,
                       [s for c in shortlist for s in c.opportunity.source_ids])

            # -- coordinator: what next?
            can_search = searches < MAX_SEARCHES
            allowed = (["verify"] if shortlist else ["finish"]) + (["search"] if can_search else [])
            step, words = self.decide(coordinator, allowed, filters, results, shortlist, searches)
            if step == "search":
                hint = f"Searched again with: {words}" if words else ""
                continue
            if step == "finish" or not shortlist:
                return [], list(pool.values())
            break

        # -- verifier: evidence for the shortlist, then up to 3 picks with a reason
        return self.verify(verifier, filters, shortlist, list(pool.values())), list(pool.values())

    def keep(self, searcher: Searcher, topic: str, results: list[Candidate], hint: str) -> list[Candidate]:
        if not results:
            return []
        fallback = results[:SHORTLIST]
        if not tokens(topic):
            # No topic words: there is no topic to judge, so the rules in code decide
            # (the searcher once dropped every result of «برسوم لا تتجاوز 100 ريال»).
            return fallback
        if not self.clock.room_for_a_call():
            return fallback
        try:
            ids, note = searcher.shortlist(topic, results, hint)
        except AgentFailure as exc:
            logger.warning("searcher failed (%s); using the tool ranking", type(exc).__name__)
            return fallback
        if not ids:
            logger.info("searcher kept none of %d results: %s", len(results), note[:200])
        by_id = {c.opportunity.opportunity_id: c for c in results}
        kept = [by_id[i] for i in ids if i in by_id]
        # Rahaf's choice: the closest topic match first, so keep the tool's score order.
        return sorted(kept, key=results.index)

    def decide(self, coordinator: Coordinator, allowed: list[str], filters: SearchFilters,
               results: list[Candidate], shortlist: list[Candidate], searches: int) -> tuple[str, str | None]:
        if len(allowed) == 1 or not self.clock.room_for_a_call():
            return allowed[0], None
        started = time.perf_counter()
        state = {
            "user_request": self.request.query,
            "understood_as": filters.readable,
            "searches_done": searches,
            "last_results": [{"opportunity_id": c.opportunity.opportunity_id, "title": c.opportunity.value("title"),
                              "score": c.score} for c in results],
            "kept_by_searcher": [c.opportunity.opportunity_id for c in shortlist],
        }
        with start_span("agent.coordinator", **{"openinference.span.kind": "AGENT", "coordinator.allowed": allowed,
                                                 "search.round": searches}) as span:
            try:
                step, words = coordinator.decide(allowed, state)
                span.set_attribute("coordinator.fallback", False)
            except AgentFailure as exc:
                logger.warning("coordinator failed (%s); taking %s", type(exc).__name__, allowed[0])
                step, words = allowed[0], None
                span.set_attribute("coordinator.fallback", True)
            span.set_attribute("coordinator.step", step)
            if words:
                span.set_attribute("coordinator.words", words)
        self.trace(f"decide_{searches}", "coordinator", step, started)
        return step, words

    def verify(self, verifier: Verifier, filters: SearchFilters, shortlist: list[Candidate],
               pool: list[Candidate]) -> list[tuple[Candidate, str]]:
        # The top 3 of the shortlist are shown, closest topic match first (Rahaf's choice).
        # Eligibility was decided by the rules in code and topic by the searcher; the
        # verifier explains, it does not judge again (it once dropped online opportunities
        # as "not in the city", against the rules).
        top = shortlist[:MAX_PICKS]
        ids = [c.opportunity.opportunity_id for c in top]
        if not self.clock.room_for_a_call():
            return [(c, default_reason(c)) for c in top]
        started = time.perf_counter()
        with start_span("agent.verifier", **{"openinference.span.kind": "AGENT", "verifier.ids": ids}) as span:
            try:
                reasons = verifier.explain(self.request.query, filters.readable, pool, ids)
            except AgentFailure as exc:
                logger.warning("verifier failed (%s); using template reasons", type(exc).__name__)
                reasons = {}
            span.set_attribute("verifier.explained", len(reasons))
        self.trace("verify", "verifier", f"{len(reasons)} of {len(top)} explained", started,
                   [s for c in top for s in c.opportunity.source_ids])
        return [(c, reasons.get(c.opportunity.opportunity_id) or default_reason(c)) for c in top]


async def discover(request: DiscoveryRequest, deps: AppDependencies) -> DiscoveryResponse:
    limit = deps.settings.workflow_timeout_seconds
    try:
        return await asyncio.wait_for(asyncio.to_thread(Run(request, deps).go), timeout=limit)
    except asyncio.TimeoutError as exc:
        raise WorkflowTimeoutError(f"discover ran past {limit} s") from exc


def application_is_ready(deps: AppDependencies) -> bool:
    s = deps.settings
    try:
        return bool(s.openrouter_api_key and s.model and deps.repository.is_ready())
    except Exception:
        return False
