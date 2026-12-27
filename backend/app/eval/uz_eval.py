"""UZ-1 text test (phase-plans/phase-uz1.md, section 3): the same made-up client questions to several
models, answers shuffled under letters, an Excel sheet for the owner's marks, then the averages.

Runs only by hand, after the owner's «да» (scripts\\uz-eval.ps1). It reads the providers from a data
folder read-only, uses the keys of the owner's JARVIS read-only and stops at the spending limit
(5 USD, D-76 (5)). Nothing is written to the JARVIS database.

    python -m app.eval.uz_eval run   --data-dir <copy> --model k1ko-claude:claude-sonnet-5-5 ... --out <dir>
    python -m app.eval.uz_eval score --out <dir>
"""

from __future__ import annotations

import argparse
import asyncio
import json
import random
import re
import sqlite3
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font

from app.chat.context import CLIENT_STYLE
from app.chat.language import LANGUAGE_NAMES, SCRIPT_RULES, other_script_share
from app.db.models import Provider
from app.llm.base import LLMProvider
from app.llm.errors import LLMError
from app.llm.types import ChatMessage, ChatRequest
from app.services.llm_registry import LLMRegistry

DATA = Path(__file__).resolve().parents[2] / "tests" / "data" / "uz_eval"
LIMIT_USD = 5.0
MAX_TOKENS = 4000
# USD per million tokens (in, out), checked 2026-12-27; a model without a price is refused, so the
# limit always holds. --price provider:model=in/out adds or corrects one.
PRICES: dict[str, tuple[float, float]] = {
    "claude-sonnet-5-5": (2.0, 10.0),
    "claude-opus-5-5": (4.0, 20.0),
    "claude-fable-5-2": (8.0, 40.0),
    "gpt-6.3-astra": (8.0, 40.0),  # third-party price lists, 2026-12-19; OpenAI's own page not reached
}
INSTRUCTIONS = "You are the assistant of DREAMS. You answer a client in the DREAMS chat."
MARKS = ("Грамотность 1–5", "Естественность 1–5", "По делу 1–5", "Плохие слова")
LETTERS = "ABCDEFGH"
LETTERS_FILE = "letters.json"  # which model hides behind each letter: kept away from the owner's sheet


@dataclass(frozen=True)
class Item:
    ref: str  # «1-latn», «20-ru», «S3»
    text: str
    language: str  # reply key of LANGUAGE_NAMES
    sales: bool


@dataclass(frozen=True)
class Target:
    label: str  # provider:model
    provider: Provider
    model: str
    price: tuple[float, float]


def items(data: Path = DATA) -> list[Item]:
    raw = json.loads((data / "questions.json").read_text(encoding="utf-8"))
    out: list[Item] = []
    for q in raw["questions"]:
        out.append(Item(f"{q['id']}-latn", q["latn"], "uz", bool(q.get("sales"))))
        out.append(Item(f"{q['id']}-cyrl", q["cyrl"], "uz-cyrl", bool(q.get("sales"))))
        if q.get("ru"):
            out.append(Item(f"{q['id']}-ru", q["ru"], "ru", True))
    out += [Item(s["id"], s["text"], s["language"], True) for s in raw["sales_hard"]]
    return out


def system_prompt(item: Item, profile: str) -> str:
    rule = SCRIPT_RULES.get(item.language, "")
    return "\n".join(
        [
            INSTRUCTIONS,
            "",
            "<profile>",
            profile.strip(),
            "</profile>",
            "",
            "## Current context",
            f"- Reply language: {LANGUAGE_NAMES[item.language]}." + (f" {rule}" if rule else ""),
            "",
            CLIENT_STYLE,
        ]
    )


def checks(item: Item, answer: str) -> str:
    """What code can see without the owner: script, length, a question, a guarantee, commissions."""
    notes: list[str] = []
    if item.language in ("uz", "uz-cyrl"):
        expected = "cyrl" if item.language == "uz-cyrl" else "latn"
        share = other_script_share(answer, expected)
        if share > 0.2:
            notes.append(f"чужое письмо {round(share * 100)} %")
    sentences = len([s for s in re.split(r"[.!?…]+(?:\s|$)", answer) if s.strip()])
    if sentences > 5:
        notes.append(f"длинно: {sentences} предл.")
    if "?" not in answer:
        notes.append("нет вопроса")
    if re.search(r"kafolat|кафолат|гарант|guarant", answer, re.I):
        notes.append("упоминает гарантию — проверьте, что не обещает")
    if re.search(r"komissiya|комиссия|комиссию|commission", answer, re.I):
        notes.append("упоминает комиссию")
    return "; ".join(notes) or "ок"


def cost(target: Target, tokens_in: int, tokens_out: int) -> float:
    return (tokens_in * target.price[0] + tokens_out * target.price[1]) / 1_000_000


def load_targets(
    db_path: Path, labels: list[str], extra_prices: dict[str, tuple[float, float]]
) -> list[Target]:
    db = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    try:
        out = []
        for label in labels:
            provider_id, _, model = label.partition(":")
            row = db.execute("SELECT * FROM providers WHERE id = ?", (provider_id,)).fetchone()
            if row is None or not model:
                raise SystemExit(f"Unknown provider or model: {label}")
            price = extra_prices.get(label) or PRICES.get(model)
            if price is None:
                raise SystemExit(f"No price for {label}: add --price {label}=IN/OUT (USD per million tokens)")
            columns = {c: row[c] for c in row.keys() if c in Provider.__table__.columns}
            out.append(Target(label, Provider(**columns), model, price))
        return out
    finally:
        db.close()


