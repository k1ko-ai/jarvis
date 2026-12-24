/**
 * Phase 1 end-to-end suite. Runs twice: desktop 1280×800 and phone 390×844
 * (acceptance criteria 8 and 11), each against its own backend and database.
 * Synthetic data only (CG-1).
 */
import { expect, test, type Page } from "@playwright/test";
import {
  Coverage, NEW_PIN, PIN, expectNoHorizontalScroll, expectTargetsAtLeast44px, launchCodes, localDateTime, newPage, skipVoiceControls,
} from "./helpers";

test.describe.configure({ mode: "serial" });

let page: Page;
const cov = new Coverage();
const nav = (name: string) => page.getByRole("navigation").getByRole("link", { name });
const heading = () => page.getByRole("heading", { level: 1 });
const toast = (text: string | RegExp) => page.getByRole("status").filter({ hasText: text }).first();
const modal = () => page.getByRole("dialog");

async function go(section: "Главная" | "AI-чат" | "CRM" | "Задачи" | "Проекты" | "Журнал" | "Настройки", title: string | RegExp) {
  await cov.click(nav(section));
  await expect(heading()).toHaveText(title);
}

test.beforeAll(async ({ browser }, info) => {
  page = await newPage(browser, info);
});

test("unpaired browser is asked for a launch link", async () => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Подключите это устройство" })).toBeVisible();
});

test("an invalid launch link is rejected", async () => {
  await page.goto("/#launch=not-a-real-code-123456");
  await expect(page.getByText("Ссылка запуска недействительна")).toBeVisible();
});

test("pairs with the launch link and requires a PIN", async ({}, info) => {
  await page.goto(`/#launch=${launchCodes(info)[0]}`);
  await expect(page.getByRole("heading", { name: "Задайте PIN" })).toBeVisible();
  expect(page.url()).not.toContain("launch=");

  const pins = page.locator("input[type=password]");
  await pins.nth(0).fill(PIN);
  await pins.nth(1).fill("000000");
  await cov.click(page.getByRole("button", { name: "Задать PIN" }));
  await expect(page.getByText("PIN не совпадают")).toBeVisible();

  await pins.nth(1).fill(PIN);
  await cov.click(page.getByRole("button", { name: "Задать PIN" }));
  await expect(heading()).toContainText(/Добр/);
  await expect(page.getByRole("status").filter({ hasText: "В сети" })).toBeVisible();
});

test("a reload keeps the device but asks for the PIN again", async () => {
  await page.reload();
  await expect(page.getByRole("heading", { name: "Введите PIN" })).toBeVisible();
  await page.locator("input[type=password]").fill("111111");
  await cov.click(page.getByRole("button", { name: "Войти" }));
  await expect(page.getByText("Неверный PIN")).toBeVisible();
  await page.locator("input[type=password]").fill(PIN);
  await cov.click(page.getByRole("button", { name: "Войти" }));
  await expect(heading()).toContainText(/Добр/);
});

test("only the Phase 1–3 sections are shown and each opens", async () => {
  const links = page.getByRole("navigation").getByRole("link");
  await expect(links).toHaveText([/Главная/, /AI-чат/, /CRM/, /Задачи/, /Проекты/, /Память/, /Журнал/, /Настройки/]);
  await go("AI-чат", "AI-чат");
  await go("CRM", "CRM"); // CRM-1 (D-74): right after «AI-чат»
  await go("Задачи", "Задачи");
  await go("Проекты", "Проекты");
  await go("Память", "Память");
  await go("Журнал", "Журнал");
  await go("Настройки", "Настройки");
  await go("Главная", /Добр/);
  await expect(page.getByRole("button", { name: "Экстренная остановка" })).toBeVisible();
  await expect(page.getByRole("combobox", { name: "Пространство" })).toHaveValue(/.+/);
});

