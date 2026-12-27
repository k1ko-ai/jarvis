"""UZ-1 part 2 (D-82): code checks a reply to a client before the client sees it.

* The embassy, a visa promise or a guarantee only when the client asked about them (the owner:
  a reply that starts with «Визани ваъда қила олмаймиз, қарорни элчихона чиқаради» puts clients off).
* The client's script: an Uzbek reply in the other script is rejected (more than 20 % of words).

A rejected reply is written once more with a note; if the second one still brings up the embassy
unasked, those sentences are taken out (the rest of the reply stays).
"""

from __future__ import annotations

import re

from app.chat import language

_APOSTROPHE = "['ʻʼ‘’`]"
# Words a reply may use only when the client brought the subject up.
_UNASKED = re.compile(
    rf"elchixona|элчихона|посольств|консульств|embassy|va{_APOSTROPHE}?da|ваъда|обеща|"
    r"kafolat|кафолат|гарант|guarant",
    re.IGNORECASE,
)
# The client asked about a guarantee, the embassy or a refusal: then a short honest answer is right.
_ASKED = re.compile(
    rf"{_UNASKED.pattern}|100\s*%|aniq\s+(?:beriladi|chiqadi|olaman)|rad\s+(?:et|qil|javob)|"
    r"рад\s+(?:эт|қил|жавоб)|отказ|otkaz",
    re.IGNORECASE,
)
SCRIPT_LIMIT = 0.2
_SENTENCE = re.compile(r"(?<=[.!?…])\s+")

NOTES = {
    "embassy": "Do not mention the embassy, a refusal, a promise or a guarantee: the client did not "
    "ask about them. Say what DREAMS does, ask about the purpose of the trip and offer two times.",
    "script": "Write the whole reply in the client's script, as the reply-language rule says.",
}


def problems(reply: str, client_text: str, lang: str, script: str | None) -> list[str]:
    """What is wrong with a reply to a client: ``embassy`` and/or ``script``; empty when it is fine."""
    found = []
    if _UNASKED.search(reply) and not _ASKED.search(client_text):
        found.append("embassy")
    if lang == "uz" and script in ("latn", "cyrl"):
        if language.other_script_share(reply, script) > SCRIPT_LIMIT:
            found.append("script")
    return found


def retry_note(found: list[str]) -> str:
    return "## Your previous draft was rejected\n" + "\n".join(f"- {NOTES[p]}" for p in found)


def without_unasked(reply: str) -> str:
    """The reply without its sentences about the embassy or a guarantee; unchanged if none would stay."""
    kept = [s for s in _SENTENCE.split(reply.strip()) if not _UNASKED.search(s)]
    return " ".join(kept) if kept else reply
