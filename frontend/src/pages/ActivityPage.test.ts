import { beforeAll, describe, expect, it } from "vitest";
import i18n from "../i18n";
import { learningRun } from "./ActivityPage";

describe("a learning run in the Journal (D-64)", () => {
  beforeAll(async () => {
    await i18n.changeLanguage("ru");
  });

  it("says which check dropped a card and the word it found", () => {
    const text = learningRun({
      status: "ok",
      proposals: 0,
      signals: 2,
      dropped: [{ reason: "forbidden", subject: "key", word: "ключа" }, { reason: "unreadable" }],
    });
    expect(text).toBe(
      "разбор готов, новых предложений: 0 · сигналов в разборе: 2 · отброшено проверкой: " +
        "запрещённая тема «ключи» (слово «ключа»); ответ модели не прочитан",
    );
  });

  it("shows the limit and the spend when the limit stopped the analysis", () => {
    expect(learningRun({ status: "limit_reached", proposals: 0, signals: 0, limit_usd: 0, spent_usd: 0.0016 })).toBe(
      "разбор не запущен: лимит обучения исчерпан · лимит $0.00, потрачено $0.0016",
    );
  });
});
