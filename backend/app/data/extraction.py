"""Block: read one raw announcement into facts.

Spec
----
extract_announcement(row, llm=None) -> Announcement

Input:  one RawAnnouncement (a row of data/raw/raw_opportunities.csv).
        `llm` is optional: pass a ModelClient if you want the model to help.
Output: an Announcement whose `facts` hold every fact the text states, each as
        Fact(value, quote). The keys and value types are listed in models.py
        (Announcement). Dates are `date`; a deadline with a time of day is an
        aware `datetime` in Riyadh time (deadline_instant).

Rules:
- `quote` is copied exactly from `row.content`, so it can be found in it.
- Unknown stays unknown: if the text does not state a fact, leave the key out.
  A fee that is not stated is not 0; a missing city is not the user's city.
- "Free" / «مجاني» is fee_sar = 0 with a quote; silence is no fee_sar at all.
- required_skills: [] only when the text says no skills are needed; leave the
  key out when it says nothing.
- If the text mentions a date you cannot read, add UNPARSED_DATE (models.py)
  to `warnings` instead of guessing.
- `published_at` is parsed from row.published_at (ISO 8601).

Example:
  content «ورشة بايثون حضورية في جدة، التسجيل مجاني ويغلق 20 أكتوبر 2026»
  -> facts: opportunity_type=workshop, city=جدة, delivery_mode=in_person,
            fee_sar=0, deadline_date=2026-10-20, each with its quote.

Check: checks/test_extraction.py compares your facts with
data/samples/labelled_announcements.jsonl.
"""
from __future__ import annotations

import re
from datetime import date, datetime

from pathlib import Path

from ..clock import RIYADH
from ..infrastructure.data_package import load_profile_catalog
from ..models import UNPARSED_DATE, Announcement, Fact, RawAnnouncement

DATA_DIR = Path(__file__).resolve().parents[3] / "data"

# Known cities come from the same list the form uses (data/profile-options.json),
# so a city we extract can later be compared with the user's city.
# Longest names first, so «المدينة المنورة» is tried before shorter names.
CITIES: list[str] = sorted(load_profile_catalog(DATA_DIR)["CITIES"], key=len, reverse=True)
# Short forms seen in the announcements -> the name used in the form.
CITY_ALIASES: dict[str, str] = {"مكة": "مكة المكرمة"}


# Each opportunity type and the exact phrases that announce it.
# Built from the labelled sample, then checked on all 1,000 raw announcements:
# every announcement matches exactly one type.
TYPE_PHRASES: dict[str, list[str]] = {
    "course": ["دورة من عدة لقاءات", "برنامج تعليمي متسلسل", "دورة تدريبية"],
    "workshop": ["ورشة تطبيقية", "ورشة عمل", "جلسة تدريبية عملية"],
    "internship": ["تدريب ميداني", "تدريب عملي داخل مقر العمل", "تدريب مهني داخل المؤسسة"],
    "volunteering": ["مهمة تطوعية مجتمعية", "فرصة للتطوع", "نشاط تطوعي"],
    "event": ["أمسية معرفية", "فعالية حوارية", "لقاء مفتوح"],
    "competition": ["منافسة لتطوير فكرة", "مسابقة فرق", "تحدي تنافسي"],
}

# Delivery mode phrases. Checked on all raw announcements: each has exactly one.
ONLINE_PHRASE = "المشاركة عن بعد بالكامل"
HYBRID_PHRASE = "البداية حضورية في"
IN_PERSON_PHRASES = ["العمل حضوري داخل مقر", "الحضور في"]
# Hybrid announcements say the first meeting must be attended on site.
ON_SITE_REQUIRED_PHRASE = "يتطلب إكمال البرنامج حضور اللقاء الأول في الموقع"


ARABIC_MONTHS: dict[str, int] = {
    "يناير": 1, "فبراير": 2, "مارس": 3, "أبريل": 4, "إبريل": 4, "مايو": 5, "يونيو": 6,
    "يوليو": 7, "أغسطس": 8, "سبتمبر": 9, "أكتوبر": 10, "نوفمبر": 11, "ديسمبر": 12,
}
# «23 أكتوبر 2026». The day and year must be digits around the month name, so a
# word such as «الممارسة» (which contains «مارس») is never read as a date.
DATE = r"(\d{1,2}) (" + "|".join(ARABIC_MONTHS) + r") (\d{4})"
# Optional time after a deadline: «الساعة 17:00».
TIME = r"(?: الساعة (\d{1,2}):(\d{2}))?"

