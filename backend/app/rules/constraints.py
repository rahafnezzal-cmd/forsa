"""Block: does an opportunity fit what the user asked for and who they are?

Spec
----
check_constraints(opp, filters, profile) -> ConstraintResult

Input:  an Opportunity, the SearchFilters from understanding, and the
        UserProfile from the request (schemas.py).
Output: verdict "fits", "fails" or "unknown", with `reasons` (why it fails),
        `unknowns` (which fields the data does not state) and
        `missing_profile_fields` (what the user would need to tell us).

Rules of meaning (the check tests each one):
- City: fits when the city is one the user asked for, or the opportunity can be
  joined remotely (online, or remote participation allowed and attendance not
  required). No city stated and not remote -> unknown.
- Type and delivery mode: must be one asked for, when any were asked for.
  A type in `excluded_types` fails.
- Dates: the opportunity must fall inside available_from..available_to when
  either is given. A missing start or end date -> unknown, not fits.
- Budget: an unknown fee is not free. fee_sar missing -> unknown; fee_sar over
  max_budget_sar -> fails; 0 fits any budget.
- Duration: over max_duration_days fails; missing -> unknown.
- Skills: required_skills `[]` means none are needed -> fits. `None` means the
  announcement does not say -> unknown. A required skill the profile lacks
  fails; profile.skills None means the user has not said -> put "skills" in
  missing_profile_fields.
- Eligibility (who may apply) is not registration status. Registration is the
  availability block's job; do not check it here.
- A field in `opp.conflicts` that a filter depends on -> unknown.
- Overall: any fail -> "fails"; else any unknown -> "unknown"; else "fits".

Check: checks/test_constraints.py.
"""
from __future__ import annotations

from typing import Any

from ..models import ConstraintResult, Opportunity, SearchFilters
from ..schemas import UserProfile
from ..text import normalize_arabic


class _Collector:
    """Gathers what each rule found; the verdict is decided once, at the end."""

    def __init__(self) -> None:
        self.reasons: list[str] = []
        self.unknowns: list[str] = []
        self.missing_profile_fields: list[str] = []

    def fail(self, reason: str) -> None:
        self.reasons.append(reason)

    def unknown(self, field: str) -> None:
        if field not in self.unknowns:
            self.unknowns.append(field)

    def missing(self, field: str) -> None:
        if field not in self.missing_profile_fields:
            self.missing_profile_fields.append(field)

    def result(self) -> ConstraintResult:
        if self.reasons:
            verdict = "fails"
        elif self.unknowns or self.missing_profile_fields:
            verdict = "unknown"
        else:
            verdict = "fits"
        return ConstraintResult(verdict, self.reasons, self.unknowns, self.missing_profile_fields)


def known(opp: Opportunity, field: str) -> tuple[bool, Any]:
    """(True, value) when the data settles the field; (False, None) when it is missing or in conflict.

    A conflict is never read as one side: the field counts as unknown.
    """
    if field in opp.conflicts:
        return False, None
    value = opp.value(field)
    return value is not None, value


def check_constraints(opp: Opportunity, filters: SearchFilters, profile: UserProfile) -> ConstraintResult:
    found = _Collector()
    check_city(opp, filters, found)
    check_type(opp, filters, found)
    check_delivery_mode(opp, filters, found)
    check_dates(opp, filters, found)
    check_budget(opp, filters, found)
    check_duration(opp, filters, found)
    check_skills(opp, profile, found)
    # Registration status is deliberately not checked: that is rules.availability.
    return found.result()


# --- one rule each ------------------------------------------------------------

def can_join_remotely(opp: Opportunity) -> bool | None:
    """True / False when the data says; None when it cannot tell."""
    ok, mode = known(opp, "delivery_mode")
    if ok and mode == "online":
        return True
    _, remote = known(opp, "remote_participation_allowed")
    _, attendance = known(opp, "physical_attendance_required")
    if remote is True and attendance is False:
        return True
    if remote is True and attendance is None:
        return None  # remote is allowed, but we do not know if attending is still required
    return False


