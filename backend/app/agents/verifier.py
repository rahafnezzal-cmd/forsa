"""Verifier agent: reads the evidence for the chosen opportunities and explains each in Arabic.

Tools it uses: tools.get_opportunity_details (facts with quotes and source_id)
and tools.check_deadline (can someone still register). The code calls the tools
for every ID and hands the agent their results; the agent answers with one
reason per ID, grounded in those facts.

It does not choose or drop: the rules in code decided eligibility and the
searcher decided the topic. An early version let it pick, and it dropped online
opportunities as "not in the requested city", which the rules allow.
"""
from __future__ import annotations

from typing import Any

from ..models import Candidate
from ..tools import check_deadline, get_opportunity_details
from .common import ask, obj

MAX_PICKS = 3

ROLE = """You are the verifier for FURSAH. You get up to 3 opportunities already checked against the
user's request by the app's rules, each with its facts (and the exact quote from the announcement)
and its registration check. For EACH one write `reason`: one or two short Arabic sentences on why it
matches the request, using ONLY the facts given. Never invent a fee, a date, a city or a requirement;
if a fact is missing, do not present it as known. An online opportunity can be joined from any city."""


def evidence(repository, candidates: list[Candidate], ids: list[str], now) -> list[dict]:
    """Tool results for each ID, as the agent sees them."""
    rows = []
    for opportunity_id in ids:
        details = get_opportunity_details(opportunity_id, candidates)
        deadline = check_deadline(repository, opportunity_id, now)
        facts = {name: {"value": f["value"], "quote": f["quote"]} for name, f in details["facts"].items()}
        rows.append({"opportunity_id": opportunity_id, "facts": facts, "conflicts": details["conflicts"],
                     "registration": {"state": deadline["state"], "reason": deadline["reason"]}})
    return rows


class Verifier:
    def __init__(self, llm: Any, repository, now) -> None:
        self.llm, self.repository, self.now = llm, repository, now

    def explain(self, request_text: str, readable: list[str], candidates: list[Candidate],
                ids: list[str]) -> dict[str, str]:
        """{opportunity_id: reason} for the given IDs (an ID it skips gets the template reason)."""
        item = obj(opportunity_id={"type": "string", "enum": ids}, reason={"type": "string"})
        schema = obj(explanations={"type": "array", "items": item, "maxItems": len(ids)})
        data = {"user_request": request_text, "understood_as": readable,
                "opportunities": evidence(self.repository, candidates, ids, self.now)}
        answer = ask(self.llm, ROLE, data, schema)
        reasons: dict[str, str] = {}
        for entry in answer["explanations"]:
            reasons.setdefault(entry["opportunity_id"], entry["reason"].strip())
        return reasons
