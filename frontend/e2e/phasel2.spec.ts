/**
 * L-2 «Профиль» end-to-end (D-66): the questionnaire one question at a time (skip, back, a refused card
 * number that is kept nowhere) → the draft card → «Подтвердить» → a new chat answers with the name from the
 * profile; the form refuses a password with its value and saves the words alone; history and «Вернуть эту
 * версию»; the Journal lines without profile text; «заполни профиль» in the chat opens the questionnaire.
 * Runs after phasel1.spec.ts on the same backend. Desktop and phone 390×844. Synthetic data only.
 */
import { expect, test, type Page } from "@playwright/test";
import { NEW_PIN, PIN, expectNoHorizontalScroll, expectTargetsAtLeast44px, launchCodes, newPage } from "./helpers";

test.describe.configure({ mode: "serial" });

let page: Page;
const heading = () => page.getByRole("heading", { level: 1 });
const nav = (name: string) => page.getByRole("navigation").getByRole("link", { name });
const toast = (text: string | RegExp) => page.getByRole("status").filter({ hasText: text }).first();
const assistant = () => page.locator(".msg--assistant");
const composer = () => page.getByRole("textbox", { name: "Сообщение для JARVIS…" });
const question = () => page.getByTestId("interview-question");
const answer = () => page.getByTestId("interview-answer");

async function openProfile() {
  await nav("Настройки").click();
  await expect(heading()).toHaveText("Настройки");
  await page.getByTestId("open-profile").click();
  await expect(heading()).toHaveText("Профиль");
}

test.beforeAll(async ({ browser }, info) => {
  page = await newPage(browser, info);
});

test("pairs a device", async ({}, info) => {
  await page.goto(`/#launch=${launchCodes(info)[10]}`);
  const setup = page.getByRole("heading", { name: "Задайте PIN" });
  const login = page.getByRole("heading", { name: "Введите PIN" });
  await expect(setup.or(login)).toBeVisible();
  const pins = page.locator("input[type=password]");
  if (await setup.isVisible()) {
    await pins.nth(0).fill(PIN);
    await pins.nth(1).fill(PIN);
    await page.getByRole("button", { name: "Задать PIN" }).click();
  } else {
    await pins.fill(NEW_PIN);
    await page.getByRole("button", { name: "Войти" }).click();
  }
  await expect(heading()).toContainText(/Добр/);
});

test("before the profile is filled in, JARVIS says the name is not in it", async () => {
  await nav("AI-чат").click();
  await page.getByRole("button", { name: "+ Новый чат" }).first().click();
  await composer().fill("Как меня зовут?");
  await page.getByRole("button", { name: "Отправить" }).click();
  await expect(assistant().last()).toContainText("В профиле этого нет");
});

test("the questionnaire: one question at a time, skip, back, a card number is refused and kept nowhere", async () => {
  await openProfile();
  await expect(page.getByTestId("profile-note")).toContainText("только в пространстве Personal");
  await page.getByTestId("profile-interview").click();
  await expect(heading()).toHaveText("Анкета профиля");
  await expect(question()).toContainText("Как вас зовут?");
  await expect(question()).toContainText("Вопрос 1 из 21");
  await answer().fill("Тест-Владелец");
  await page.getByRole("button", { name: "Ответить" }).click();
  await expect(question()).toContainText("Как к вам обращаться");
  await page.getByRole("button", { name: "Пропустить" }).click();
  await expect(question()).toContainText("На каких языках");
  await page.getByRole("button", { name: "Назад" }).click();
  await expect(question()).toContainText("Как к вам обращаться");
  await answer().fill("на ты");
  await page.getByRole("button", { name: "Ответить" }).click();
  await expect(question()).toContainText("На каких языках");
  await answer().fill("оплата картой 4111 1111 1111 1111");
  await page.getByRole("button", { name: "Ответить" }).click();
  await expect(page.getByTestId("interview-refused")).toContainText("похоже на номер карты");
  await expect(question()).toContainText("На каких языках"); // the same question again
  await expect(answer()).toHaveValue("");
  await expect(page.getByTestId("interview-thread")).not.toContainText("4111");
  await expectNoHorizontalScroll(page);
  await expectTargetsAtLeast44px(page);
});

