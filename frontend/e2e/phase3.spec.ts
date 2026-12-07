/**
 * Phase 3 end-to-end suite: long-term memory. "Remember" in the chat, the Memory screen
 * (badges, search, filters, add, versioned edit, outdated, review queue, delete and delete
 * forever, export), "forget" and "that's outdated" cards in the chat, the dashboard widget.
 * The test backend runs memory in full-text mode (no embedding model download) and the fake
 * model (e2e/server.py). Synthetic data only (CG-1). Runs after phase2.spec.ts on the same backend.
 */
import { expect, test, type Page } from "@playwright/test";
import { Coverage, NEW_PIN, PIN, expectNoHorizontalScroll, expectTargetsAtLeast44px, launchCodes, nameOf, newPage } from "./helpers";

test.describe.configure({ mode: "serial" });

let page: Page;
let pin = PIN; // the suite logs in with the PIN Phase 1 left
const BACKUP_PASSWORD = "synthetic-e2e-backup-pass"; // test value, test backend only
const cov = new Coverage();
const heading = () => page.getByRole("heading", { level: 1 });
const modal = () => page.getByRole("dialog");
const toast = (text: string | RegExp) => page.getByRole("status").filter({ hasText: text }).first();
const nav = (name: string) => page.getByRole("navigation").getByRole("link", { name });
const assistant = () => page.locator(".msg--assistant");
const composer = () => page.getByRole("textbox", { name: "Сообщение для JARVIS…" });
const entries = () => page.locator(".memory-item");
const entry = (text: string | RegExp) => entries().filter({ hasText: text });
const tab = (name: string) => page.getByRole("tab", { name });

async function openMemory() {
  await cov.click(nav("Память"));
  await expect(heading()).toHaveText("Память");
}

async function openChat() {
  await cov.click(nav("AI-чат"));
  await expect(heading()).toHaveText("AI-чат");
}

async function ask(text: string) {
  const before = await assistant().count();
  await composer().fill(text);
  await cov.click(page.getByRole("button", { name: "Отправить" }));
  await expect(assistant()).toHaveCount(before + 1);
  await expect(assistant().last()).toContainText("Готово");
  await expect(page.getByRole("button", { name: "■ Остановить" })).toHaveCount(0);
}

async function addEntry(content: string, kind?: string) {
  await cov.click(page.getByRole("button", { name: "+ Добавить в память" }));
  await modal().getByLabel("Что запомнить").fill(content);
  if (kind) await cov.select(modal().getByLabel("Вид"), { label: kind });
  await cov.click(modal().getByRole("button", { name: "Создать" }));
}

test.beforeAll(async ({ browser }, info) => {
  page = await newPage(browser, info);
});

test("pairs a device", async ({}, info) => {
  await page.goto(`/#launch=${launchCodes(info)[3]}`);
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
    pin = NEW_PIN;
    await cov.click(page.getByRole("button", { name: "Войти" }));
  }
  await expect(heading()).toContainText(/Добр/);
});

test("an empty memory explains how to fill it; the dashboard widget shows it", async () => {
  const widget = page.locator(".card").filter({ has: page.getByRole("heading", { name: "Память" }) });
  await expect(widget.getByText("только по словам")).toBeVisible();
  await openMemory();
  await expect(page.getByText(/Скажите в чате «Запомни, что …»/)).toBeVisible();
  await expect(page.getByText(/Зашифрована на этом компьютере/)).toBeVisible();
});

test("\"remember\" in the chat is saved and shown as a fact", async () => {
  await openChat();
  await cov.click(page.locator("button:visible", { hasText: "+ Новый чат" }).first());
  await ask("Запомни, что отчёты для компании Альфа я делаю в Excel");
  await openMemory();
  const saved = entry("отчёты для компании Альфа я делаю в Excel");
  await expect(saved).toHaveCount(1);
  await expect(saved.getByText("✅ факт")).toBeVisible();
  await expect(saved.getByText("вы сказали")).toBeVisible();
});

