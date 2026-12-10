"""Block: rank candidates by how well they match the topic.

Spec
----
search(text, candidates, top_k) -> list[Candidate]

Input:  the topic text (Arabic, may mix in English such as "Power BI"), the
        candidates that passed the rules, and how many to return.
Output: at most `top_k` candidates, best first, each with `score` set
        (higher is better). Candidates with no real match are left out.

Rules:
- Match on the opportunity's own words (title, description quotes), not on
  the city or type: those are filters, already applied.
- Arabic needs normalizing before matching: أ/إ/آ -> ا, ة -> ه, ى -> ي,
  remove tashkeel and tatweel.
- Any method is fine: keywords (BM25), embeddings, or the model as a reranker.

Check: checks/test_retrieval.py: for sample topics, the expected opportunity
is in your top results.

Method (Rahaf's choice for now: keywords; embeddings may be added later as a
reranker, see docs/PROJECT_LOG.md): BM25 over the title and over the
announcement text, the title weighted higher. No network, no key.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import replace
from functools import lru_cache

from ..models import Candidate, Opportunity
from ..text import normalize_arabic

# BM25 constants (the usual defaults).
K1 = 1.5
B = 0.75
TITLE_WEIGHT = 3.0  # a word in the title says more about the topic than one in the text

# Words that say nothing about a topic. Compared after normalize_arabic and
# after the article «ال» is removed.
STOPWORDS = {
    "في", "من", "الي", "علي", "عن", "مع", "او", "و", "ثم", "هذا", "هذه", "ذلك", "تلك",
    "التي", "الذي", "كل", "بعد", "قبل", "حتي", "عند", "بين", "لكل", "دون", "غير",
    "ابحث", "اريد", "ابي", "ودي", "عن", "اي", "ما", "لا", "هل", "انا",
    "دوره", "ورشه", "تدريب", "فعاليه", "مسابقه", "تطوع", "فرصه", "برنامج", "نشاط",
    "the", "a", "an", "of", "in", "and", "for", "to", "with", "on",
}

# The data writes these tools in Latin letters (Power BI 79 rows, Python 72,
# SQL 70, Excel 66 in the raw file); users often write them in Arabic letters.
# Keys are already normalized (normalize_arabic).
ALIASES = {
    "بايثون": "python", "بايثن": "python",
    "اكسل": "excel", "اكسيل": "excel",
    "باور بي اي": "power bi", "باور بي": "power bi", "باوربي": "power bi",
    "اس كيو ال": "sql", "سيكوال": "sql",
}
# An optional «و»/«ب» in front («وبايثون», «باكسل») belongs to the sentence, not the name.
_ALIAS = re.compile(r"(?<!\w)(?:و|ب)?(" + "|".join(sorted(map(re.escape, ALIASES), key=len, reverse=True)) + r")(?!\w)")

# Prefixes that glue onto an Arabic word: و/ب/ل/ف + «ال», «لل».
_ARTICLE = re.compile(r"^(?:و|ب|ف|ك)?(?:ال|لل)(?=..)")
_TOKEN = re.compile(r"\w+")


def tokens(text: str | None) -> list[str]:
    """Normalized words: one spelling, no article, no stopwords, no 1-letter words."""
    words = []
    text = _ALIAS.sub(lambda m: ALIASES[m.group(1)], normalize_arabic(text))
    for word in _TOKEN.findall(text):
        word = _ARTICLE.sub("", word)
        if len(word) > 1 and word not in STOPWORDS:
            words.append(word)
    return words


@lru_cache(maxsize=4096)
def _text_tokens(title: str, content: str) -> tuple[tuple[str, ...], tuple[str, ...]]:
    return tuple(tokens(title)), tuple(tokens(content))


def fields(opp: Opportunity) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """(title words, text words) of an opportunity. Text = its latest announcement."""
    title = opp.value("title") or ""
    content = opp.announcements[-1].content if opp.announcements else ""
    return _text_tokens(title, content)


class _BM25:
    """BM25 over one field of a list of documents."""

    def __init__(self, documents: list[tuple[str, ...]]) -> None:
        self.counts = [Counter(d) for d in documents]
        self.lengths = [len(d) for d in documents]
        self.average = (sum(self.lengths) / len(documents)) or 1.0
        n = len(documents)
        frequency = Counter(word for d in documents for word in set(d))
        # +1 keeps the weight positive even for a word in most documents.
        self.idf = {w: math.log(1 + (n - f + 0.5) / (f + 0.5)) for w, f in frequency.items()}

    def score(self, i: int, query: list[str]) -> float:
        counts, length = self.counts[i], self.lengths[i]
        total = 0.0
        for word in query:
            tf = counts.get(word, 0)
            if tf:
                total += self.idf[word] * tf * (K1 + 1) / (tf + K1 * (1 - B + B * length / self.average))
        return total


# Relevance shown to the user: how much of the topic an opportunity covers.
TITLE_HIT, TEXT_HIT = 1.0, 0.7


def covers_topic(text: str | None, opp: Opportunity) -> bool:
    """At least half of the topic words are in the title: the title names the topic.

    A shared word in the text only («تصميم» + «مبسطة» in the description of
    «تصميم رسائل صحية») is not the same topic.
    """
    query = set(tokens(text))
    if not query:
        return True  # no topic words: the filters alone decide
    title_words = set(fields(opp)[0])
    return len(query & title_words) * 2 >= len(query)


def topic_coverage(text: str | None, opp: Opportunity) -> float | None:
    """Share of the topic words found in the opportunity, 0..1.

    A word in the title counts 1, a word only in the text counts 0.7.
    None when the request has no topic words (then there is nothing to measure).
    Unlike the BM25 score, this does not depend on the other results.
    """
    query = list(dict.fromkeys(tokens(text)))
    if not query:
        return None
    title_words, content_words = (set(f) for f in fields(opp))
    hits = sum(TITLE_HIT if w in title_words else TEXT_HIT if w in content_words else 0.0 for w in query)
    return hits / len(query)


def search(text: str, candidates: list[Candidate], top_k: int = 10) -> list[Candidate]:
    query = list(dict.fromkeys(tokens(text)))
    if not query or not candidates or top_k <= 0:
        return []

    split = [fields(c.opportunity) for c in candidates]
    titles = _BM25([t for t, _ in split])
    contents = _BM25([c for _, c in split])

    scored = []
    for i, candidate in enumerate(candidates):
        # A real match names at least half of the topic words in its title: one
        # shared common word («مقدمه»), or words found only in the text, is not the topic.
        if len(set(query) & set(split[i][0])) * 2 < len(query):
            continue
        score = TITLE_WEIGHT * titles.score(i, query) + contents.score(i, query)
        if score > 0:
            scored.append((score, i))

    # Best first; equal scores keep a stable order by opportunity id.
    scored.sort(key=lambda s: (-s[0], candidates[s[1]].opportunity.opportunity_id))
    return [replace(candidates[i], score=round(score, 4)) for score, i in scored[:top_k]]
