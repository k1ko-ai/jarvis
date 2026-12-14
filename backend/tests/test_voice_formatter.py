"""Voice formatter (VOICE_SYSTEM §5, acceptance 4): replies are read without markup."""

from __future__ import annotations

from app.voice.formatter import MORE, for_speech


def test_markdown_tables_code_links_and_emoji_are_removed() -> None:
    reply = (
        "# Отчёт 📊\n\n"
        "**Итог:** продажи выросли на _12 %_.\n\n"
        "| Месяц | Сумма |\n|---|---|\n| Март | 10 |\n\n"
        "```python\nprint('секрет')\n```\n\n"
        "- первое\n- второе\n1. третье\n\n"
        "> цитата\n\n"
        "Подробнее: [отчёт](https://example.com/report), https://example.com/raw и ![график](a.png)"
    )
    spoken = for_speech(reply, "ru")
    assert (
        spoken == "Отчёт. Итог: продажи выросли на 12 %. первое. второе. третье. цитата. Подробнее: отчёт, и."
    )
    for leftover in ("#", "*", "|", "```", "print", "https://", "📊", "](", "!["):
        assert leftover not in spoken


def test_a_long_reply_is_cut_at_a_sentence_and_points_to_the_screen() -> None:
    sentence = "Это одно длинное предложение для проверки обрезки текста. "
    spoken = for_speech(sentence * 60, "ru", limit=300)
    assert len(spoken) <= 300
    assert spoken.endswith(MORE["ru"])
    assert spoken.removesuffix(MORE["ru"]).rstrip().endswith(".")


def test_the_screen_note_follows_the_reply_language() -> None:
    assert for_speech("A long sentence here. " * 200, "en", limit=200).endswith(MORE["en"])
    assert for_speech("Uzun gap shu yerda. " * 200, "uz", limit=200).endswith(MORE["uz"])


def test_short_plain_text_is_kept() -> None:
    assert for_speech("Готово!", "ru") == "Готово!"
    assert for_speech("", "ru") == ""
    assert for_speech("```\nonly code\n```", "ru") == ""
