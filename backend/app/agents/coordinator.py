"""Coordinator agent: decides the next step and hands work to the searcher or the verifier.

Centralized design: only the coordinator decides what happens next; the
searcher and the verifier never call each other. At each decision the code
offers only the steps that make sense in that state (an `enum`), so the loop
cannot go backwards or run forever:

    after a search with results  -> "verify" or "search" (other words, if a search is left)
    after a search with nothing  -> "finish" or "search" (other words, if a search is left)
    after the verifier           -> finish (no model call needed)

The loop stops after MAX_SEARCHES searches and one verification at most.
"""
from __future__ import annotations

from typing import Any

from .common import ask, obj

MAX_SEARCHES = 2

ROLE = """You coordinate the search in FURSAH, an app that finds opportunities in Saudi Arabia.
You see what the user asked for and what the last search found. Choose the next step:
- "verify": the results contain opportunities about the user's topic; send them to the verifier.
- "search": the results are missing or off-topic; search again with other words for the SAME topic
  (for example a synonym, a shorter form, or the English name of a tool such as Python, Excel, SQL,
  Power BI). Put those words in `search_words`. Never change the city, type, dates or budget.
- "finish": nothing about the topic was found and another search will not help."""


class Coordinator:
    def __init__(self, llm: Any) -> None:
        self.llm = llm

    def decide(self, allowed: list[str], state: dict) -> tuple[str, str | None]:
        """(next step, search words or None)."""
        schema = obj(next_step={"enum": allowed}, search_words={"type": ["string", "null"]})
        answer = ask(self.llm, ROLE, state, schema)
        words = (answer["search_words"] or "").strip() or None
        return answer["next_step"], words
