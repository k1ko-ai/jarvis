import { beforeAll, describe, expect, it } from "vitest";
import i18n from "../i18n";
import { auditLabel, crmChange, learningRun, secretChange } from "./ActivityPage";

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

describe("a key change in the Journal (D-65)", () => {
  beforeAll(async () => {
    await i18n.changeLanguage("ru");
  });

  it("names whose key changed and where, never the value", () => {
    expect(secretChange("provider.k1ko-claude.api_key", { device_id: "01DEVICE" })).toBe(
      "ключ провайдера k1ko-claude · в Настройках",
    );
    expect(secretChange("provider.open-ai.api_key", { source: "script" })).toBe("ключ провайдера open-ai · скриптом set-secret");
    expect(secretChange("voice.azure.api_key", { device_id: "01DEVICE" })).toBe("ключ Azure Speech · в Настройках");
    expect(secretChange("memory" + ".key", { source: "jarvis" })).toBe("ключ памяти · JARVIS при первом запуске");
    expect(secretChange("some.token", {})).toBe("some.token");
  });
});

describe("CRM in the Journal (D-74)", () => {
  beforeAll(async () => {
    await i18n.changeLanguage("ru");
  });

  it("shows the stage move, the closing reason and the refused field — no name or phone", () => {
    expect(auditLabel("crm.case.stage")).toBe("CRM: этап дела");
    expect(crmChange("crm.case.stage", { from: 7, to: 8, outcome: "visa" })).toBe("7 → 8. Решение получено · Виза выдана");
    expect(crmChange("crm.case.closed", { reason: "expensive", stage: 2 })).toBe("Дорого · закрыто на этапе 2");
    expect(crmChange("crm.rejected", { field: "note", reason: "passport" })).toBe("Заметка — похоже на номер паспорта");
    const fixed = { kind: "service", amount_minor: 12000000, currency: "UZS", before: { kind: "service", amount_minor: 1200000000, currency: "USD" } };
    expect(crmChange("crm.payment.updated", fixed).replace(/\s/g, " ")).toBe("Оплата услуг 12 000 000 USD → 12 000 000 UZS");
    expect(auditLabel("crm.payment.deleted")).toBe("CRM: оплата удалена");
  });
});
