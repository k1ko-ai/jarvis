import { beforeAll, describe, expect, it } from "vitest";
import i18n from "../i18n";
import { auditLabel, crmChange, deviceLine, learningRun, secretChange } from "./ActivityPage";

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

  it("CRM-2: counts, dates and statuses only", () => {
    expect(auditLabel("crm.export")).toBe("CRM: выгрузка в Excel");
    expect(auditLabel("crm.commission.received")).toBe("CRM: комиссия вуза получена");
    expect(crmChange("crm.export", { rows: 3, start: "2026-11", end: "2026-12", filters: {} })).toBe("строк: 3 · 2026-11 — 2026-12");
    expect(crmChange("crm.case.lead_status", { from: null, to: 2, call_date: "2026-12-23" })).toBe("разговор 23.12.2026");
    expect(crmChange("crm.case.doc", { doc: "x", status: "present" })).toBe("есть");
    expect(crmChange("crm.commission.created", { commission: "x", status: "expected" })).toBe("");
  });
});

describe("devices in the Journal (F-52)", () => {
  beforeAll(async () => {
    await i18n.changeLanguage("ru");
  });

  const entry = (action: string, target: string | null, data: Record<string, unknown> | null = null) =>
    ({ id: 1, ts: "2026-12-26T16:00:00Z", actor: "user", action, target, decision: null, data });
  const names = new Map([["device-iphone", "iPhone"]]);

  it("names the device of a sign-in and never shows its code", () => {
    expect(deviceLine(entry("auth.session", "device-iphone"), names)).toBe("iPhone");
    expect(deviceLine(entry("auth.session", "device-iphone", { reason: "wrong_pin" }), names)).toBe("iPhone · неверный PIN");
    expect(deviceLine(entry("crm.export", null, { device_id: "device-iphone" }), names)).toBe("iPhone");
    const gone = deviceLine(entry("auth.unlock", "01MAAAAAAAAAAAAAAAAAAAAAAA"), names);
    expect(gone).toBe("устройство (удалено)");
    expect(deviceLine(entry("crm.case.created", "01MAAAAAAAAAAAAAAAAAAAAAAA"), names)).toBeNull();
  });

  it("names a template in the Journal (CRM-2 remark 3)", () => {
    expect(crmChange("crm.template.archived", { template: "Германия · visa · туристическая" })).toBe("Германия · Виза · туристическая");
  });
});