test("creates a company workspace from the switcher and switches back", async () => {
  await cov.click(page.getByRole("button", { name: "Новое пространство" }));
  await modal().getByLabel("Название").fill("Synthetic Travel LLC");
  await modal().getByLabel(/персональные данные/).check();
  await cov.click(modal().getByRole("button", { name: "Создать" }));
  const switcher = page.getByRole("combobox", { name: "Пространство" });
  await expect(switcher.locator("option:checked")).toHaveText("Synthetic Travel LLC");
  await cov.click(page.getByRole("button", { name: "Закрыть" }).first()); // close the toast
  await cov.select(switcher, { label: "Personal" });
  await expect(switcher.locator("option:checked")).toHaveText("Personal");
});

test("projects: create, edit and open its tasks", async () => {
  await go("Проекты", "Проекты");
  await expect(page.getByText("Проектов пока нет")).toBeVisible();
  await cov.click(page.getByRole("button", { name: "+ Новый проект" }));
  await modal().getByLabel("Название").fill("Website relaunch");
  await modal().getByLabel("Описание").fill("Synthetic project");
  await cov.click(modal().getByRole("button", { name: "Создать" }));
  await expect(page.getByRole("heading", { name: "Website relaunch" })).toBeVisible();

  await cov.click(page.getByRole("button", { name: "Изменить" }));
  await cov.select(modal().getByLabel("Статус"), "paused");
  await cov.click(modal().getByRole("button", { name: "Сохранить" }));
  await expect(page.locator(".project .tag")).toHaveText("На паузе");

  await cov.click(page.locator(".project").getByRole("link", { name: "Задачи", exact: true }));
  await expect(heading()).toHaveText("Задачи");
  await expect(page.getByRole("button", { name: "Website relaunch ×" })).toBeVisible();
  await cov.click(page.getByRole("button", { name: "Website relaunch ×" }));
  await expect(page.getByRole("button", { name: "Website relaunch ×" })).toHaveCount(0);
});

test("tasks: create, filter by view, change status, edit and delete", async () => {
  await go("Задачи", "Задачи");
  await expect(page.getByText("Задач пока нет")).toBeVisible();

  const create = async (title: string, fields: { priority?: string; deadline?: string; project?: boolean } = {}) => {
    await cov.click(page.getByRole("button", { name: "+ Новая задача" }));
    await modal().getByLabel("Название").fill(title);
    if (fields.priority) await cov.select(modal().getByLabel("Приоритет"), fields.priority);
    if (fields.deadline) await modal().getByLabel("Срок").fill(fields.deadline);
    if (fields.project) await cov.select(modal().getByLabel("Проект"), { label: "Website relaunch" });
    await cov.click(modal().getByRole("button", { name: "Создать" }));
    await expect(modal()).toHaveCount(0);
    await expect(page.locator(".task__title", { hasText: title })).toBeVisible();
  };
  await create("Позвонить в банк", { priority: "urgent", deadline: localDateTime(-1) });
  await create("Подготовить отчёт", { deadline: localDateTime(3), project: true });
  await create("Купить билеты");

  const row = (title: string) => page.locator(".task", { has: page.locator(".task__title", { hasText: title }) });
  const titles = () => page.locator(".task__title");
  const chip = (name: string) => page.getByRole("tab", { name, exact: true });

  await cov.click(chip("Просрочено"));
  await expect(titles()).toHaveText(["Позвонить в банк"]);
  await cov.click(chip("Сегодня"));
  await expect(titles()).toHaveText(["Позвонить в банк"]);
  await cov.click(chip("Скоро"));
  await expect(titles()).toHaveText(["Подготовить отчёт"]);
  await cov.click(chip("Ожидают"));
  await expect(page.getByText("Задач пока нет")).toBeVisible();
  await cov.click(chip("Заблокированы"));
  await expect(page.getByText("Задач пока нет")).toBeVisible();
  await cov.click(chip("Все"));
  await expect(titles()).toHaveCount(3);

  // Inbox → Planned without a deadline is refused by the server and shown as a toast.
  await cov.select(row("Купить билеты").getByLabel("Перевести в…"), "planned");
  await expect(toast("Такая смена статуса недопустима")).toBeVisible();
  await expect(row("Купить билеты").locator(".tag").first()).toHaveText("Входящие");

  await cov.select(row("Подготовить отчёт").getByLabel("Перевести в…"), "in_progress");
  await expect(row("Подготовить отчёт").locator(".tag").first()).toHaveText("В работе");
  await cov.select(row("Подготовить отчёт").getByLabel("Перевести в…"), "waiting");
  await cov.click(chip("Ожидают"));
  await expect(titles()).toHaveText(["Подготовить отчёт"]);
  await cov.click(chip("Все"));

  await cov.select(row("Купить билеты").getByLabel("Перевести в…"), "completed");
  await expect(row("Купить билеты").locator(".tag").first()).toHaveText("Выполнена");
  await expect(row("Купить билеты").getByLabel("Перевести в…")).toHaveCount(0); // terminal

  await cov.click(row("Позвонить в банк").getByRole("button", { name: "Изменить" }));
  await modal().getByLabel("Название").fill("Позвонить в банк (синтетика)");
  await cov.click(modal().getByRole("button", { name: "Сохранить" }));
  await expect(page.locator(".task__title", { hasText: "(синтетика)" })).toBeVisible();

  await cov.click(row("Купить билеты").getByRole("button", { name: "Удалить" }));
  await cov.click(modal().getByRole("button", { name: "Отмена" }));
  await expect(titles()).toHaveCount(3);
  await cov.click(row("Купить билеты").getByRole("button", { name: "Удалить" }));
  await cov.click(modal().getByRole("button", { name: "Удалить" }));
  await expect(titles()).toHaveCount(2);
});

