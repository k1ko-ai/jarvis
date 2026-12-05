"""Reply-language detection without extra dependencies (D-10 (8)): ru, uz (Latin) or en.

Cyrillic → ru, unless it has Uzbek-only Cyrillic letters (ў қ ғ ҳ) → uz (the reply is in
Uzbek Latin). Latin text with Uzbek markers (oʻ/gʻ apostrophes, frequent Uzbek words) → uz,
other Latin → en. Too little text keeps the previous language.
"""

from __future__ import annotations

import re

Language = str  # "ru" | "uz" | "en"

_UZ_CYRILLIC = set("ўқғҳЎҚҒҲ")
_CYRILLIC = re.compile(r"[Ѐ-ӿ]")
_LATIN = re.compile(r"[A-Za-z]")
_UZ_APOSTROPHE = re.compile(r"\b[og]['ʻʼ‘’`]", re.IGNORECASE)
_WORD = re.compile(r"[a-zʻʼ'’]+", re.IGNORECASE)
_UZ_WORDS = frozenset(
    """
    men sen siz biz ular bu shu va yoki uchun bilan qanday nima kerak yoq yo'q ha
    rahmat salom assalomu alaykum iltimos qachon qayerda qayer edi emas bormi mumkin kun
    bugun ertaga kecha hozir yaxshi katta kichik juda ham lekin chunki agar menga sizga
    qiling qilish qil ber bering ayting aytib yozing yozib qila oladi kerakmi necha qancha
    vazifa vaqt soat haqida hisobot ishlar ish uchrashuv
    """.split()
)


def detect(text: str, previous: Language | None = None, default: Language = "ru") -> Language:
    letters = _CYRILLIC.findall(text) + _LATIN.findall(text)
    if len(letters) < 3:
        return previous or default
    cyrillic = _CYRILLIC.findall(text)
    if len(cyrillic) >= len(letters) / 2:
        return "uz" if any(ch in _UZ_CYRILLIC for ch in text) else "ru"
    words = [w.lower().strip("'ʻʼ’") for w in _WORD.findall(text)]
    uz_hits = sum(1 for w in words if w in _UZ_WORDS)
    if _UZ_APOSTROPHE.search(text) or uz_hits >= 2 or (words and uz_hits / len(words) >= 0.34):
        return "uz"
    return "en"


LANGUAGE_NAMES = {"ru": "Russian", "uz": "Uzbek (Latin script)", "en": "English"}
