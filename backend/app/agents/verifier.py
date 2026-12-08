"""Verifier agent: reads the evidence for the shortlist, picks at most 3, and explains each in Arabic.

Tools it uses: tools.get_opportunity_details (facts with quotes and source_id)
and tools.check_deadline (can someone still register). The code calls the tools
for every shortlisted ID and hands the agent their results; the agent answers
with IDs from that list and a short reason grounded in those facts.
"""
from __future__ import annotations

from typing import Any

from ..models import Candidate
from ..tools import check_deadline, get_opportunity_details
from .common import ask, id_list, obj

MAX_PICKS = 3

ROLE = """You are the verifier for FURSAH. For each opportunity you get its facts (each with the exact
quote from the announcement) and its registration check. Pick at most 3 that best match the user's
request, best match first; keep the order you were given unless the evidence shows a better match.
For each pick write `reason`: one or two short Arabic sentences on why it fits the request, using
ONLY the facts given (never invent a fee, a date, a city or a requirement; if a fact is missing,
do not mention it as known)."""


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

    def pick(self, request_text: str, readable: list[str], candidates: list[Candidate],
             ids: list[str]) -> list[dict]:
        """[{opportunity_id, reason}], at most 3, IDs only from `ids`."""
        pick_schema = obj(opportunity_id={"type": "string", "enum": ids}, reason={"type": "string"})
        schema = obj(picks={"type": "array", "items": pick_schema, "maxItems": MAX_PICKS})
        data = {"user_request": request_text, "understood_as": readable,
                "opportunities": evidence(self.repository, candidates, ids, self.now)}
        answer = ask(self.llm, ROLE, data, schema)
        seen, picks = set(), []
        for pick in answer["picks"]:
            if pick["opportunity_id"] not in seen:
                seen.add(pick["opportunity_id"])
                picks.append(pick)
        return picks
