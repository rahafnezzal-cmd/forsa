"""Searcher agent: runs the search tool and keeps the results that are really about the topic.

Tool it uses: tools.find_candidates (the same work as tools.search_opportunities).
The rules (availability, constraints) are applied by the tool, in code: the
agent can never bring back an opportunity the rules left out, and it cannot
change a hard filter. It may only change the topic words it searches with
(the coordinator can suggest some), and choose which results to keep.
"""
from __future__ import annotations

from dataclasses import replace
from typing import Any

from ..models import Candidate, SearchFilters
from ..schemas import UserProfile
from ..search.retrieval import covers_topic, tokens
from ..tools import candidate_summary, find_candidates
from .common import ask, id_list, obj

SHORTLIST = 5
SHOWN = 10  # results the agent sees per search

ROLE = """You are the searcher for FURSAH, an app that finds opportunities (courses, workshops,
internships, volunteering, events, competitions) in Saudi Arabia.
You get the user's topic and the results of a search tool that already applied every hard rule
(registration still possible, city, type, dates, budget). Keep, best first, at most 5 results whose
title is really about the user's topic. Leave out a result that only shares a common word with it.
`availability_state` "unknown" or `constraint_verdict` "unknown" is not a reason to leave it out.
If none is about the topic, keep none."""


class Searcher:
    def __init__(self, llm: Any, repository, profile: UserProfile, now) -> None:
        self.llm, self.repository, self.profile, self.now = llm, repository, profile, now

    def run_tool(self, filters: SearchFilters, words: str | None) -> list[Candidate]:
        # Other words may only narrow or rephrase the user's topic, never widen it: words
        # that leave no searchable term (e.g. only «برنامج») would match every opportunity
        # in the city, so the user's own topic is used instead.
        topic = words if words and tokens(words) else filters.topic
        found = find_candidates(self.repository, replace(filters, topic=topic), self.profile, self.now,
                                top_k=len(self.repository.all()))
        # Results for other words must still be about the user's own topic
        # (a re-search with «رسائل» once brought «تصميم رسائل صحية» to a writing request).
        return [c for c in found if answers_the_request(c) and covers_topic(filters.topic, c.opportunity)][:SHOWN]

    def shortlist(self, user_topic: str, results: list[Candidate], hint: str) -> tuple[list[str], str]:
        """(IDs the agent keeps, its note). Asked only when there are results."""
        ids = [c.opportunity.opportunity_id for c in results]
        schema = obj(keep=id_list(ids, SHORTLIST), note={"type": "string"})
        data = {
            "user_topic": user_topic,
            "coordinator_hint": hint,
            "results": [{k: v for k, v in candidate_summary(c).items() if k != "source_ids"} for c in results],
        }
        answer = ask(self.llm, ROLE, data, schema)
        return list(dict.fromkeys(answer["keep"])), answer["note"]


def answers_the_request(c: Candidate) -> bool:
    """False when a filter the user asked for depends on a fact the data does not state.

    The tool keeps such candidates as "unknown" (its spec); a recommendation may not:
    an unknown fee does not match a fee limit (GUIDE §5), and the same holds for a city,
    a date window, a duration, a type or a mode the user asked for. Two exceptions stay
    showable as "uncertain" with a caveat:
    - the fact is stated but announcements disagree (a conflict is uncertain, not absent);
    - required_skills: the filter comes from the profile, not from the request, and
      only 38 of 900 announcements state skills at all.
    """
    missing = [f for f in c.constraints.unknowns
               if f != "required_skills" and f not in c.opportunity.conflicts]
    return not missing