# Each date fact and the patterns that state it. When several match, the later
# pattern wins: an update («تغيّر الموعد من ... إلى ...») is the newer value.
DATE_PATTERNS: dict[str, list[str]] = {
    "start_date": [
        r"يبدأ البرنامج يوم " + DATE,
        r"نشاط ليوم واحد بتاريخ " + DATE,
        r"تغيّر الموعد من \d{1,2} \S+ \d{4} إلى " + DATE,
    ],
    "end_date": [
        r"ينتهي يوم " + DATE,
        r"نشاط ليوم واحد بتاريخ " + DATE,
    ],
    "deadline_date": [
        r"آخر يوم للتقديم " + DATE + TIME,
        r"مُدد آخر يوم للتقديم من \d{1,2} \S+ \d{4} إلى " + DATE + TIME,
    ],
    "registration_opens_date": [
        r"يفتح يوم " + DATE,
        r"يُعاد فتح التسجيل يوم " + DATE,
    ],
}

# Registration status phrases, checked on all raw announcements:
# each states at most one status; 300 state none, so they stay unknown.
STATUS_PHRASES: dict[str, list[str]] = {
    "open": ["تُستقبل الطلبات الآن", "باب المشاركة مفتوح", "التسجيل مفتوح"],
    "not_open_yet": ["لم يبدأ التسجيل بعد"],
    "closed": ["انتهى استقبال الطلبات", "باب التقديم مغلق"],
    "full": ["أُغلق التسجيل لاكتمال المقاعد"],
    "cancelled": ["أُلغيت هذه الفرصة", "تم إلغاء النشاط", "اعتذر المنظمون عن إقامة البرنامج وألغوه"],
    "paused": ["أوقفنا استقبال الطلبات مؤقتاً"],
}


def find_sentence(text: str, word: str) -> str | None:
    """Return the first sentence or clause of `text` that contains `word`, copied exactly."""
    for sentence in re.split(r"[.\n؛]", text):
        if word in sentence:
            return sentence.strip()
    return None


def extract_opportunity_type(text: str, facts: dict[str, Fact]) -> None:
    for opportunity_type, phrases in TYPE_PHRASES.items():
        for phrase in phrases:
            if phrase in text:
                facts["opportunity_type"] = Fact(opportunity_type, phrase)
                return


def extract_delivery(text: str, facts: dict[str, Fact]) -> None:
    """delivery_mode, plus the two separate attendance facts the text states."""
    quote = find_sentence(text, ONLINE_PHRASE)
    if quote:
        facts["delivery_mode"] = Fact("online", quote)
        facts["remote_participation_allowed"] = Fact(True, quote)

    quote = find_sentence(text, HYBRID_PHRASE)
    if quote:
        facts["delivery_mode"] = Fact("hybrid", quote)

    for phrase in IN_PERSON_PHRASES:
        quote = find_sentence(text, phrase)
        if quote:
            facts["delivery_mode"] = Fact("in_person", quote)
            facts["physical_attendance_required"] = Fact(True, quote)
            break

    # Separate from delivery_mode: this sentence can appear in a hybrid announcement.
    quote = find_sentence(text, ON_SITE_REQUIRED_PHRASE)
    if quote:
        facts["physical_attendance_required"] = Fact(True, quote)


def extract_title(row: RawAnnouncement, facts: dict[str, Fact]) -> None:
    """The title is the first «...» that is not the organizer's name."""
    for name in re.findall(r"«([^»]+)»", row.content):
        if name.strip() != row.source_name:
            facts["title"] = Fact(name.strip(), name.strip())
            return


def extract_organizer(row: RawAnnouncement, facts: dict[str, Fact]) -> None:
    """The organizer is the source that published the announcement, when the text names it."""
    if row.source_name and row.source_name in row.content:
        facts["organizer"] = Fact(row.source_name, row.source_name)


def extract_city(facts: dict[str, Fact]) -> None:
    """The city is read only from the on-site sentence («الحضور في الرياض» ...).

    An online announcement has no on-site sentence, so it has no city: we never
    guess one, and a city mentioned elsewhere (e.g. «من جدة، نشارككم خبر») is not
    where the activity happens.
    """
    mode = facts.get("delivery_mode")
    if mode is None or mode.value == "online":
        return
    sentence = mode.quote
    for city in CITIES:
        if city in sentence:
            facts["city"] = Fact(city, sentence)
            return
    for short, city in CITY_ALIASES.items():
        if short in sentence:
            facts["city"] = Fact(city, sentence)
            return


