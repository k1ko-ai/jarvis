/**
 * Phase 2 end-to-end suite: AI providers, model roles, chat with streaming, stop, retry,
 * fallback consent, feedback and attachments. The test backend uses FakeLLMProvider for
 * every provider (e2e/server.py): no network, no real keys. Synthetic data only (CG-1).
 * Runs after phase1.spec.ts on the same backend, on desktop and phone viewports.
 */
import { expect, test, type Page } from "@playwright/test";
import {
  Coverage,
  NEW_PIN,
  PIN,
  expectNoHorizontalScroll,
  expectTargetsAtLeast44px,
  launchCodes,
  nameOf,
  newPage,
  skipVoiceControls,
} from "./helpers";

test.describe.configure({ mode: "serial" });

const SYNTHETIC_KEY = "sk-SYNTHETIC-e2e-key-0000000000000000";

let page: Page;
const cov = new Coverage();
const heading = () => page.getByRole("heading", { level: 1 });
const modal = () => page.getByRole("dialog");
const toast = (text: string | RegExp) => page.getByRole("status").filter({ hasText: text }).first();
const nav = (name: string) => page.getByRole("navigation").getByRole("link", { name });
const isPhone = () => (page.viewportSize()?.width ?? 1280) < 768;
const assistant = () => page.locator(".msg--assistant");
const composer = () => page.getByRole("textbox", { name: "Сообщение для JARVIS…" });

async function openAi() {
  await cov.click(nav("Настройки"));
  await cov.click(page.getByRole("link", { name: "AI-провайдеры →" }));
  await expect(heading()).toHaveText("AI-провайдеры");
}

async function openChat() {
  await cov.click(nav("AI-чат"));
  await expect(heading()).toHaveText("AI-чат");
}

async function send(text: string) {
  await composer().fill(text);
  await cov.click(page.getByRole("button", { name: "Отправить" }));
}

test.beforeAll(async ({ browser }, info) => {
  page = await newPage(browser, info);
});

test("pairs a device (PIN from Phase 1 or a new one)", async ({}, info) => {
  await page.goto(`/#launch=${launchCodes(info)[2]}`);
  const setup = page.getByRole("heading", { name: "Задайте PIN" });
  const login = page.getByRole("heading", { name: "Введите PIN" });
  await expect(setup.or(login)).toBeVisible();
  const pins = page.locator("input[type=password]");
  if (await setup.isVisible()) {
    await pins.nth(0).fill(PIN);
    await pins.nth(1).fill(PIN);
    await cov.click(page.getByRole("button", { name: "Задать PIN" }));
  } else {
    await pins.fill(NEW_PIN);
    await cov.click(page.getByRole("button", { name: "Войти" }));
  }
  await expect(heading()).toContainText(/Добр/);
});

test("chat without a configured model explains what to do", async () => {
  await openChat();
  await cov.click(page.getByRole("button", { name: "+ Новый чат" }).first());
  await send("Привет");
  await expect(page.getByText("Для этого не настроена AI-модель")).toBeVisible();
  await cov.click(page.getByRole("link", { name: "Настроить AI-провайдеров →" }));
  await expect(heading()).toHaveText("AI-провайдеры");
});

test("adds a provider with a write-only key, tests it and assigns the main role", async () => {
  await openAi();
  await cov.click(page.getByRole("button", { name: "+ Добавить провайдера" }));
  await cov.select(modal().getByLabel("Тип"), "openai");
  await modal().getByLabel("ID (латиница, цифры, -)").fill("primary");
  await modal().getByLabel("Название").fill("Primary");
  await modal().getByLabel("Ключ API").fill(SYNTHETIC_KEY);
  await cov.click(modal().getByRole("button", { name: "Создать" }));
  await expect(modal()).toHaveCount(0);

  const card = page.getByRole("article", { name: "Primary" });
  await expect(card.getByText("ключ сохранён")).toBeVisible();
  await cov.click(card.getByRole("button", { name: "Проверить связь" }));
  await expect(toast(/Связь есть: моделей — 2/)).toBeVisible();
  // The key is never shown back, anywhere on the page.
  expect(await page.content()).not.toContain(SYNTHETIC_KEY);

  await cov.select(page.getByLabel("Основной чат: Провайдеры"), "primary");
  await page.getByLabel("Основной чат: Модель").fill("fake-small");
  await cov.click(page.getByRole("button", { name: "Сохранить роли" }));
  await expect(toast("Сохранено")).toBeVisible();
});