test("add by hand: an assumption, a duplicate, and a refused password", async () => {
  await addEntry("Возможно, клиент Бета предпочитает звонки по утрам", "Предположение");
  await expect(toast("Сохранено в память")).toBeVisible();
  await expect(entry("клиент Бета").getByText("💭 предположение")).toBeVisible();

  await addEntry("Возможно, клиент Бета предпочитает звонки по утрам");
  await expect(toast("Это уже запомнено")).toBeVisible();
  await expect(entry("клиент Бета")).toHaveCount(1);

  await addEntry("Пароль от почты: Synthetic-Pass-9931");
  await expect(modal().getByRole("alert")).toContainText("Похоже на пароль");
  await cov.click(modal().getByRole("button", { name: "Закрыть" }));
  await expect(entry("Synthetic-Pass")).toHaveCount(0);
});

test("search and filters", async () => {
  await page.getByRole("searchbox", { name: "Поиск в памяти" }).fill("Альфа");
  await cov.click(page.getByRole("button", { name: "Поиск в памяти" }));
  await expect(entries()).toHaveCount(1);
  await page.getByRole("searchbox", { name: "Поиск в памяти" }).fill("");
  await expect(entries()).toHaveCount(2);
  await cov.select(page.getByLabel("Вид"), { label: "Предположение" });
  await expect(entries()).toHaveCount(1);
  await cov.select(page.getByLabel("Вид"), { label: "Все виды" });
  await cov.select(page.getByLabel("Категория"), { label: "Знания" });
  await expect(page.getByText("Ничего не найдено")).toBeVisible();
  await cov.select(page.getByLabel("Категория"), { label: "Все категории" });
  await expect(entries()).toHaveCount(2);
});

test("edit makes a new version with history", async () => {
  await cov.click(entry("Альфа").getByRole("button", { name: "Изменить" }));
  await modal().getByLabel("Что запомнить").fill("Отчёты для компании Альфа я делаю в Google Sheets");
  await cov.click(modal().getByRole("button", { name: "Сохранить" }));
  await expect(toast("Новая версия сохранена")).toBeVisible();
  await expect(entry("Google Sheets")).toHaveCount(1);
  await expect(entry("в Excel")).toHaveCount(0);

  await cov.click(entry("Google Sheets").getByRole("button", { name: "Изменить" }));
  const history = modal().getByRole("region", { name: "История" });
  await expect(history.locator("li")).toHaveCount(2);
  await expect(history.locator("li").nth(1)).toContainText("в Excel");
  await cov.click(modal().getByRole("button", { name: "Закрыть" }));
});

test("outdated: marked, listed on its tab, made active again", async () => {
  await cov.click(entry("клиент Бета").getByRole("button", { name: "⏳ Устарело" }));
  await expect(toast("Помечено устаревшим")).toBeVisible();
  await expect(entry("клиент Бета")).toHaveCount(0);
  await cov.click(tab("Устаревшие"));
  await expect(entry("клиент Бета").getByText("⏳ устарело")).toBeVisible();
  await cov.click(entry("клиент Бета").getByRole("button", { name: "Сделать активной" }));
  await expect(toast("Снова активна")).toBeVisible();
  await cov.click(tab("Активные"));
  await expect(entry("клиент Бета")).toHaveCount(1);
});

test("a proposal from the chat waits in the review queue and is confirmed there", async () => {
  await openChat();
  await cov.click(page.locator("button:visible", { hasText: "+ Новый чат" }).first());
  await ask("Предложи в память: бухгалтер компании Гамма приходит по средам");
  await openMemory();
  await expect(entry("бухгалтер компании Гамма")).toHaveCount(0);
  await cov.click(tab("На проверке"));
  const pending = entry("бухгалтер компании Гамма");
  await expect(pending.getByText("❓ на проверке")).toBeVisible();
  await cov.click(pending.getByRole("button", { name: "Подтвердить" }));
  await expect(toast("Подтверждено")).toBeVisible();
  await expect(page.getByText("Нет записей на проверке")).toBeVisible();
  await cov.click(tab("Активные"));
  await expect(entry("бухгалтер компании Гамма").getByText("✅ факт")).toBeVisible();
});