test("dashboard shows real today, overdue, upcoming and project data", async () => {
  await go("Главная", /Добр/);
  const card = (title: string) => page.locator(".card", { has: page.getByRole("heading", { name: title }) });
  await expect(card("Приоритеты на сегодня")).toContainText("Позвонить в банк");
  await expect(card("Просрочено")).toContainText("Позвонить в банк");
  await expect(card("Ближайшие сроки")).toContainText("Подготовить отчёт");
  await expect(card("Активные проекты")).toContainText("Пока пусто"); // the project is paused
  await expect(card("Последние события")).toContainText("Статус задачи изменён");

  await cov.click(card("Просрочено").getByRole("link", { name: "Все →" }));
  await expect(page.getByRole("tab", { name: "Просрочено" })).toHaveAttribute("aria-selected", "true");
  for (const title of ["Приоритеты на сегодня", "Ближайшие сроки", "Последние события", "Активные проекты"]) {
    await go("Главная", /Добр/);
    await cov.click(card(title).getByRole("link", { name: "Все →" }));
    await expect(heading()).not.toHaveText(/Добр/);
  }
});

test("Emergency Stop works end to end and resume needs the PIN", async () => {
  await go("Главная", /Добр/);
  await cov.click(page.getByRole("button", { name: "Экстренная остановка" }));
  await expect(page.getByRole("alert").filter({ hasText: "Экстренная остановка включена" })).toBeVisible();
  await expect(page.locator(".status--stopped")).toBeVisible();

  await cov.click(page.getByRole("button", { name: "Возобновить" }));
  await modal().getByLabel("PIN").fill("000000");
  await cov.click(modal().getByRole("button", { name: "Возобновить" }));
  await expect(modal().getByText("Неверный PIN")).toBeVisible();
  await expect(page.locator(".banner--danger")).toBeVisible();

  await modal().getByLabel("PIN").fill(PIN);
  await cov.click(modal().getByRole("button", { name: "Возобновить" }));
  await expect(page.locator(".banner--danger")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Экстренная остановка" })).toBeVisible();
});

test("settings: general settings save, PIN change, audit verify, lock and unlock", async () => {
  await go("Настройки", "Настройки");
  await page.getByLabel("Ваше имя").fill("Тест");
  await cov.select(page.getByLabel("Часовой пояс"), "Asia/Tashkent");
  await page.getByLabel("Автоблокировка (минут)").fill("20");
  await cov.click(page.getByRole("region", { name: "Общие" }).getByRole("button", { name: "Сохранить" }));
  await expect(toast("Сохранено")).toBeVisible();

  await page.getByLabel("Текущий PIN").fill(PIN);
  await page.getByLabel("Новый PIN").fill(NEW_PIN);
  await cov.click(page.getByRole("button", { name: "Сменить PIN" }));
  await expect(toast("PIN изменён")).toBeVisible();

  await cov.click(page.getByRole("button", { name: "Проверить журнал аудита" }));
  await expect(page.getByText(/Журнал цел: проверено записей — \d+/)).toBeVisible();

  // Both lock buttons (top bar icon and Settings) lock the session.
  for (const lockButton of [page.locator("main").getByRole("button", { name: "Заблокировать" }), page.locator("header").getByRole("button", { name: "Заблокировать" })]) {
    await cov.click(lockButton);
    await expect(page.getByRole("heading", { name: "JARVIS заблокирован" })).toBeVisible();
    await page.locator("input[type=password]").fill(PIN);
    await cov.click(page.getByRole("button", { name: "Разблокировать" }));
    await expect(page.getByText("Неверный PIN")).toBeVisible();
    await page.locator("input[type=password]").fill(NEW_PIN);
    await cov.click(page.getByRole("button", { name: "Разблокировать" }));
    await expect(heading()).toHaveText("Настройки");
  }
  await expect(page.getByLabel("Ваше имя")).toHaveValue("Тест");
  await go("Главная", /Добр.*, Тест/);
});

test("settings: Emergency Stop button in Security works too", async () => {
  await go("Настройки", "Настройки");
  await cov.click(page.locator("main").getByRole("button", { name: "Экстренная остановка" }));
  await expect(page.locator(".banner--danger")).toBeVisible();
  await cov.click(page.locator("main").getByRole("button", { name: "Возобновить" }));
  await modal().getByLabel("PIN").fill(NEW_PIN);
  await cov.click(modal().getByRole("button", { name: "Возобновить" }));
  await expect(page.locator(".banner--danger")).toHaveCount(0);
});

test("settings: workspaces can be edited, archived and restored", async () => {
  const section = page.locator("section", { has: page.getByRole("heading", { name: "Пространства" }) });
  const item = section.locator(".device", { hasText: "Synthetic Travel LLC" });
  await cov.click(item.getByRole("button", { name: "Изменить" }));
  await modal().getByLabel("Название").fill("Synthetic Travel LLC 2");
  await cov.click(modal().getByRole("button", { name: "Сохранить" }));
  const renamed = section.locator(".device", { hasText: "Synthetic Travel LLC 2" });
  await expect(renamed).toContainText("CG-1");
  await cov.click(renamed.getByRole("button", { name: "В архив" }));
  await expect(renamed).toContainText("В архиве");
  await expect(page.getByRole("combobox", { name: "Пространство" }).locator("option")).toHaveText(["Personal"]);
  await cov.click(renamed.getByRole("button", { name: "Восстановить" }));
  await expect(page.getByRole("combobox", { name: "Пространство" }).locator("option")).toHaveCount(2);
  await cov.click(section.getByRole("button", { name: "+ Новое пространство" }));
  await modal().getByLabel("Название").fill("Synthetic Brand");
  await cov.select(modal().getByLabel("Тип"), "brand");
  await cov.click(modal().getByRole("button", { name: "Создать" }));
  await expect(section.locator(".device", { hasText: "Synthetic Brand" })).toContainText("Бренд");
});

test("devices: a second device is renamed, then revoked and signed out in real time", async ({ browser }, info) => {
  const phone = await newPage(browser, info);
  await phone.goto(`/#launch=${launchCodes(info)[1]}`);
  await expect(phone.getByRole("heading", { name: "Введите PIN" })).toBeVisible();
  await phone.locator("input[type=password]").fill(NEW_PIN);
  await phone.getByRole("button", { name: "Войти" }).click();
  await expect(phone.getByRole("heading", { level: 1 })).toContainText(/Добр/);

  await go("Журнал", "Журнал");
  await go("Настройки", "Настройки");
  const devices = page.locator("section", { has: page.getByRole("heading", { name: "Устройства" }) });
  await expect(devices.locator(".device")).toHaveCount(2);
  const other = devices.locator(".device").filter({ hasNotText: "это устройство" });
  await cov.click(other.getByRole("button", { name: "Переименовать" }));
  await modal().getByLabel("Название").fill("Телефон");
  await cov.click(modal().getByRole("button", { name: "Сохранить" }));
  await expect(devices.locator(".device", { hasText: "Телефон" })).toBeVisible();

  const started = Date.now();
  await cov.click(devices.locator(".device", { hasText: "Телефон" }).getByRole("button", { name: "Отозвать" }));
  await cov.click(modal().getByRole("button", { name: "Отозвать" }));
  await expect(phone.getByRole("heading", { name: "Подключите это устройство" })).toBeVisible();
  expect(Date.now() - started).toBeLessThan(5000);
  await expect(phone.getByText("Устройство отозвано")).toBeVisible();
  await expect(devices.locator(".device", { hasText: "Телефон" })).toContainText("Отозвано");
  await phone.context().close();

  // Phase 3M: "Add device" asks for the PIN first (the full pairing flow is in phase3m.spec.ts).
  await cov.click(devices.getByRole("button", { name: "+ Добавить устройство" }));
  await expect(modal().getByRole("button", { name: "Получить код" })).toBeDisabled();
  await cov.click(modal().getByRole("button", { name: "Закрыть" }));
});

test("activity lists audit events", async () => {
  await go("Журнал", "Журнал");
  const feed = page.locator(".feed");
  for (const text of ["Устройство отозвано", "Экстренная остановка включена", "Экстренная остановка выключена", "Настройки изменены", "PIN изменён", "Устройство подключено"]) {
    await expect(feed).toContainText(text);
  }
  await expect(page.locator(".feed__item--deny").first()).toBeVisible();
});

test("language switch changes the interface", async () => {
  await go("Настройки", "Настройки");
  await cov.select(page.getByLabel("Язык"), "en");
  await cov.click(page.getByRole("region", { name: "Общие" }).getByRole("button", { name: "Сохранить" }));
  await expect(page.getByRole("navigation").getByRole("link", { name: "Tasks" })).toBeVisible();
  await expect(heading()).toHaveText("Settings");
  await page.getByRole("region", { name: "General" }).getByLabel("Language").selectOption("uz");
  await page.getByRole("region", { name: "General" }).getByRole("button", { name: "Save" }).click();
  await expect(page.getByRole("navigation").getByRole("link", { name: "Vazifalar" })).toBeVisible();
  await page.getByRole("region", { name: "Umumiy" }).getByLabel("Til").selectOption("ru");
  await page.getByRole("region", { name: "Umumiy" }).getByRole("button", { name: "Saqlash" }).click();
  await expect(heading()).toHaveText("Настройки");
});

test("Phase 2 entry points open AI providers (no provider yet)", async () => {
  await go("Главная", /Добр/);
  await cov.click(page.getByRole("link", { name: "Настроить AI-провайдеров →" }));
  await expect(heading()).toHaveText("AI-провайдеры");
  await go("Настройки", "Настройки");
  await cov.click(page.getByRole("link", { name: "AI-провайдеры →" }));
  await expect(heading()).toHaveText("AI-провайдеры");
  // Phase 3: backups have their own screen under Settings
  await go("Настройки", "Настройки");
  await cov.click(page.getByRole("link", { name: "Резервные копии →" }));
  await expect(heading()).toHaveText("Резервные копии");
  // D-52: the map of JARVIS has its own screen under Settings (checked in phasemap.spec.ts)
  await go("Настройки", "Настройки");
  await cov.click(page.getByRole("link", { name: "Открыть карту →" }));
  await expect(heading()).toHaveText("Карта JARVIS");
  // L-1: learning has its own screen under Settings (checked in phasel1.spec.ts)
  await go("Настройки", "Настройки");
  await cov.click(page.getByRole("link", { name: "Открыть обучение →" }));
  await expect(heading()).toHaveText("Обучение");
  // L-2: the profile has its own screen under Settings (checked in phasel2.spec.ts)
  await go("Настройки", "Настройки");
  await cov.click(page.getByRole("link", { name: "Открыть профиль →" }));
  await expect(heading()).toHaveText("Профиль");
});

test("Settings: offline mode asks for the PIN; «Выйти и стереть данные» asks first", async () => {
  // Phase 3M part 2. Turning it on for real is covered in phase3m.spec.ts.
  await go("Настройки", "Настройки");
  const section = page.locator("section", { has: page.getByRole("heading", { name: "Офлайн-режим на этом устройстве" }) });
  await expect(section.getByRole("button", { name: "Включить" })).toBeDisabled();
  await section.getByLabel("PIN, чтобы включить").fill("000000");
  await cov.click(section.getByRole("button", { name: "Включить" }));
  await expect(section.getByText("Неверный PIN")).toBeVisible();
  await expect(section.getByText("Выключен")).toBeVisible();
  await cov.click(section.getByRole("button", { name: "Выйти и стереть данные" }));
  await expect(modal().getByText("Стереть все данные JARVIS на этом устройстве")).toBeVisible();
  await cov.click(modal().getByRole("button", { name: "Отмена" }));
  await expect(modal()).toHaveCount(0);
});

test("layout: touch targets ≥ 44 px and no horizontal scroll on every screen", async () => {
  for (const [section, title] of [["Главная", /Добр/], ["Задачи", "Задачи"], ["Проекты", "Проекты"], ["Журнал", "Журнал"], ["Настройки", "Настройки"]] as const) {
    await go(section, title);
    await expectTargetsAtLeast44px(page);
    await expectNoHorizontalScroll(page);
  }
});

test("every visible button, link and select was exercised", async () => {
  const missing: string[] = [];
  for (const [section, title] of [["Главная", /Добр/], ["Задачи", "Задачи"], ["Проекты", "Проекты"], ["Журнал", "Журнал"], ["Настройки", "Настройки"]] as const) {
    await go(section, title);
    skipVoiceControls(cov);
    missing.push(...(await cov.unexercised(page)).map((name) => `${section}: ${name}`));
  }
  expect(missing).toEqual([]);
});

test("deleting the paused project is blocked while it has tasks, then works", async () => {
  await go("Проекты", "Проекты");
  await cov.click(page.getByRole("button", { name: "Удалить" }));
  await cov.click(modal().getByRole("button", { name: "Удалить" }));
  await expect(toast("Конфликт")).toBeVisible();
  await go("Задачи", "Задачи");
  const row = page.locator(".task", { hasText: "Подготовить отчёт" });
  await cov.click(row.getByRole("button", { name: "Удалить" }));
  await cov.click(modal().getByRole("button", { name: "Удалить" }));
  await go("Проекты", "Проекты");
  await cov.click(page.getByRole("button", { name: "Удалить" }));
  await cov.click(modal().getByRole("button", { name: "Удалить" }));
  await expect(page.getByText("Проектов пока нет")).toBeVisible();
});

test("revoking this device signs it out", async () => {
  await go("Настройки", "Настройки");
  const devices = page.locator("section", { has: page.getByRole("heading", { name: "Устройства" }) });
  await cov.click(devices.locator(".device", { hasText: "это устройство" }).getByRole("button", { name: "Отозвать" }));
  await expect(modal()).toContainText("Вы выйдете из системы");
  await cov.click(modal().getByRole("button", { name: "Отозвать" }));
  await expect(page.getByRole("heading", { name: "Подключите это устройство" })).toBeVisible();
  await page.reload();
  await expect(page.getByRole("heading", { name: "Подключите это устройство" })).toBeVisible();
});
