"""Memory commands in the chat, ru / uz / en (MEMORY_ARCHITECTURE §9).

* "remember …"        → ``extract.explicit_request`` (written before the reply).
* "forget …"          → candidates shown to the owner with Delete buttons; nothing is deleted
                        until the owner confirms each one.
* "what do you remember (about …)?" → the matching entries (or the latest ones) are given to
                        the reply, which answers with their sources.
* "that's outdated / not true" → candidates (the entries named, or the ones used in the
                        previous reply) shown with "Mark outdated" buttons.

Plain patterns, not a model: a command must be recognised the same way every time.
"""

from __future__ import annotations

import re

_PREFIX = r"^\s*(?:(?:джарвис|jarvis|жарвис)[\s,!:]+)?(?:пожалуйста[\s,]+|please[\s,]+|iltimos[\s,]+)?"
_FLAGS = re.IGNORECASE | re.DOTALL


def _clean(topic: str | None) -> str:
    return (topic or "").strip().strip("\"'«»“”").rstrip(" ?.!").strip()


# ---------------------------------------------------------------- forget

_FORGET_LEAD = re.compile(
    _PREFIX + r"(?:забудь(?:те)?|удали(?:те)?\s+из\s+памяти|сотри\s+из\s+памяти|forget"
    r"|unut(?:ib\s+yubor)?|esdan\s+chiqar)"
    r"(?:\s+(?:вс[её]|everything|all|hammasini))?"
    r"(?:\s+(?:о|об|обо|про|что|about|that|haqida))?"
    r"(?:\s*[,:—–-]\s*|\s+)(?P<t>.+)$",
    _FLAGS,
)
_FORGET_TRAIL = re.compile(
    r"^(?P<t>.+?)(?:\s+haqida)?(?:ni)?[\s,]+(?:unut(?:ib\s+yubor)?|esdan\s+chiqar)(?:ing)?[\s.!]*$", _FLAGS
)


_PRONOUNS = {"it", "this", "that", "это", "этого", "то", "bu", "buni", "shu", "shuni"}


def forget_request(text: str) -> str | None:
    """The topic of a "forget …" command; "" for "forget it" (the entries used in the last reply)."""
    for pattern in (_FORGET_LEAD, _FORGET_TRAIL):
        match = pattern.match(text.strip())
        if match:
            topic = _clean(match.group("t"))
            if topic.lower() in _PRONOUNS:
                return ""
            if len(topic) >= 2:
                return topic
    return None


# ---------------------------------------------------------------- what do you remember

_RECALL = re.compile(
    _PREFIX + r"(?:"
    r"что\s+ты\s+(?:обо\s+мне\s+|про\s+меня\s+)?(?:помнишь|знаешь|запомнил)(?:\s+обо\s+мне|\s+про\s+меня)?"
    r"(?:\s+(?:о|об|обо|про)\s+(?P<ru>.+))?"
    r"|what\s+do\s+you\s+(?:remember|know)(?:\s+about\s+me)?(?:\s+about\s+(?P<en>.+))?"
    r"|(?:men\s+haqimda\s+)?nima(?:ni)?\s+(?:eslaysan|bilasan|eslab\s+qolding)(?:iz)?"
    r"|(?P<uz>.+?)\s+haqida\s+nima(?:ni)?\s+(?:eslaysan|bilasan)(?:iz)?"
    r")\s*[?.!]*\s*$",
    _FLAGS,
)


def recall_request(text: str) -> str | None:
    """ "" for "what do you remember" in general, the topic when one is named, None otherwise."""
    match = _RECALL.match(text.strip())
    if not match:
        return None
    topic = match.group("ru") or match.group("en") or match.group("uz")
    topic = _clean(topic)
    return "" if topic.lower() in ("меня", "me", "men") else topic


# ---------------------------------------------------------------- outdated / not true

_OUTDATED_WORDS = (
    r"(?:устарел[оа]?|неактуальн[оа]|уже\s+не\s+так|неправда|не\s+правда|больше\s+не\s+(?:так|верно)"
    r"|outdated|out\s+of\s+date|not\s+true|no\s+longer\s+true|wrong"
    r"|eskirdi|eskirgan|noto['ʻʼ’]?g['ʻʼ’]?ri|endi\s+to['ʻʼ’]?g['ʻʼ’]?ri\s+emas)"
)
_OUTDATED_BARE = re.compile(
    _PREFIX + r"(?:это|то,?\s+что\s+ты\s+сказал|that(?:['’]s|\s+is)?|it(?:['’]s|\s+is)|bu)?"
    r"\s*(?:уже\s+|already\s+|endi\s+)?" + _OUTDATED_WORDS + r"[\s.!]*$",
    _FLAGS,
)
_OUTDATED_TOPIC = re.compile(
    r"^(?P<t>.{3,}?)\s*(?:[—–:-]|\s—)\s*(?:это\s+|уже\s+)?" + _OUTDATED_WORDS + r"[\s.!]*$", _FLAGS
)


def outdated_request(text: str) -> str | None:
    """ "" when the owner says the previous answer's memory is outdated; the topic when named."""
    stripped = text.strip()
    if _OUTDATED_BARE.match(stripped):
        return ""
    match = _OUTDATED_TOPIC.match(stripped)
    return _clean(match.group("t")) if match else None


def is_command(text: str) -> bool:
    """True for "forget", "what do you remember" and "outdated". Such a message is handled by the
    chat runner and is never mined for new memory: that would store the command itself."""
    return any(f(text) is not None for f in (forget_request, recall_request, outdated_request))