test("\"forget\" in the chat lists candidates; nothing goes until a button is pressed", async () => {
  await openChat();
  await cov.click(page.locator("button:visible", { hasText: "+ Новый чат" }).first());
  await ask("Забудь про бухгалтера Гамма");
  const card = assistant().last().locator(".memory-card");
  await expect(card.getByText("Забыть эти записи?")).toBeVisible();
  // still an active fact: the card reads it from memory, nothing was deleted by the command
  await expect(card.getByText(/бухгалтер компании Гамма/)).toBeVisible();
  await expect(card.getByText("✅ факт")).toBeVisible();
  await cov.click(card.getByRole("button", { name: "Удалить" }));
  await expect(toast("Удалено")).toBeVisible();
  await expect(assistant().last().getByText(/уже нет в памяти/)).toBeVisible();
  await openMemory();
  await expect(entry("бухгалтер компании Гамма")).toHaveCount(0);
});

test("\"that's outdated\" in the chat marks the entry the reply used", async () => {
  await openChat();
  await cov.click(page.locator("button:visible", { hasText: "+ Новый чат" }).first());
  await ask("Как я делаю отчёты для Альфы?");
  await ask("Это устарело");
  const card = assistant().last().locator(".memory-card");
  await expect(card.getByText("Пометить эти записи устаревшими?")).toBeVisible();
  await cov.click(card.getByRole("button", { name: "⏳ Устарело" }));
  await expect(card.getByText("Помечено устаревшим")).toBeVisible();
  await openMemory();
  await expect(entry("Google Sheets")).toHaveCount(0);
  await cov.click(tab("Устаревшие"));
  await expect(entry("Google Sheets")).toHaveCount(1);
});

test("delete, then delete forever", async () => {
  await cov.click(entry("Google Sheets").getByRole("button", { name: "Удалить" }));
  await cov.click(modal().getByRole("button", { name: "Удалить" }));
  await expect(toast("Удалено")).toBeVisible();
  await cov.click(tab("Удалённые"));
  await expect(entries().first()).toContainText("[удалено]");
  const count = await entries().count();
  await cov.click(entries().first().getByRole("button", { name: "Удалить навсегда" }));
  await cov.click(modal().getByRole("button", { name: "Удалить навсегда" }));
  await expect(toast("Удалено навсегда")).toBeVisible();
  await expect.poll(() => entries().count()).toBeLessThan(count);
  await cov.click(tab("Активные"));
});

test("export JSON and Markdown download files", async () => {
  for (const [button, suffix] of [["Экспорт JSON", "json"], ["Экспорт Markdown", "md"]] as const) {
    const download = page.waitForEvent("download");
    await cov.click(page.getByRole("button", { name: button }));
    expect((await download).suggestedFilename()).toBe(`jarvis-memory.${suffix}`);
  }
  await expect(toast("Файл экспорта скачан")).toBeVisible();
});

test("the dashboard widget counts active entries", async () => {
  await cov.click(nav("Главная"));
  const widget = page.locator(".card").filter({ has: page.getByRole("heading", { name: "Память" }) });
  await expect(widget.locator("dd").first()).toHaveText("1");
  await cov.click(widget.getByRole("link", { name: "Все →" }));
  await expect(heading()).toHaveText("Память");
});

async function openBackup() {
  await cov.click(nav("Настройки"));
  await cov.click(page.getByRole("link", { name: "Резервные копии →" }));
  await expect(heading()).toHaveText("Резервные копии");
}

