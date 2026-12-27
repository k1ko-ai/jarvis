"""Uzbek Cyrillic → Uzbek Latin by the official letter table, without a model (UZ-1, D-76).

The voices found for Uzbek read Latin only, so a reply the client sees in Cyrillic is read aloud
from its Latin form. Rules: е → ye at the start of a word and after a vowel, ъ or ь, otherwise e;
ц → s at the start of a word and after a consonant, ts after a vowel; ъ → ʼ (U+02BC); ь is dropped;
ў → oʻ, ғ → gʻ (U+02BB). A capital digraph is «Sh» before a small letter and «SH» in a capital word.
"""

from __future__ import annotations

import re

_TABLE = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "ё": "yo", "ж": "j", "з": "z", "и": "i",
    "й": "y", "к": "k", "л": "l", "м": "m", "н": "n", "о": "o", "п": "p", "р": "r", "с": "s",
    "т": "t", "у": "u", "ф": "f", "х": "x", "ч": "ch", "ш": "sh", "щ": "sh", "ъ": "ʼ", "ь": "",
    "ы": "i", "э": "e", "ю": "yu", "я": "ya", "ў": "oʻ", "қ": "q", "ғ": "gʻ", "ҳ": "h",
}  # fmt: skip
_VOWELS = set("аеёиоуэюяў")
_CYRILLIC = re.compile(r"[Ѐ-ӿ]")


def _latin(prev: str, ch: str) -> str:
    low = ch.lower()
    if low == "е":
        return "ye" if not prev or prev in _VOWELS or prev in "ъь" else "e"
    if low == "ц":
        return "ts" if prev and prev in _VOWELS else "s"
    return _TABLE.get(low, ch)


def to_latin(text: str) -> str:
    out: list[str] = []
    for i, ch in enumerate(text):
        low = ch.lower()
        if low not in _TABLE and low not in "ец":
            out.append(ch)
            continue
        prev = text[i - 1].lower() if i and text[i - 1].isalpha() else ""
        latin = _latin(prev, ch)
        if ch.isupper() and latin:
            nxt = text[i + 1] if i + 1 < len(text) else ""
            prev_upper = bool(i) and text[i - 1].isalpha() and text[i - 1].isupper()
            whole_word_upper = (nxt.isalpha() and nxt.isupper()) or (prev_upper and not nxt.isalpha())
            latin = latin.upper() if whole_word_upper else latin[0].upper() + latin[1:]
        out.append(latin)
    return "".join(out)


def has_cyrillic(text: str) -> bool:
    return bool(_CYRILLIC.search(text))
