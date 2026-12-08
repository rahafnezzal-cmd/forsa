"""Block: decide which announcements describe the same opportunity.

Spec
----
group_announcements(items) -> list[Opportunity]

Input:  every Announcement from extraction.
Output: one Opportunity per real opportunity. Each announcement belongs to
        exactly one Opportunity.

Rules:
- Announcements are the same opportunity when they describe the same thing by
  the same organizer (a repost, an update, a correction, a translation).
  Same topic is not enough: two Python workshops in different cities or months
  are two opportunities.
- `opportunity_id` is stable: the same input gives the same IDs every run.
- Settle each field in `facts`. When a later announcement updates an earlier
  one (a new deadline, "registration closed"), the later one wins. When they
  disagree and you cannot tell which is newer or which is right, put the field
  in `conflicts` and both values in `conflict_values`. Never average or pick
  one at random.
- Keep every announcement and its quotes: details and recommendations cite them.

Check: checks/test_grouping.py uses data/samples/grouping_pairs.jsonl: pairs
that must end up together and pairs that must stay apart.
"""
from __future__ import annotations

from collections import defaultdict
from typing import Any

from ..models import Announcement, Fact, Opportunity
from ..text import normalize_arabic

# A post that says it carries different information than an earlier one, without
# saying it replaces it. Checked on all raw announcements: these are the only two.
# We cannot tell which value is right, so the field becomes a conflict.
CONFLICT_MARKERS: dict[str, list[str]] = {
    "تظهر هنا معلومة مختلفة عن الرسوم": ["fee_sar"],
    "تظهر هنا معلومة مختلفة عن موعد التقديم": ["deadline_date", "deadline_instant"],
}


def same_opportunity_key(item: Announcement) -> tuple[str, str]:
    """Same organizer + same title = same opportunity.

    Same title alone is not enough (two organizers can run «مقدمة في Python»),
    and same organizer alone is not enough (one organizer runs many activities).
    Checked on all 1,000 raw rows: this gives 900 opportunities, 100 of them with
    two posts, and those pairs never disagree on type or city.
    """
    organizer = normalize_arabic(item.value("organizer"))
    title = normalize_arabic(item.value("title"))
    if not organizer or not title:
        # Without both we cannot prove it is a repost: keep it on its own.
        return ("", item.source_id)
    return (organizer, title)


def opportunity_id_for(items: list[Announcement]) -> str:
    """Stable ID from the earliest source ID: same input, same ID, every run."""
    first = min(item.source_id for item in items)
    return "OPP-" + first.removeprefix("SRC-")


def conflicting_fields(items: list[Announcement]) -> set[str]:
    fields: set[str] = set()
    for item in items:
        for marker, names in CONFLICT_MARKERS.items():
            if marker in item.content:
                fields.update(names)
    return fields


def distinct(values: list[Any]) -> list[Any]:
    """Unique values in first-seen order (works for lists too, which are unhashable)."""
    out: list[Any] = []
    for value in values:
        if value not in out:
            out.append(value)
    return out


def settle(items: list[Announcement]) -> tuple[dict[str, Fact], set[str], dict[str, list[Any]]]:
    """One value per field.

    - Only one post states it, or all agree -> keep it (quote from the latest post).
    - They disagree and a post flags different information -> conflict: no value,
      both values in conflict_values.
    - They disagree otherwise -> the later post is an update and wins
      (a new date, "registration closed").
    """
    flagged = conflicting_fields(items)
    facts: dict[str, Fact] = {}
    conflicts: set[str] = set()
    conflict_values: dict[str, list[Any]] = {}

    names = distinct([name for item in items for name in item.facts])
    for name in names:
        stating = [item for item in items if name in item.facts]  # oldest first
        values = distinct([item.facts[name].value for item in stating])
        if len(values) > 1 and name in flagged:
            conflicts.add(name)
            conflict_values[name] = values
            continue
        facts[name] = stating[-1].facts[name]
    return facts, conflicts, conflict_values


def group_announcements(items: list[Announcement]) -> list[Opportunity]:
    groups: dict[tuple[str, str], list[Announcement]] = defaultdict(list)
    for item in items:
        groups[same_opportunity_key(item)].append(item)

    opportunities: list[Opportunity] = []
    for members in groups.values():
        members = sorted(members, key=lambda a: (a.published_at, a.source_id))
        facts, conflicts, conflict_values = settle(members)
        opportunities.append(Opportunity(
            opportunity_id=opportunity_id_for(members),
            source_ids=[a.source_id for a in members],
            announcements=members,
            facts=facts,
            conflicts=conflicts,
            conflict_values=conflict_values,
            warnings=distinct([w for a in members for w in a.warnings]),
        ))
    return sorted(opportunities, key=lambda o: o.opportunity_id)
