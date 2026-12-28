"""Reply-language detection without extra dependencies (D-10 (8), changed by D-76): ru, uz or en,
and for Uzbek the script the client wrote in (UZ-1).

Cyrillic → uz when it has Uzbek-only letters (ў қ ғ ҳ) or enough frequent Uzbek words
(«Салом, виза керак» has none of those letters), otherwise ru. Latin text with Uzbek markers
(oʻ/gʻ apostrophes, frequent Uzbek words) → uz, other Latin → en. Too little text keeps the
previous language. Uzbek is answered in the script of the message: Latin or Cyrillic (D-76 (2)).
"""

from __future__ import annotations

import re

Language = str  # "ru" | "uz" | "en"
Script = str  # "latn" | "cyrl"

_UZ_CYRILLIC = set("ўқғҳЎҚҒҲ")
_CYRILLIC = re.compile(r"[Ѐ-ӿ]")
_LATIN = re.compile(r"[A-Za-z]")
_UZ_APOSTROPHE = re.compile(r"\b[og]['ʻʼ‘’`]", re.IGNORECASE)
_WORD = re.compile(r"[a-zʻʼ'’]+", re.IGNORECASE)
_CYRILLIC_WORD = re.compile(r"[Ѐ-ӿ]+")
_UZ_WORDS = frozenset(
    """
    men sen siz biz ular bu shu va yoki uchun bilan qanday nima kerak yoq yo'q ha
    rahmat salom assalomu alaykum iltimos qachon qayerda qayer edi emas bormi mumkin kun
    bugun ertaga kecha hozir yaxshi katta kichik juda ham lekin chunki agar menga sizga
    qiling qilish qil ber bering ayting aytib yozing yozib qila oladi kerakmi necha qancha
    vazifa vaqt soat haqida hisobot ishlar ish uchrashuv pul puli narx narxi turadi
    """.split()
)
# Frequent Uzbek words as people type them in Cyrillic, often without ў қ ғ ҳ («канча», «хужжат»).
# None of them is a common Russian word.
_UZ_CYRILLIC_WORDS = frozenset(
    """
    салом ассалому ассалом алайкум валайкум керак керакми канча қанча неча учун билан ҳужжат
    хужжат хужжатлар ҳужжатлар нима нимага қандай кандай қачон качон қаерда каерда қаерга
    мен сиз биз улар менга сизга сизлар борми йўқ йук рахмат раҳмат илтимос яхши жуда лекин
    чунки агар мумкин мумкинми бугун эртага кеча ҳозир хозир ва ёки ҳам хам шу бу бўлади
    булади бўладими буладими оламан бераман беринг айтинг ёзинг хоҳлайман хохлайман истайман
    кетмоқчиман кетмокчиман бормоқчиман бормокчиман ўқиш укиш ўқишга укишга ишлаш ишлашга
    иш ишлайман пул пули нархи нарх тўлов тулов ойлик ака опа ука бола болам фарзанд туради
    турадими қилиш қилинг килинг бериш олиш боради борадими
    """.split()
)


def _uzbek_share(hits: int, words: int) -> bool:
    return hits >= 2 or (words > 0 and hits / words >= 0.34)


def detect(text: str, previous: Language | None = None, default: Language = "ru") -> Language:
    letters = _CYRILLIC.findall(text) + _LATIN.findall(text)
    if len(letters) < 3:
        return previous or default
    cyrillic = _CYRILLIC.findall(text)
    if len(cyrillic) >= len(letters) / 2:
        if any(ch in _UZ_CYRILLIC for ch in text):
            return "uz"
        words = [w.lower() for w in _CYRILLIC_WORD.findall(text)]
        return "uz" if _uzbek_share(sum(1 for w in words if w in _UZ_CYRILLIC_WORDS), len(words)) else "ru"
    words = [w.lower().strip("'ʻʼ’") for w in _WORD.findall(text)]
    uz_hits = sum(1 for w in words if w in _UZ_WORDS)
    if _UZ_APOSTROPHE.search(text) or _uzbek_share(uz_hits, len(words)):
        return "uz"
    return "en"


def script(text: str, previous: Script | None = None) -> Script:
    """The script of a message: more Cyrillic letters than Latin → cyrl. Too few letters keep the previous."""
    cyrillic, latin = len(_CYRILLIC.findall(text)), len(_LATIN.findall(text))
    if cyrillic + latin < 3:
        return previous or "latn"
    return "cyrl" if cyrillic > latin else "latn"


def reply_key(lang: Language, script_: Script | None) -> str:
    """The key of LANGUAGE_NAMES for a reply: Uzbek has one per script."""
    return "uz-cyrl" if lang == "uz" and script_ == "cyrl" else lang


LANGUAGE_NAMES = {
    "ru": "Russian",
    "uz": "Uzbek (Latin script)",
    "uz-cyrl": "Uzbek (Cyrillic script)",
    "en": "English",
}

# The script rule under the reply language (D-76 (2), (3)).
SCRIPT_RULES = {
    "uz": "Write every word in the Uzbek Latin alphabet: oʻ and gʻ with the letter ʻ (U+02BB); "
    "no Cyrillic letters anywhere in the reply.",
    "uz-cyrl": "Write every word in the Uzbek Cyrillic alphabet (ў, қ, ғ, ҳ); no Latin letters "
    "anywhere in the reply, except names that exist only in Latin.",
}


def other_script_share(text: str, expected: Script) -> float:
    """The share of words written in the other script (0..1): checks that a reply keeps the script."""
    cyr = len(_CYRILLIC_WORD.findall(text))
    lat = len(re.findall(r"[A-Za-z]{2,}", text))
    if not cyr + lat:
        return 0.0
    return (lat if expected == "cyrl" else cyr) / (cyr + lat)