test("chat streams a sanitised Markdown reply and shows what was used", async () => {
  await openChat();
  // The refused first message left no trace, so the conversation still has no title.
  await cov.click(page.getByRole("button", { name: "Новый разговор" }));
  await send("Составь короткий список");
  const reply = assistant().last();
  await expect(reply.locator("strong")).toHaveText("Готово.");
  await expect(reply.locator("li")).toHaveCount(2);
  await cov.click(reply.getByText(/Что я использовал/));
  await expect(reply.getByText("primary · fake-small", { exact: true })).toBeVisible();
});

test("feedback: thumbs up, thumbs down and a correction are saved", async () => {
  const reply = assistant().last();
  await cov.click(reply.getByRole("button", { name: "Хороший ответ" }));
  await expect(toast("Спасибо, оценка сохранена")).toBeVisible();
  await expect(reply.getByRole("button", { name: "Хороший ответ" })).toHaveAttribute("aria-pressed", "true");
  await cov.click(reply.getByRole("button", { name: "Плохой ответ" }));
  await reply.getByRole("button", { name: "Своя причина…" }).click();
  await reply.getByLabel("Своя причина…").fill("Нет цифр из отчёта");
  await cov.click(reply.getByTestId("feedback-reasons").getByRole("button", { name: "Сохранить" }));
  await expect(reply.getByRole("button", { name: "Плохой ответ" })).toHaveAttribute("aria-pressed", "true");
  await cov.click(reply.getByRole("button", { name: "Исправить ответ" }));
  await modal().getByLabel("Правильный ответ").fill("Короткий правильный ответ.");
  await cov.click(modal().getByRole("button", { name: "Сохранить" }));
  await expect(modal()).toHaveCount(0);
});

test("Stop ends a streaming reply and Retry answers again", async () => {
  await send("Answer slow please");
  const stop = page.getByRole("button", { name: "■ Остановить" });
  await expect(assistant().last()).toContainText("Long answer");
  const started = Date.now();
  await cov.click(stop);
  await expect(assistant().last().getByText("Остановлено")).toBeVisible();
  expect(Date.now() - started).toBeLessThan(3000);
  await cov.click(assistant().last().getByRole("button", { name: "↻ Повторить" }));
  await expect(page.getByRole("button", { name: "■ Остановить" })).toBeVisible();
  await cov.click(page.getByRole("button", { name: "■ Остановить" }));
  await expect(assistant().last().getByText("Остановлено")).toBeVisible();
});

test("a reply cut at the length limit is marked; an empty one fails with Retry", async () => {
  await send("Story cut please");
  await expect(assistant().last()).toContainText("Меня зовут М");
  await expect(assistant().last().getByText(/Ответ обрезан: достигнут лимит длины/)).toBeVisible();
  await send("Story empty please");
  await expect(assistant().last().getByText("Ответ не получен: Модель исчерпала лимит длины, не написав текст")).toBeVisible();
  await expect(assistant().last().getByRole("button", { name: "↻ Повторить" })).toBeVisible();
  await send("Составь короткий список");
  await expect(assistant().last().locator("strong")).toHaveText("Готово.");
});