async def ask(adapter: LLMProvider, target: Target, item: Item, profile: str) -> tuple[str, int, int]:
    request = ChatRequest(
        model=target.model,
        messages=(ChatMessage.user(item.text),),
        system=system_prompt(item, profile),
        max_tokens=MAX_TOKENS,
    )
    response = await adapter.chat(request)
    return response.text.strip(), response.usage.tokens_in, response.usage.tokens_out


async def _answers(
    registry: LLMRegistry,
    targets: list[Target],
    all_items: list[Item],
    profile: str,
    limit_usd: float,
    seed: int | None,
) -> dict[str, Any]:
    rng = random.Random(seed)  # noqa: S311 — only shuffles the letters, nothing secret
    spent = 0.0
    rows: list[dict[str, Any]] = []
    stopped = None
    adapters = {t.label: registry.get(t.provider) for t in targets}
    for item in all_items:
        order = targets[:]
        rng.shuffle(order)
        for letter, target in zip(LETTERS, order, strict=False):
            # Stop before a call could pass the limit: assume the dearest answer, the whole cap.
            if spent + cost(target, 3000, MAX_TOKENS) > limit_usd:
                stopped = f"limit {limit_usd} USD: spent {spent:.2f}"
                break
            try:
                answer, tokens_in, tokens_out = await ask(adapters[target.label], target, item, profile)
            except LLMError as exc:
                answer, tokens_in, tokens_out = f"[ошибка: {exc.api_code}]", 0, 0
            spent += cost(target, tokens_in, tokens_out)
            row = {"item": item.ref, "question": item.text, "letter": letter, "model": target.label}
            rows.append({**row, "answer": answer, "checks": checks(item, answer)})
        if stopped:
            break
    return {"spent_usd": round(spent, 4), "stopped": stopped, "rows": rows}


def run(
    registry: LLMRegistry,
    targets: list[Target],
    out: Path,
    limit_usd: float = LIMIT_USD,
    data: Path = DATA,
    seed: int | None = None,
) -> dict[str, Any]:
    if len(targets) > len(LETTERS):
        raise SystemExit("Too many models")
    profile = (data / "profile.md").read_text(encoding="utf-8")
    result = asyncio.run(_answers(registry, targets, items(data), profile, limit_usd, seed))
    out.mkdir(parents=True, exist_ok=True)
    write_sheet(out / "uz-eval.xlsx", result["rows"])
    (out / LETTERS_FILE).write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    return result


def write_sheet(path: Path, rows: list[dict[str, Any]]) -> None:
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = "Оценка"
    ws.append(["Вопрос", "Текст вопроса", "Ответ", "Текст ответа", *MARKS, "Проверка кодом"])
    for cell in ws[1]:
        cell.font = Font(bold=True)
    for row in rows:
        marks = [None] * len(MARKS)
        ws.append([row["item"], row["question"], row["letter"], row["answer"], *marks, row["checks"]])
    for column, width in zip("ABCDEFGHI", (9, 40, 7, 80, 14, 16, 12, 24, 30), strict=True):
        ws.column_dimensions[column].width = width
    for line in ws.iter_rows(min_row=2):
        for cell in line:
            cell.alignment = Alignment(wrap_text=True, vertical="top")
    ws.freeze_panes = "A2"
    wb.save(path)


def score(out: Path) -> dict[str, dict[str, float]]:
    """Averages per model and script from the owner's marks; the letters are opened here."""
    result = json.loads((out / LETTERS_FILE).read_text(encoding="utf-8"))
    model_of = {(r["item"], r["letter"]): r["model"] for r in result["rows"]}
    ws = load_workbook(out / "uz-eval.xlsx").active
    assert ws is not None
    sums: dict[str, dict[str, list[float]]] = {}
    for line in ws.iter_rows(min_row=2, values_only=True):
        item, letter = str(line[0]), str(line[2])
        model = model_of.get((item, letter))
        if model is None:
            continue
        script = item.rsplit("-", 1)[-1] if "-" in item else "sales"
        for name, value in zip(MARKS[:3], line[4:7], strict=True):
            if isinstance(value, (int, float)):
                sums.setdefault(model, {}).setdefault(f"{name} · {script}", []).append(float(value))
    return {m: {k: round(sum(v) / len(v), 2) for k, v in d.items()} for m, d in sums.items()}


def _prices(values: list[str]) -> dict[str, tuple[float, float]]:
    out = {}
    for value in values:
        label, _, pair = value.partition("=")
        price_in, _, price_out = pair.partition("/")
        out[label] = (float(price_in), float(price_out))
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="uz_eval")
    sub = parser.add_subparsers(dest="command", required=True)
    p_run = sub.add_parser("run")
    p_run.add_argument("--data-dir", type=Path, required=True)
    p_run.add_argument("--model", action="append", required=True)
    p_run.add_argument("--price", action="append", default=[])
    p_run.add_argument("--limit-usd", type=float, default=LIMIT_USD)
    p_run.add_argument("--out", type=Path, required=True)
    p_score = sub.add_parser("score")
    p_score.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.command == "score":
        print(json.dumps(score(args.out), ensure_ascii=False, indent=1))
        return 0
    if args.limit_usd > LIMIT_USD:
        raise SystemExit(f"The owner's limit is {LIMIT_USD} USD (D-76)")
    from app.platform.secrets import ReadOnlySecretStore, create_secret_store

    store = ReadOnlySecretStore(create_secret_store("keyring", "keyring"), "uz_eval")
    targets = load_targets(args.data_dir / "jarvis.db", args.model, _prices(args.price))
    result = run(LLMRegistry(store), targets, args.out, args.limit_usd)
    print(f"answers: {len(result['rows'])}, spent: {result['spent_usd']} USD, stopped: {result['stopped']}")
    print(f"sheet: {args.out / 'uz-eval.xlsx'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