test("backup: no copies until the password is set; the password is write-only", async () => {
  await openBackup();
  await expect(page.getByText(/Пароль не задан/)).toBeVisible();
  await expect(page.getByRole("button", { name: "Создать копию сейчас" })).toBeDisabled();
  await page.getByLabel("Новый пароль").fill(BACKUP_PASSWORD);
  await page.getByLabel("Повторите пароль").fill("another-password-x");
  await expect(page.getByText("Пароли не совпадают")).toBeVisible();
  await page.getByLabel("Повторите пароль").fill(BACKUP_PASSWORD);
  await page.getByLabel("PIN").fill(pin);
  await cov.click(page.getByRole("button", { name: "Сохранить пароль" }));
  await expect(toast("Пароль резервных копий сохранён")).toBeVisible();
  await expect(page.getByText(/Пароль задан/)).toBeVisible();
  await expect(page.getByLabel("Новый пароль")).toHaveCount(0);
  await cov.click(page.getByRole("button", { name: "Сменить пароль" }));
  await expect(page.getByLabel("Новый пароль")).toHaveValue("");
  await cov.click(page.getByRole("button", { name: "Отмена" }));
});

test("backup: create, check, restore needs the PIN and can be cancelled", async () => {
  await cov.click(page.getByRole("button", { name: "Создать копию сейчас" }));
  await expect(toast("Копия создана и проверена")).toBeVisible();
  const copy = page.locator(".backup-item").first();
  await expect(copy.getByText("вручную")).toBeVisible();
  await expect(copy.getByText("✅ проверена")).toBeVisible();
  await cov.click(copy.getByRole("button", { name: "Проверить" }));
  await expect(toast("Копия проверена: она цела")).toBeVisible();

  await cov.click(copy.getByRole("button", { name: "Восстановить" }));
  await modal().getByLabel("PIN").fill("000000");
  await cov.click(modal().getByRole("button", { name: "Восстановить при следующем запуске" }));
  await expect(modal().getByRole("alert")).toContainText("Неверный PIN");
  await modal().getByLabel("PIN").fill(pin);
  await cov.click(modal().getByRole("button", { name: "Восстановить при следующем запуске" }));
  await expect(toast("Восстановление подготовлено")).toBeVisible();
  await expect(page.getByText(/выполнится при перезапуске JARVIS/)).toBeVisible();
  await cov.click(page.getByRole("button", { name: "Отменить восстановление" }));
  await expect(toast("Восстановление отменено")).toBeVisible();
  await expect(page.getByText(/выполнится при перезапуске JARVIS/)).toHaveCount(0);
  await cov.click(page.getByRole("link", { name: "← Настройки" }));
  await expect(heading()).toHaveText("Настройки");
  await openBackup();
});

test("layout: touch targets ≥ 44 px and no horizontal scroll on the Backup screen", async () => {
  await expectTargetsAtLeast44px(page);
  await expectNoHorizontalScroll(page);
});

test("layout: touch targets ≥ 44 px and no horizontal scroll on the Memory screen", async () => {
  await openMemory();
  await expectTargetsAtLeast44px(page);
  await expectNoHorizontalScroll(page);
  await cov.click(page.getByRole("button", { name: "+ Добавить в память" }));
  await expectTargetsAtLeast44px(page);
  await cov.click(modal().getByRole("button", { name: "Закрыть" }));
});

test("every visible button, link and select on the Memory screen was exercised", async () => {
  // Navigation and the top bar belong to Phase 1 and are swept by its suite.
  for (const control of await page.locator("nav a, header.topbar button, header.topbar select").all()) cov.used.add(await nameOf(control));
  const missing: string[] = [];
  for (const name of ["Активные", "На проверке", "Устаревшие", "Удалённые"]) {
    await cov.click(tab(name));
    missing.push(...(await cov.unexercised(page)).map((n) => `memory/${name}: ${n}`));
  }
  await openBackup();
  missing.push(...(await cov.unexercised(page)).map((n) => `backup: ${n}`));
  expect(missing).toEqual([]);
});
