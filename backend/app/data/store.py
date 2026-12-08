"""The prepared store on disk: one JSON file, written by prepare, read by the repository.

JSON has no date, datetime or set, so dates are saved as {"$date": "..."} and
datetimes as {"$datetime": "..."}, and read back into the same Python types.
Keeping both directions in one file means they cannot drift apart.
"""
from __future__ import annotations

from datetime import date, datetime
from pathlib import Path
from typing import Any

from ..models import Announcement, Fact, Opportunity

STORE_FILE = "store.json"
FORMAT_VERSION = 1


def store_path(prepared_dir: Path) -> Path:
    return Path(prepared_dir) / STORE_FILE


# --- values -------------------------------------------------------------

def encode_value(value: Any) -> Any:
    # datetime first: a datetime is also a date.
    if isinstance(value, datetime):
        return {"$datetime": value.isoformat()}
    if isinstance(value, date):
        return {"$date": value.isoformat()}
    if isinstance(value, list):
        return [encode_value(item) for item in value]
    return value


def decode_value(value: Any) -> Any:
    if isinstance(value, dict):
        if "$datetime" in value:
            return datetime.fromisoformat(value["$datetime"])
        if "$date" in value:
            return date.fromisoformat(value["$date"])
    if isinstance(value, list):
        return [decode_value(item) for item in value]
    return value


def encode_facts(facts: dict[str, Fact]) -> dict[str, Any]:
    return {name: {"value": encode_value(f.value), "quote": f.quote} for name, f in facts.items()}


def decode_facts(data: dict[str, Any]) -> dict[str, Fact]:
    return {name: Fact(decode_value(f["value"]), f["quote"]) for name, f in data.items()}


# --- records ------------------------------------------------------------

def encode_announcement(item: Announcement) -> dict[str, Any]:
    return {
        "source_id": item.source_id,
        "published_at": item.published_at.isoformat(),
        "content": item.content,
        "facts": encode_facts(item.facts),
        "warnings": list(item.warnings),
    }


def decode_announcement(data: dict[str, Any]) -> Announcement:
    return Announcement(
        source_id=data["source_id"],
        published_at=datetime.fromisoformat(data["published_at"]),
        content=data["content"],
        facts=decode_facts(data["facts"]),
        warnings=list(data["warnings"]),
    )


def encode_opportunity(opp: Opportunity) -> dict[str, Any]:
    return {
        "opportunity_id": opp.opportunity_id,
        "source_ids": list(opp.source_ids),
        "announcements": [encode_announcement(a) for a in opp.announcements],
        "facts": encode_facts(opp.facts),
        "conflicts": sorted(opp.conflicts),  # a set has no order; sort it so the file is stable
        "conflict_values": {k: encode_value(v) for k, v in opp.conflict_values.items()},
        "warnings": list(opp.warnings),
    }


def decode_opportunity(data: dict[str, Any]) -> Opportunity:
    return Opportunity(
        opportunity_id=data["opportunity_id"],
        source_ids=list(data["source_ids"]),
        announcements=[decode_announcement(a) for a in data["announcements"]],
        facts=decode_facts(data["facts"]),
        conflicts=set(data["conflicts"]),
        conflict_values={k: decode_value(v) for k, v in data["conflict_values"].items()},
        warnings=list(data["warnings"]),
    )
