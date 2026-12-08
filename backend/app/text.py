"""Arabic text helpers shared by the blocks (grouping, search)."""
from __future__ import annotations

import re
import unicodedata

# Tashkeel (harakat, shadda, sukun, dagger alef) and tatweel.
_DIACRITICS = re.compile(r"[ً-ْٰـ]")
_LETTERS = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ة": "ه", "ى": "ي"})


def normalize_arabic(text: str | None) -> str:
    """One spelling for comparing Arabic text.

    أ/إ/آ -> ا, ة -> ه, ى -> ي, no tashkeel or tatweel, lower-case Latin,
    single spaces. Use it only to compare or search: quotes keep the original text.
    """
    text = unicodedata.normalize("NFKC", text or "")
    text = _DIACRITICS.sub("", text).translate(_LETTERS).casefold()
    return " ".join(text.split())