test("fallback asks first and is labelled when accepted", async () => {
  await openAi();
  await cov.click(page.getByRole("button", { name: "+ Добавить провайдера" }));
  await cov.select(modal().getByLabel("Тип"), "anthropic");
  await modal().getByLabel("ID (латиница, цифры, -)").fill("backup");
  await modal().getByLabel("Название").fill("Backup");
  await modal().getByLabel("Ключ API").fill(SYNTHETIC_KEY);
  await cov.click(modal().getByRole("button", { name: "Создать" }));
  await cov.click(page.getByRole("article", { name: "Backup" }).getByRole("button", { name: "Проверить связь" }));
  await cov.select(page.getByLabel("Основной чат: Резервная модель", { exact: true }), "backup");
  await page.getByLabel("Основной чат: Резервная модель Модель").fill("fake-small");
  await cov.select(page.getByLabel("Основной чат: Если модель не отвечает"), "ask");
  await cov.click(page.getByRole("button", { name: "Сохранить роли" }));
  await expect(toast("Сохранено")).toBeVisible();

  await openChat();
  await cov.click(page.getByRole("button", { name: "Составь короткий список" }));
  await send("This will fail");
  await expect(modal().getByRole("heading", { name: "Переключиться на резервную модель?" })).toBeVisible();
  await cov.click(modal().getByRole("button", { name: "Да, в этот раз" }));
  const reply = assistant().last();
  await expect(reply.getByText("Backup model answer.")).toBeVisible();
  await cov.click(reply.getByText(/Что я использовал/));
  await expect(reply.getByText(/Ответила резервная модель после ошибки primary/)).toBeVisible();

  await send("fail again");
  await cov.click(modal().getByRole("button", { name: "Нет" }));
  await expect(assistant().last().getByText(/Переключение на резервную модель отклонено/)).toBeVisible();
  // Answering "for this chat" is offered too; it is exercised on the next failure.
  await send("fail once more");
  await cov.click(modal().getByRole("button", { name: "Да, для этого чата" }));
  await expect(assistant().last().getByText("Backup model answer.")).toBeVisible();
});

test("attaches a text file, can remove one before sending", async () => {
  const input = page.getByTestId("file-input");
  await input.setInputFiles({ name: "заметки.txt", mimeType: "text/plain", buffer: Buffer.from("Synthetic note: buy milk.") });
  await expect(page.locator(".composer__files")).toContainText("заметки.txt");
  await cov.click(page.getByRole("button", { name: "Убрать файл" }));
  await expect(page.locator(".composer__files")).toHaveCount(0);
  const chooser = page.waitForEvent("filechooser");
  await cov.click(page.getByRole("button", { name: "Прикрепить файл" }));
  await (await chooser).setFiles({ name: "notes.txt", mimeType: "text/plain", buffer: Buffer.from("Synthetic note two.") });
  await send("What is in the file?");
  await expect(page.locator(".msg--user").last()).toContainText("notes.txt");
  await expect(assistant().last().locator("strong")).toHaveText("Готово.");
});

test("rename and delete a conversation", async () => {
  await cov.click(page.getByRole("button", { name: "Переименовать" }));
  await page.getByRole("textbox", { name: "Переименовать" }).fill("Синтетический разговор");
  await cov.click(page.getByRole("button", { name: "Сохранить" }));
  await expect(page.getByRole("heading", { name: "Синтетический разговор" })).toBeVisible();
  await cov.click(page.getByRole("button", { name: "Удалить" }));
  await cov.click(modal().getByRole("button", { name: "Удалить" }));
  await expect(page.getByRole("button", { name: "Синтетический разговор" })).toHaveCount(0);
});

test("dashboard widget shows providers and the main model", async () => {
  await cov.click(nav("Главная"));
  const widget = page.locator("section").filter({ has: page.getByRole("heading", { name: "AI-провайдеры" }) });
  await expect(widget.getByText("Primary", { exact: true })).toBeVisible();
  await expect(widget.getByText("primary · fake-small", { exact: true })).toBeVisible();
});