test("«Закончить» shows the draft; «Подтвердить» makes version 1 of both profiles", async () => {
  await page.getByRole("button", { name: "Закончить" }).click();
  const draft = page.getByTestId("interview-draft");
  await expect(draft).toContainText("Тест-Владелец");
  await expect(draft).toContainText("JARVIS не видит черновик");
  await draft.getByRole("button", { name: "Подтвердить" }).click();
  await expect(toast("Профиль подтверждён")).toBeVisible();
  await expect(heading()).toHaveText("Профиль");
  await expect(page.getByTestId("profile-version")).toHaveText("версия 1");
  await page.getByRole("tab", { name: "DREAMS Visa Consulting" }).click();
  await expect(page.getByTestId("profile-version")).toHaveText("версия 1");
  await expect(page.locator("textarea[name=prohibitions]")).toHaveValue("Никаких гарантий визы и обещаний за посольство");
});

test("a new chat answers with the name from the profile", async () => {
  await nav("AI-чат").click();
  await page.getByRole("button", { name: "+ Новый чат" }).first().click();
  await composer().fill("Как меня зовут?");
  await page.getByRole("button", { name: "Отправить" }).click();
  await expect(assistant().last()).toContainText("Вас зовут Тест-Владелец");
});

test("switching the workspace closes the open conversation; nothing is sent to another workspace's chat", async () => {
  // owner's L-2 check: a chat opened in Personal, then another workspace chosen, then «Не найдено» on send
  await expect(composer()).toBeVisible();
  const switcher = page.getByRole("combobox", { name: "Пространство" });
  const client = (await switcher.locator("option", { hasText: "Synthetic Travel LLC" }).first().textContent()) ?? "";
  await switcher.selectOption({ label: client });
  await expect(switcher.locator("option:checked")).toHaveText(client);
  await expect(composer()).toHaveCount(0); // the Personal conversation closed by itself
  await expect(page.locator(".chat-page--open")).toHaveCount(0);
  await switcher.selectOption({ label: "Personal" });
  await expect(switcher.locator("option:checked")).toHaveText("Personal");
  await expect(page.getByText("Не найдено")).toHaveCount(0);
});

test("the form refuses a password with its value; the words alone are saved", async () => {
  await openProfile();
  const priorities = page.locator("textarea[name=priorities]");
  await priorities.fill("пароль: test-not-real-123");
  await page.getByRole("button", { name: "Сохранить" }).click();
  await expect(page.getByTestId("profile-refusal")).toContainText("похоже на пароль или PIN");
  await expect(page.getByTestId("profile-version")).toHaveText("версия 1");
  await priorities.fill("не спрашивай мой пароль");
  await page.getByRole("button", { name: "Сохранить" }).click();
  await expect(toast("Сохранено: версия 2")).toBeVisible();
  await expect(page.getByTestId("profile-version")).toHaveText("версия 2");
});

test("«Вернуть эту версию» adds version 3 with the text of version 1", async () => {
  const history = page.getByTestId("profile-history");
  await expect(history).toContainText("в Настройках");
  await expectNoHorizontalScroll(page); // a version line fits on a phone, its button included
  // the text takes the whole row and «Вернуть эту версию» goes under it, not beside it (owner's iPhone check)
  const line = history.locator("li").filter({ hasText: "версия 1 ·" });
  const row = await line.boundingBox();
  const text = await line.locator(".mini-list__title").boundingBox();
  const button = await line.getByRole("button", { name: "Вернуть эту версию" }).boundingBox();
  expect(row && text && button).toBeTruthy();
  expect(text!.width).toBeGreaterThan(row!.width * 0.8);
  expect(button!.y).toBeGreaterThanOrEqual(text!.y + text!.height - 1);
  await history.locator("li").filter({ hasText: "версия 1 ·" }).getByRole("button", { name: "Вернуть эту версию" }).click();
  await expect(toast("Версия 1 возвращена (новая версия 3)")).toBeVisible();
  await expect(page.getByTestId("profile-version")).toHaveText("версия 3");
  await expect(page.locator("textarea[name=priorities]")).toHaveValue("");
  await expectNoHorizontalScroll(page);
});