def extract_dates(text: str, facts: dict[str, Fact], warnings: list[str]) -> None:
    """start/end/deadline/registration-opens dates, and deadline_instant when a time is given.

    A date that matches the pattern but does not exist (e.g. «31 فبراير») is not
    guessed: the fact stays out and UNPARSED_DATE is added to `warnings`.
    """
    for key, patterns in DATE_PATTERNS.items():
        for pattern in patterns:
            for match in re.finditer(pattern, text):
                day, month_name, year = match.group(1), match.group(2), match.group(3)
                try:
                    value = date(int(year), ARABIC_MONTHS[month_name], int(day))
                except ValueError:
                    if UNPARSED_DATE not in warnings:
                        warnings.append(UNPARSED_DATE)
                    continue
                facts[key] = Fact(value, match.group(0))

                # A deadline with a time passes at that instant (Riyadh time).
                if key == "deadline_date" and match.group(4):
                    instant = datetime(value.year, value.month, value.day,
                                       int(match.group(4)), int(match.group(5)), tzinfo=RIYADH)
                    facts["deadline_instant"] = Fact(instant, match.group(0))


def extract_registration_status(text: str, facts: dict[str, Fact]) -> None:
    for status, phrases in STATUS_PHRASES.items():
        for phrase in phrases:
            if phrase in text:
                facts["registration_status"] = Fact(status, phrase)
                return


def sentences_with(text: str, word: str) -> list[str]:
    """Every sentence or clause of `text` that contains `word`, copied exactly."""
    return [s.strip() for s in re.split(r"[.\n؛]", text) if word in s]


def extract_requirements(text: str, facts: dict[str, Fact]) -> None:
    """Skills and eligibility requirements, kept apart from each other.

    - «معرفة Excel مطلوبة» -> required_skills = ["Excel"].
    - «تُعد معرفة Python ميزة إضافية وليست شرطاً» is nice to have: it goes to
      preferred_requirements and is NOT a required skill.
    - «الخبرة السابقة ليست شرطاً» does not say "no skills needed", so it does not
      set required_skills = [] (the labelled sample leaves the key out).
    - «يشترط ...» sentences (age, final-year student...) are mandatory_requirements.
    The value of a requirement fact is a list of statements; its quote is the first one.
    """
    skills, skill_quotes = [], []
    for match in re.finditer(r"معرفة ([^.،؛\n]+?) مطلوبة", text):
        skill = match.group(1).strip()
        if "غير" in skill:  # «معرفة X غير مطلوبة» means not required
            continue
        skills.append(skill)
        skill_quotes.append(match.group(0))
    if skills:
        facts["required_skills"] = Fact(skills, skill_quotes[0])

    mandatory = sentences_with(text, "يشترط")
    if mandatory:
        facts["mandatory_requirements"] = Fact(mandatory, mandatory[0])

    preferred = sentences_with(text, "ميزة إضافية وليست شرطاً")
    if preferred:
        facts["preferred_requirements"] = Fact(preferred, preferred[0])


def extract_announcement(row: RawAnnouncement, llm=None) -> Announcement:
    facts: dict[str, Fact] = {}
    warnings: list[str] = []

    extract_title(row, facts)
    extract_organizer(row, facts)
    extract_opportunity_type(row.content, facts)
    extract_delivery(row.content, facts)
    extract_city(facts)
    extract_dates(row.content, facts, warnings)
    extract_registration_status(row.content, facts)
    extract_requirements(row.content, facts)

    # fee_sar: only an explicit "free" (مجاني / مجانية) means 0. Silence stays unknown.
    quote = find_sentence(row.content, "مجاني")
    if quote:
        facts["fee_sar"] = Fact(0, quote)

    # fee_sar: a stated amount, e.g. «رسوم المشاركة 240 ريالاً».
    # «لم تُحدد رسوم المشاركة» has no number, so it does not match and stays unknown.
    match = re.search(r"رسوم المشاركة (\d+) ريال", row.content)
    if match:
        facts["fee_sar"] = Fact(int(match.group(1)), match.group(0))

    return Announcement(
        source_id=row.source_id,
        published_at=datetime.fromisoformat(row.published_at),
        content=row.content,
        facts=facts,
        warnings=warnings,
    )
