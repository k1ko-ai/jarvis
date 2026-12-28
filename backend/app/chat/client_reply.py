"""UZ-1 part 2 (D-82): code checks a reply to a client before the client sees it.

* The embassy, a visa promise or a guarantee only when the client asked about them (the owner:
  a reply that starts with «Визани ваъда қила олмаймиз, қарорни элчихона чиқаради» puts clients off).
* The client's script: an Uzbek reply in the other script is rejected (more than 20 % of words).
* A later reply in the conversation (the owner: «звучит как робот»): no greeting again, no sentence of
  the previous reply word for word, not the same consultation times again.
* D-84: no price at all, whatever the client asks: no sum, currency or discount. The cost of the services
  is named by the specialist managers at the consultation in the office.

A rejected reply is written once more with a note; if the second one still brings up the embassy
unasked, greets again, repeats or names a price, those parts are taken out (the rest of the reply stays);
instead of a price the reply then says that the managers name the cost at the consultation.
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
_GREETING = re.compile(
    rf"^\W*(?:assalomu?\s+alaykum|ассалому\s+алайкум|as{_APOSTROPHE}?salomu\s+alaykum|salom|салом|"
    r"здравствуйте|добрый\s+(?:день|вечер)|hello|hi)\b[^.!?,]*[.!?,]?\s*",
    re.IGNORECASE,
)
# D-84: a currency, a sum in thousands or millions, or a discount with a number.
_PRICE = re.compile(
    rf"[$€₽]|\b(?:usd|eur|uzs|rub)\b|доллар|dollar|dollor|\bсум\b|\bсўм\b|so{_APOSTROPHE}m\b|\d\s*som\b|"
    r"рубл|rubl|ruble|евро|\beuro\b|yevro|"
    r"\d\s*(?:минг|ming|тыс|млн|mln|миллион|million|thousand)|"
    r"(?:скидк|chegirma|чегирма|discount)[^.!?]*\d|\d[^.!?]*(?:скидк|chegirma|чегирма|discount)",
    re.IGNORECASE,
)
_MANAGER = re.compile(r"менеджер|менежер|menejer|manager", re.IGNORECASE)
# Said instead of a price (D-84), in the client's language and script.
NO_PRICE = {
    "uz-cyrl": "Хизматларимиз нархини офисдаги маслаҳатда мутахассис менежерларимиз айтиб беришади, "
    "маслаҳатга келишингизни кутамиз.",
    "uz": "Xizmatlarimiz narxini ofisdagi maslahatda mutaxassis menejerlarimiz aytib berishadi, "
    "maslahatga kelishingizni kutamiz.",
    "ru": "Стоимость наших услуг назовут менеджеры-специалисты на консультации в офисе, приглашаем вас.",
    "en": "Our specialist managers will tell you the cost of our services at a consultation in the office; "
    "you are welcome to come.",
}
_TIME = re.compile(r"\b\d{1,2}[:.]\d{2}\b")
_NOT_WORD = re.compile(r"[^\w:]+")

NOTES = {
    "embassy": "Do not mention the embassy, a refusal, a promise or a guarantee: the client did not "
    "ask about them. Say what DREAMS does, ask about the purpose of the trip and offer two times.",
    "script": "Write the whole reply in the client's script, as the reply-language rule says.",
    "greeting": "Do not greet: this is not the first reply. Answer the client's last message straight away.",
    "price": "Do not name any price, sum, currency, discount or payment terms. Say that our specialist "
    "managers will name the cost of our services at a consultation in the office, and invite the client.",
    "repeat": "Do not repeat sentences or the same consultation times from your previous reply. At most one "
    "gentle question, in other words; an invitation in one short phrase.",
}


def _sentences(text: str) -> list[str]:
    return [s for s in _SENTENCE.split(text.strip()) if s]


def _plain(sentence: str) -> str:
    return _NOT_WORD.sub(" ", sentence.lower()).strip()


def _times(sentence: str) -> frozenset[str]:
    return frozenset(t.replace(".", ":").zfill(5) for t in _TIME.findall(sentence))


def _repeated(sentence: str, previous: str) -> bool:
    """A sentence of the previous reply word for word, or the same consultation times again."""
    plain, times = _plain(sentence), _times(sentence)
    for earlier in _sentences(previous):
        if len(plain) >= 12 and plain == _plain(earlier):
            return True
        if times and times == _times(earlier):
            return True
    return False


def problems(
    reply: str, client_text: str, lang: str, script: str | None, previous: str | None = None
) -> list[str]:
    """What is wrong with a reply to a client: ``embassy``, ``price``, ``script``, ``greeting``,
    ``repeat``; empty when it is fine. ``previous`` is the last reply in this conversation
    (None for the first reply)."""
    found = []
    if _UNASKED.search(reply) and not _ASKED.search(client_text):
        found.append("embassy")
    if _PRICE.search(reply):
        found.append("price")
    if lang == "uz" and script in ("latn", "cyrl"):
        if language.other_script_share(reply, script) > SCRIPT_LIMIT:
            found.append("script")
    if previous is not None:
        if _GREETING.match(reply):
            found.append("greeting")
        if any(_repeated(s, previous) for s in _sentences(reply)):
            found.append("repeat")
    return found


def retry_note(found: list[str]) -> str:
    return "## Your previous draft was rejected\n" + "\n".join(f"- {NOTES[p]}" for p in found)


def without_unasked(reply: str) -> str:
    """The reply without its sentences about the embassy or a guarantee; unchanged if none would stay."""
    kept = [s for s in _SENTENCE.split(reply.strip()) if not _UNASKED.search(s)]
    return " ".join(kept) if kept else reply


def without_repeats(reply: str, previous: str) -> str:
    """A later reply without the greeting and the sentences repeated from the previous reply;
    unchanged if nothing would stay."""
    rest = _GREETING.sub("", reply.strip(), count=1)
    kept = [s for s in _sentences(rest) if not _repeated(s, previous)]
    if not kept:
        return reply
    text = " ".join(kept)
    return text[:1].upper() + text[1:]


def without_prices(reply: str, lang: str, script: str | None) -> str:
    """D-84: the reply without its sentences with a price; if none of the rest sends the client to the
    managers, the fixed phrase about the cost at the consultation is added."""
    kept = [s for s in _sentences(reply) if not _PRICE.search(s)]
    if not any(_MANAGER.search(s) for s in kept):
        kept.append(NO_PRICE.get(language.reply_key(lang, script), NO_PRICE["ru"]))
    return " ".join(kept)
