"""UZ-1 voice test (phase-plans/phase-uz1.md, section 4): Settings → Голос → «Сравнить голоса».

8 made-up phrases in Uzbek Latin and Cyrillic, read by each Uzbek voice the owner has a key for,
without saying which voice is which: «Голос 1», «Голос 2» … The owner gives each a mark 1–5
(«звучит как живой узбек») and notes where it went wrong; then the voices are revealed. Cyrillic is
read twice by every voice: as written, and turned into Latin by code (translit.py). The audio is
never saved: it is played in the browser only.

Only Azure for now (its key is already in JARVIS); other services join after the owner's «да».
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Any

from app.voice.translit import to_latin

SETTING = "voice.tts_compare"

# Made-up texts only: names, prices and the office phone are not real (CG-1).
PHRASES: dict[int, tuple[str, str]] = {
    1: ("Assalomu alaykum, Aziz aka! DREAMS yordamchisi sizni tinglaydi.",
        "Ассалому алайкум, Азиз ака! DREAMS ёрдамчиси сизни тинглайди."),
    2: ("Konsultatsiya narxi 200 000 soʻm, AQSh vizasi xizmati esa 1 500 dollar.",
        "Консультация нархи 200 000 сўм, АҚШ визаси хизмати эса 1 500 доллар."),
    3: ("Hujjatlarni 23-dekabrgacha topshirish kerak.",
        "Ҳужжатларни 23-декабргача топшириш керак."),
    4: ("Biz AQSh, Kanada va Germaniya vizalari bilan ishlaymiz.",
        "Биз АҚШ, Канада ва Германия визалари билан ишлаймиз."),
    5: ("Avval rad javobi olganmisiz?",
        "Аввал рад жавоби олганмисиз?"),
    6: ("Afsuski, viza kafolatini bera olmaymiz: qarorni elchixona qabul qiladi.",
        "Афсуски, виза кафолатини бера олмаймиз: қарорни элчихона қабул қилади."),
    7: ("Payshanba kuni soat 15:00 da ofisimizga keling, Yunusobod tumanida.",
        "Пайшанба куни соат 15:00 да офисимизга келинг, Юнусобод туманида."),
    8: ("Ofis telefoni: +998 00 000 00 10.",
        "Офис телефони: +998 00 000 00 10."),
}  # fmt: skip

AZURE_VOICES = {"madina": "uz-UZ-MadinaNeural", "sardor": "uz-UZ-SardorNeural"}


@dataclass(frozen=True)
class Option:
    id: str  # «madina-latn», «sardor-cyrl», «sardor-translit»
    voice: str  # service voice name
    script: str  # which phrase text it reads: latn | cyrl
    mode: str  # latn | cyrl (as written) | translit (Cyrillic turned into Latin by code)
    label: str  # shown only after the reveal


def options() -> list[Option]:
    out = []
    for name, voice in AZURE_VOICES.items():
        title = f"Azure {name.title()}"
        out.append(Option(f"{name}-latn", voice, "latn", "latn", f"{title} · латиница"))
        out.append(Option(f"{name}-cyrl", voice, "cyrl", "cyrl", f"{title} · кириллица как есть"))
        out.append(Option(f"{name}-translit", voice, "cyrl", "translit", f"{title} · кириллица → латиница"))
    return out


def new_state(seed: int | None = None) -> dict[str, Any]:
    ids = [o.id for o in options()]
    random.Random(seed).shuffle(ids)  # noqa: S311 — only hides which voice is which
    return {"numbers": {oid: n for n, oid in enumerate(ids, start=1)}, "marks": {}, "revealed": False}


def text_for(option: Option, phrase: int) -> str:
    latn, cyrl = PHRASES[phrase]
    if option.mode == "latn":
        return latn
    return cyrl if option.mode == "cyrl" else to_latin(cyrl)


def view(state: dict[str, Any]) -> dict[str, Any]:
    """What the page shows: phrases with numbered voices, the marks; labels only after the reveal."""
    numbers: dict[str, int] = state["numbers"]
    by_id = {o.id: o for o in options() if o.id in numbers}
    phrases = []
    for pid, (latn, cyrl) in PHRASES.items():
        for script, text in (("latn", latn), ("cyrl", cyrl)):
            voices = sorted(numbers[o.id] for o in by_id.values() if o.script == script)
            phrases.append({"phrase": pid, "script": script, "text": text, "voices": voices})
    out: dict[str, Any] = {"phrases": phrases, "marks": state["marks"], "revealed": state["revealed"]}
    if state["revealed"]:
        out["voices"] = [
            {"n": numbers[o.id], "label": o.label, "average": average(state, numbers[o.id])}
            for o in sorted(by_id.values(), key=lambda o: numbers[o.id])
        ]
    return out


def average(state: dict[str, Any], n: int) -> float | None:
    scores = [m["score"] for key, m in state["marks"].items() if key.endswith(f":{n}") and m.get("score")]
    return round(sum(scores) / len(scores), 2) if scores else None


def option_of(state: dict[str, Any], n: int) -> Option | None:
    ids = [oid for oid, num in state["numbers"].items() if num == n]
    return next((o for o in options() if ids and o.id == ids[0]), None)
