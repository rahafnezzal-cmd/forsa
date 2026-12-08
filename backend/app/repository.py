"""Block: load your prepared store and answer lookups.

Spec
----
OpportunityRepository(data_dir)        data_dir is the project's data/ folder;
                                       your store is in data_dir / "prepared".
  is_ready() -> bool                   True when the store loads. The server's
                                       /ready check calls it; never raise here.
  all() -> list[Opportunity]           every opportunity.
  skipped() -> dict[str, str]          source_id -> why it is not in any
                                       opportunity (may be empty).
  get(opportunity_id) -> Opportunity | None
  get_details(opportunity_id, now) -> OpportunityDetailsResponse | None
                                       what the details page shows; None for an
                                       unknown ID (the server answers 404).

Rules:
- Load once and keep it in memory; the server creates one repository.
- get_details fills OpportunityDetailsResponse (schemas.py) from the settled
  facts: unknown fields stay None, `source_ids` lists every announcement,
  `application_status` comes from rules.availability, `data_warnings` lists
  conflicts in words a user understands.

Check: checks/test_repository.py.
"""
from __future__ import annotations

import json
import logging
from datetime import date, datetime
from pathlib import Path
from typing import Any

from .data.store import FORMAT_VERSION, decode_opportunity, store_path
from .models import UNPARSED_DATE, Opportunity
from .rules.availability import availability
from .schemas import EligibilityRequirements, OpportunityDetailsResponse

logger = logging.getLogger(__name__)

# What a conflict means for the user, per field. Shown on the details page.
CONFLICT_WORDS: dict[str, str] = {
    "fee_sar": "الإعلانات المنشورة عن هذه الفرصة تذكر رسومًا مختلفة؛ تأكد من الرسوم لدى الجهة المنظمة.",
    "deadline_date": "الإعلانات المنشورة عن هذه الفرصة تذكر مواعيد تقديم مختلفة؛ تأكد من آخر موعد لدى الجهة المنظمة.",
    "deadline_instant": "الإعلانات المنشورة عن هذه الفرصة تذكر مواعيد تقديم مختلفة؛ تأكد من آخر موعد لدى الجهة المنظمة.",
}
OTHER_CONFLICT = "الإعلانات المنشورة عن هذه الفرصة تختلف في بعض تفاصيلها؛ تأكد منها لدى الجهة المنظمة."
WARNING_WORDS: dict[str, str] = {
    UNPARSED_DATE: "أحد الإعلانات يذكر تاريخًا لم نتمكن من قراءته؛ راجع النص الأصلي.",
}


def iso(value: date | datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def distinct(items: list[str]) -> list[str]:
    return list(dict.fromkeys(items))


class OpportunityRepository:
    def __init__(self, data_dir: Path) -> None:
        self.data_dir = Path(data_dir)
        self._by_id: dict[str, Opportunity] = {}
        self._skipped: dict[str, str] = {}
        self._fingerprint: str | None = None
        self._ready = False
        self._load()

    def _load(self) -> None:
        """Read the store once. A missing or broken store leaves the repository not ready."""
        path = store_path(self.data_dir / "prepared")
        try:
            data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
            if data.get("format_version") != FORMAT_VERSION:
                raise ValueError(f"format_version {data.get('format_version')!r}, expected {FORMAT_VERSION}")
            opportunities = [decode_opportunity(o) for o in data["opportunities"]]
            self._by_id = {o.opportunity_id: o for o in opportunities}
            self._skipped = dict(data["skipped"])
            self._fingerprint = data.get("raw_fingerprint")
            self._ready = bool(self._by_id)
        except FileNotFoundError:
            logger.warning("No prepared store at %s; run: python -m app.data.prepare", path)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            logger.error("Prepared store at %s could not be loaded: %s", path, exc)

    def is_ready(self) -> bool:
        return self._ready

    def all(self) -> list[Opportunity]:
        return list(self._by_id.values())

    def skipped(self) -> dict[str, str]:
        return dict(self._skipped)

    def get(self, opportunity_id: str) -> Opportunity | None:
        return self._by_id.get(opportunity_id)

    def get_details(self, opportunity_id: str, now: datetime) -> OpportunityDetailsResponse | None:
        opp = self.get(opportunity_id)
        if opp is None:
            return None

        mandatory = opp.value("mandatory_requirements")
        preferred = opp.value("preferred_requirements")
        eligibility = None
        if mandatory is not None or preferred is not None:
            eligibility = EligibilityRequirements(mandatory=mandatory, preferred=preferred)

        return OpportunityDetailsResponse(
            evidence_version=self._fingerprint,
            opportunity_id=opp.opportunity_id,
            title=opp.value("title"),
            opportunity_type=opp.value("opportunity_type"),
            location=opp.value("city"),
            delivery_mode=opp.value("delivery_mode"),
            start_date=iso(opp.value("start_date")),
            end_date=iso(opp.value("end_date")),
            remote_participation_allowed=opp.value("remote_participation_allowed"),
            physical_attendance_required=opp.value("physical_attendance_required"),
            duration=opp.value("duration_days"),
            application_url=opp.value("application_url"),
            # A deadline with a time is more precise than the date alone.
            deadline=iso(opp.value("deadline_instant") or opp.value("deadline_date")),
            application_status=availability(opp, now).state,
            eligibility_requirements=eligibility,
            required_skills=opp.value("required_skills"),
            cost=opp.value("fee_sar"),  # None stays None: unknown fee is not free
            source_ids=list(opp.source_ids),
            last_verified_at=max(a.published_at for a in opp.announcements).isoformat(),
            data_warnings=self._warnings(opp),
        )

    @staticmethod
    def _warnings(opp: Opportunity) -> list[str]:
        words = [CONFLICT_WORDS.get(name, OTHER_CONFLICT) for name in sorted(opp.conflicts)]
        words += [WARNING_WORDS[w] for w in opp.warnings if w in WARNING_WORDS]
        return distinct(words)