def check_city(opp: Opportunity, filters: SearchFilters, found: _Collector) -> None:
    if not filters.cities:
        return
    remote = can_join_remotely(opp)
    if remote is True:
        return
    ok, city = known(opp, "city")
    if not ok:
        found.unknown("city")
        return
    wanted = {normalize_arabic(c) for c in filters.cities}
    if normalize_arabic(city) in wanted:
        return
    if remote is None:
        found.unknown("physical_attendance_required")
        return
    found.fail(f"It takes place in {city}, not in {', '.join(filters.cities)}, and cannot be joined remotely.")


def check_type(opp: Opportunity, filters: SearchFilters, found: _Collector) -> None:
    if not filters.opportunity_types and not filters.excluded_types:
        return
    ok, kind = known(opp, "opportunity_type")
    if not ok:
        found.unknown("opportunity_type")
        return
    if kind in filters.excluded_types:
        found.fail(f"It is a {kind}, a type the user excluded.")
    elif filters.opportunity_types and kind not in filters.opportunity_types:
        found.fail(f"It is a {kind}, not one of {', '.join(filters.opportunity_types)}.")


def check_delivery_mode(opp: Opportunity, filters: SearchFilters, found: _Collector) -> None:
    if not filters.delivery_modes:
        return
    ok, mode = known(opp, "delivery_mode")
    if not ok:
        found.unknown("delivery_mode")
    elif mode not in filters.delivery_modes:
        found.fail(f"It is {mode}, not {', '.join(filters.delivery_modes)}.")


def check_dates(opp: Opportunity, filters: SearchFilters, found: _Collector) -> None:
    has_start, start = known(opp, "start_date")
    has_end, end = known(opp, "end_date")

    if filters.available_from:
        if not has_start:
            found.unknown("start_date")
        elif start < filters.available_from:
            found.fail(f"It starts on {start.isoformat()}, before {filters.available_from.isoformat()}.")

    if filters.available_to:
        if has_end and end > filters.available_to:
            found.fail(f"It ends on {end.isoformat()}, after {filters.available_to.isoformat()}.")
        elif has_start and start > filters.available_to:
            # No end date needed to know it is outside the window.
            found.fail(f"It starts on {start.isoformat()}, after {filters.available_to.isoformat()}.")
        elif not has_end:
            found.unknown("end_date")


def check_budget(opp: Opportunity, filters: SearchFilters, found: _Collector) -> None:
    if filters.max_budget_sar is None:
        return
    ok, fee = known(opp, "fee_sar")
    if not ok:
        found.unknown("fee_sar")  # an unknown fee is not free
    elif fee > filters.max_budget_sar:
        found.fail(f"The fee is {fee} SAR, over the {filters.max_budget_sar} SAR limit.")


def check_duration(opp: Opportunity, filters: SearchFilters, found: _Collector) -> None:
    if filters.max_duration_days is None:
        return
    ok, days = known(opp, "duration_days")
    if not ok:
        found.unknown("duration_days")
    elif days > filters.max_duration_days:
        found.fail(f"It lasts {days} days, over the {filters.max_duration_days}-day limit.")


def check_skills(opp: Opportunity, profile: UserProfile, found: _Collector) -> None:
    ok, required = known(opp, "required_skills")
    if not ok:
        found.unknown("required_skills")  # None = not stated, not "none needed"
        return
    if not required:
        return  # [] = no skills needed
    if profile.skills is None:
        found.missing("skills")  # the user has not told us, so this is not a failure
        return
    has = {normalize_arabic(s.name) for s in profile.skills}
    lacking = [skill for skill in required if normalize_arabic(skill) not in has]
    if lacking:
        found.fail(f"It requires {', '.join(lacking)}, which the profile does not list.")
