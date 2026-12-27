"""Voice formatter (VOICE_SYSTEM §5): a reply as plain speech — no markdown, tables, code,
links or emoji; a long reply is cut at a sentence and ends with «details on screen»."""

from __future__ import annotations

import re

from app.voice.translit import has_cyrillic, to_latin

MAX_CHARS = 1500
MORE = {
    "ru": "Подробности на экране.",
    "uz": "Batafsil ekranda.",
    "en": "More details on screen.",
}

_CODE_BLOCK = re.compile(r"```.*?(```|$)", re.S)
_IMAGE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
_LINK = re.compile(r"\[([^\]]+)\]\([^)]*\)")
_AUTOLINK = re.compile(r"<(https?://|mailto:)[^>]+>")
_URL = re.compile(r"https?://\S+")
_HTML = re.compile(r"</?[a-zA-Z][^>]*>")
_HEADING = re.compile(r"^\s{0,3}#{1,6}\s*", re.M)
_QUOTE = re.compile(r"^\s{0,3}>\s?", re.M)
_BULLET = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+", re.M)
_RULE = re.compile(r"^\s*(?:[-*_]\s*){3,}$", re.M)
_EMPHASIS = re.compile(r"(\*\*|__|\*|_|~~|`)")
_EMOJI = re.compile("[\U0001f000-\U0001faff\U00002600-\U000027bf\U0001f1e6-\U0001f1ff\U0000fe0f\U0000200d]+")
_SENTENCE_END = re.compile(r"[.!?…](?=\s|$)")


def _is_table_line(line: str) -> bool:
    stripped = line.strip()
    return stripped.startswith("|") or bool(
        re.fullmatch(r"\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?", stripped)
    )


def for_speech(markdown: str, language: str = "ru", limit: int = MAX_CHARS) -> str:
    # UZ-1: Uzbek voices read Latin only; a reply in Uzbek Cyrillic is read from its Latin form.
    if language == "uz" and has_cyrillic(markdown):
        markdown = to_latin(markdown)
    text = _CODE_BLOCK.sub(" ", markdown)
    text = "\n".join(line for line in text.splitlines() if not _is_table_line(line))
    text = _IMAGE.sub(" ", text)
    text = _LINK.sub(r"\1", text)
    text = _AUTOLINK.sub(" ", text)
    text = _URL.sub(" ", text)
    text = _HTML.sub(" ", text)
    text = _RULE.sub(" ", text)
    text = _HEADING.sub("", text)
    text = _QUOTE.sub("", text)
    text = _BULLET.sub("", text)
    text = _EMPHASIS.sub("", text)
    text = _EMOJI.sub("", text)
    # each line is its own sentence when spoken
    lines = [re.sub(r"\s+", " ", line).strip() for line in text.splitlines()]
    parts = [line if line[-1] in ".!?…:;," else line + "." for line in lines if line]
    text = " ".join(parts)
    if len(text) <= limit:
        return text
    more = MORE.get(language, MORE["en"])
    cut = text[: limit - len(more) - 1]
    ends = [m.end() for m in _SENTENCE_END.finditer(cut)]
    cut = cut[: ends[-1]] if ends else cut.rsplit(" ", 1)[0]
    return f"{cut.strip()} {more}"