test("provider settings: budget, prices, key replace and delete, toggles", async () => {
  await openAi();
  const card = page.getByRole("article", { name: "Backup" });
  await card.getByLabel("Бюджет на месяц, $").fill("5");
  await cov.click(card.getByRole("button", { name: "Сохранить" }).first());
  await expect(card.getByText(/\/ \$5\.00/)).toBeVisible();
  await card.getByLabel("fake-small in").fill("1");
  await card.getByLabel("fake-small out").fill("2");
  await cov.click(card.getByRole("button", { name: "Сохранить" }).last());
  await expect(card.getByText("цена не указана")).toHaveCount(0);
  await cov.click(card.getByRole("button", { name: "Заменить ключ" }));
  await card.getByLabel("Ключ API").fill(SYNTHETIC_KEY + "2");
  await cov.click(card.getByRole("button", { name: "Сохранить" }).nth(0));
  await expect(card.getByText("ключ сохранён")).toBeVisible();
  await cov.click(card.getByRole("button", { name: "Удалить ключ" }));
  await expect(card.getByText("нет ключа")).toBeVisible();
  // Toggles reflect the saved state, so they change once the server has answered.
  await card.getByLabel("По умолчанию").click();
  await expect(card.getByLabel("По умолчанию")).toBeChecked();
  await card.getByLabel("Включён").click();
  await expect(card.getByLabel("Включён")).not.toBeChecked();

  await page.getByLabel("Общий бюджет AI на месяц, $").fill("50");
  const budgetPanel = page.locator("section").filter({ has: page.getByRole("heading", { name: "Потрачено в этом месяце" }) });
  await cov.click(budgetPanel.getByRole("button", { name: "Сохранить" }));
  await expect(budgetPanel.getByText(/\/ \$50\.00/)).toBeVisible();

  await cov.click(card.getByRole("button", { name: "Удалить", exact: true }));
  await cov.click(modal().getByRole("button", { name: "Удалить", exact: true }));
  await expect(page.getByRole("article", { name: "Backup" })).toHaveCount(0);
  await cov.click(page.getByRole("link", { name: "← Настройки" }));
  await expect(heading()).toHaveText("Настройки");
});

test("every model role can be assigned from the roles table", async () => {
  await openAi();
  const rows = page.locator("table.roles tbody tr");
  const count = await rows.count();
  expect(count).toBe(11); // with «Ответы клиентам» (role client, UZ-1 D-79)
  for (let i = 0; i < count; i++) {
    const row = rows.nth(i);
    const provider = row.locator("select").nth(0);
    if ((await provider.inputValue()) === "") {
      await cov.select(provider, "primary");
      await row.locator("input").first().fill("fake-large");
    }
    await cov.select(row.locator("select").nth(1), "");
    await cov.select(row.locator("select").last(), "never");
    await cov.select(row.locator("select").last(), "ask");
  }
  await cov.click(page.getByRole("button", { name: "Сохранить роли" }));
  await expect(toast("Сохранено")).toBeVisible();
  await expect(page.getByLabel("Основной чат: Модель")).toHaveValue("fake-small");
});

test("layout: touch targets ≥ 44 px and no horizontal scroll on chat and AI screens", async () => {
  await openChat();
  await cov.click(page.getByRole("button", { name: "+ Новый чат" }).first());
  await send("Layout check");
  await expect(assistant().last().locator("strong")).toHaveText("Готово.");
  await expectTargetsAtLeast44px(page);
  await expectNoHorizontalScroll(page);
  if (isPhone()) {
    await cov.click(page.getByRole("button", { name: "К разговорам" }));
    await expect(page.getByRole("button", { name: "Layout check" })).toBeVisible();
  }
  await openAi();
  await expectTargetsAtLeast44px(page);
  await expectNoHorizontalScroll(page);
});

test("every visible button, link and select on chat and AI screens was exercised", async () => {
  // Navigation and the top bar belong to Phase 1 and are swept by its suite.
  for (const control of await page.locator("nav a, header.topbar button, header.topbar select").all()) cov.used.add(await nameOf(control));
  const missing: string[] = [];
  await openChat();
  await cov.click(page.getByRole("button", { name: "Layout check" }));
  skipVoiceControls(cov);
  missing.push(...(await cov.unexercised(page)).map((n) => `chat: ${n}`));
  if (isPhone()) {
    await cov.click(page.getByRole("button", { name: "К разговорам" }));
    skipVoiceControls(cov);
    missing.push(...(await cov.unexercised(page)).map((n) => `chat list: ${n}`));
  }
  await openAi();
  missing.push(...(await cov.unexercised(page)).map((n) => `ai: ${n}`));
  expect(missing).toEqual([]);
});