test("the Journal shows every step without the profile's text", async () => {
  await nav("Журнал").click();
  await expect(heading()).toHaveText("Журнал");
  const feed = page.locator(".feed");
  await expect(feed.locator(".feed__item").filter({ hasText: "Профиль подтверждён" }).first()).toContainText("из анкеты");
  await expect(feed.locator(".feed__item").filter({ hasText: "Профиль: отказ" }).first()).toContainText("похоже на пароль или PIN, поле «Приоритеты»");
  await expect(feed.locator(".feed__item").filter({ hasText: "Профиль откачен" }).first()).toContainText("к версии 1 (новая версия 3)");
  await expect(feed).not.toContainText("test-not-real-123");
  await expect(feed).not.toContainText("Тест-Владелец");
});

test("«заполни профиль» in the Personal chat opens the questionnaire", async () => {
  await nav("AI-чат").click();
  await page.getByRole("button", { name: "+ Новый чат" }).first().click();
  await composer().fill("заполни профиль");
  await page.getByRole("button", { name: "Отправить" }).click();
  await expect(heading()).toHaveText("Анкета профиля");
});

test("an answer that overflows DREAMS is refused with the size; «Подтвердить» names it on the card and stays usable", async () => {
  test.setTimeout(150_000); // 13 questions skipped one by one and two long forms
  // L2-3 (2026-12-22): the draft took an answer that «Подтвердить» then refused without the size
  await openProfile();
  await page.getByRole("tab", { name: "DREAMS Visa Consulting" }).click();
  const filled: [string, number][] = [
    ["services", 1200], ["stages", 800], ["client_documents", 1000], ["timelines", 600], ["study_prices", 1000],
    ["university_commissions", 1000], ["goals_2027", 800], ["managers", 400], ["client_style", 400],
  ];
  for (const [name, size] of filled) await page.locator(`[name=${name}]`).fill("я".repeat(size));
  await page.getByRole("button", { name: "Сохранить" }).click();
  await expect(page.getByTestId("profile-version")).toHaveText("версия 2");

  await page.getByTestId("profile-interview").click();
  await expect(question()).toContainText("Вопрос 1 из 21");
  for (let n = 2; n <= 14; n++) {
    await page.getByRole("button", { name: "Пропустить" }).click();
    await expect(question()).toContainText(`Вопрос ${n} из 21`);
  }
  await expect(question()).toContainText("Прайс-лист");
  await answer().fill("п".repeat(1000));
  await page.getByRole("button", { name: "Ответить" }).click();
  const refused = page.getByTestId("interview-refused");
  await expect(refused).toContainText("Профиль переполнен: сейчас");
  await expect(refused).toContainText("из 8000, сократите другие поля");
  await expect(refused).not.toContainText("Напишите без этого");
  await expect(question()).toContainText("Прайс-лист"); // not taken into the draft
  await answer().fill("п".repeat(500));
  await page.getByRole("button", { name: "Ответить" }).click();
  await expect(question()).toContainText("Учёба за рубежом");

  // meanwhile the form grows DREAMS, so the draft no longer fits
  await page.getByRole("link", { name: "← Профиль" }).click();
  await page.getByRole("tab", { name: "DREAMS Visa Consulting" }).click();
  await page.locator("[name=countries]").fill("к".repeat(300));
  await page.getByRole("button", { name: "Сохранить" }).click();
  await expect(page.getByTestId("profile-version")).toHaveText("версия 3");
  const used = filled.reduce((sum, [, size]) => sum + size, 0) + 300 + 500 + "Никаких гарантий визы и обещаний за посольство".length;

  await page.getByTestId("profile-interview").click();
  await page.getByRole("button", { name: "Закончить" }).click();
  const draft = page.getByTestId("interview-draft");
  await expect(page.getByTestId("interview-used-dreams")).toHaveText(`использовано ${used} из 8000 знаков`);
  const error = page.getByTestId("interview-confirm-error");
  await draft.getByRole("button", { name: "Подтвердить" }).click();
  await expect(error).toHaveText(`DREAMS Visa Consulting: Профиль переполнен: сейчас ${used} из 8000, сократите другие поля`);
  await draft.getByRole("button", { name: "Подтвердить" }).click(); // still reachable and pressable
  await expect(error).toBeVisible();
  await expect(heading()).toHaveText("Анкета профиля");
  await expectNoHorizontalScroll(page);
  await draft.getByRole("button", { name: "Отменить" }).click();
  await expect(heading()).toHaveText("Профиль");
  await expect(page.getByTestId("profile-version")).toHaveText(/версия \d/);
});
