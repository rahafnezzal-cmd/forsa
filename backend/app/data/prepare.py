"""Block: build your opportunity store from the raw file.

Spec
----
prepare(raw_csv, out_dir) -> None
Run it with:  python -m app.data.prepare      (from backend/)

Input:  data/raw/raw_opportunities.csv (1,000 announcements).
        infrastructure.data_package.DatasetLoader already reads and checks it.
Output: files in `out_dir` (default: data/prepared/) that your
        OpportunityRepository loads. The format is yours (JSON, JSONL, SQLite).

Rules:
- Every source_id in the raw file ends up in your store, in an opportunity or
  in a list of announcements you set aside with the reason (not an
  opportunity, unreadable). Nothing disappears silently.
- Keep each announcement's original text unchanged.
- Running it twice gives the same output.

Check: checks/test_prepare.py runs prepare into a temporary folder and loads
it with your OpportunityRepository.
"""
from __future__ import annotations

import csv
import json
from pathlib import Path

from ..infrastructure.config import get_settings
from ..infrastructure.data_package import RAW_COLUMNS, canonical_csv_bytes, raw_csv_fingerprint
from ..models import Announcement, RawAnnouncement
from .extraction import extract_announcement
from .grouping import group_announcements
from .store import FORMAT_VERSION, encode_opportunity, store_path


def read_raw(raw_csv: Path) -> list[RawAnnouncement]:
    """Rows exactly as written: content is not stripped or re-encoded."""
    with open(raw_csv, encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        if reader.fieldnames != RAW_COLUMNS:
            raise ValueError(f"{raw_csv}: columns {reader.fieldnames} do not match {RAW_COLUMNS}")
        return [
            RawAnnouncement(r["source_id"], r["source_type"], r["source_name"], r["published_at"], r["content"])
            for r in reader
        ]


def why_set_aside(item: Announcement) -> str | None:
    """None if the announcement can be an opportunity, else the reason it cannot.

    Without a title there is nothing to show the user (the details page needs one),
    and without a type no filter can place it. Today no raw row hits this, but the
    rule keeps a bad row visible instead of silently broken.
    """
    if not item.value("title"):
        return "no title found in the announcement text"
    if not item.value("opportunity_type"):
        return "no opportunity type found in the announcement text"
    return None


def prepare(raw_csv: Path, out_dir: Path) -> None:
    raw_csv, out_dir = Path(raw_csv), Path(out_dir)
    rows = read_raw(raw_csv)

    usable: list[Announcement] = []
    skipped: dict[str, str] = {}
    for row in rows:
        try:
            item = extract_announcement(row)
        except Exception as exc:  # one unreadable row must not stop the other 999
            skipped[row.source_id] = f"could not be read: {type(exc).__name__}"
            continue
        reason = why_set_aside(item)
        if reason:
            skipped[row.source_id] = reason
        else:
            usable.append(item)

    opportunities = group_announcements(usable)
    store = {
        "format_version": FORMAT_VERSION,
        "raw_fingerprint": raw_csv_fingerprint(canonical_csv_bytes(raw_csv)),
        "opportunities": [encode_opportunity(o) for o in sorted(opportunities, key=lambda o: o.opportunity_id)],
        "skipped": dict(sorted(skipped.items())),
    }

    # Write to a temporary file, then rename: a crash never leaves half a store.
    out_dir.mkdir(parents=True, exist_ok=True)
    target = store_path(out_dir)
    temporary = target.with_suffix(".tmp")
    temporary.write_text(json.dumps(store, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    temporary.replace(target)

    print(f"prepare: {len(rows)} announcements -> {len(opportunities)} opportunities, "
          f"{len(skipped)} set aside -> {target}")


if __name__ == "__main__":
    data_dir = get_settings().data_dir
    prepare(data_dir / "raw" / "raw_opportunities.csv", data_dir / "prepared")
