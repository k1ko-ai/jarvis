/**
 * L-1 «Обучение» end-to-end (D-54, D-62): 👎 in the chat → «Разобрать сейчас» → a card with its reasons →
 * the banner on the Dashboard → «Принять» (a memory entry and a Journal line) → «Откатить» → the learning
 * limit 0 stops only the analysis. Runs after phase2.spec.ts on the same backend, where every model role
 * (the analysis uses «Быстрая») points to the scripted provider. Desktop and phone 390×844. Synthetic data only.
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
const card = () => page.getByTestId("learning-card");

async function openLearning() {
  await nav("Настройки").click();
  await expect(heading()).toHaveText("Настройки");
  await page.getByTestId("open-learning").click();
  await expect(heading()).toHaveText("Обучение");
}

test.beforeAll(async ({ browser }, info) => {
  page = await newPage(browser, info);
});

test("pairs a device", async ({}, info) => {
  await page.goto(`/#launch=${launchCodes(info)[9]}`);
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

test("two answers rated 👎 in the chat", async () => {
  await nav("AI-чат").click();
  await expect(heading()).toHaveText("AI-чат");
  await page.getByRole("button", { name: "+ Новый чат" }).first().click();
  for (const [index, text] of ["Расскажи про отчёт по продажам", "Расскажи про отчёт по расходам"].entries()) {
    await composer().fill(text);
    // F-43: on a phone the field and «Отправить» stay inside the screen.
    const send = await page.getByRole("button", { name: "Отправить" }).boundingBox();
    expect(send && send.x + send.width).toBeLessThanOrEqual(page.viewportSize()!.width);
    await page.getByRole("button", { name: "Отправить" }).click();
    await expect(assistant()).toHaveCount(index + 1);
    const reply = assistant().nth(index);
    await expect(reply).toContainText("синтетический ответ");
    await reply.getByRole("button", { name: "Плохой ответ" }).click();
    // F-44: 👎 asks what was wrong; nothing is saved until a reason (or «Без причины») is chosen.
    const reasons = reply.getByTestId("feedback-reasons");
    await expect(reasons).toContainText("Что не так?");
    await expect(reply.getByRole("button", { name: "Плохой ответ" })).toHaveAttribute("aria-pressed", "false");
    await reasons.getByRole("button", { name: index === 0 ? "Слишком длинно" : "Без причины" }).click();
    await expect(reasons).toHaveCount(0);
    await expect(reply.getByRole("button", { name: "Плохой ответ" })).toHaveAttribute("aria-pressed", "true");
  }
});

test("Settings → Обучение: «Разобрать сейчас» makes a card; nothing is applied yet", async () => {
  await openLearning();
  await expect(page.getByTestId("learning-empty")).toBeVisible();
  await page.getByRole("button", { name: "Разобрать сейчас" }).click();
  await expect(toast(/новых предложений: 1/)).toBeVisible();
  await expect(card()).toHaveCount(1);
  await expect(card()).toContainText("Отвечать короче");
  await expect(card()).toContainText("ждёт решения");
  await expect(page.getByTestId("learning-last-run")).toContainText("новых предложений: 1");
  await card().getByRole("button", { name: "Почему?" }).click();
  await expect(card().getByTestId("learning-evidence")).toContainText("Оценка 👎");
  await expect(card().getByRole("link", { name: "Открыть разговор →" }).first()).toBeVisible();
  await expectNoHorizontalScroll(page);
  await expectTargetsAtLeast44px(page);
});

test("the Dashboard announces the new card and leads to it", async () => {
  await nav("Главная").click();
  await expect(page.getByTestId("learning-banner")).toContainText("1");
  await page.getByTestId("learning-banner").getByRole("link").click();
  await expect(heading()).toHaveText("Обучение");
});

test("«Принять» writes the rule; the Journal shows what, when and from which signals", async () => {
  await card().getByRole("button", { name: "Принять" }).click();
  await expect(toast("Правило принято и записано в память")).toBeVisible();
  await expect(page.getByTestId("learning-empty")).toBeVisible();
  await page.getByRole("tab", { name: "Принятые и история" }).click();
  await expect(card()).toContainText("принято");
  await nav("Журнал").click();
  await expect(heading()).toHaveText("Журнал");
  const line = page.locator(".feed__item").filter({ hasText: "Правило обучения принято" }).first();
  await expect(line).toContainText("Отвечать короче");
  await expect(line).toContainText(/из \d+ сигнал/);
});

test("«Откатить» takes the rule back and is in the Journal too", async () => {
  await openLearning();
  await page.getByRole("tab", { name: "Принятые и история" }).click();
  await card().getByRole("button", { name: "Откатить" }).click();
  await expect(toast("Правило откачено")).toBeVisible();
  await expect(card()).toContainText("откачено");
  await nav("Журнал").click();
  await expect(page.locator(".feed__item").filter({ hasText: "Правило обучения откачено" }).first()).toContainText("Отвечать короче");
});

test("a learning limit of 0 stops only the analysis; the chat still answers", async () => {
  await openLearning();
  await page.getByTestId("learning-limit").fill("0");
  await page.getByRole("button", { name: "Сохранить" }).click();
  await expect(toast("Сохранено")).toBeVisible();
  await expect(page.getByTestId("learning-limit-reached")).toBeVisible();
  await page.getByRole("button", { name: "Разобрать сейчас" }).click();
  await expect(toast("лимит обучения исчерпан")).toBeVisible();
  await nav("AI-чат").click();
  await page.getByRole("button", { name: "+ Новый чат" }).first().click();
  await composer().fill("Привет после лимита");
  await page.getByRole("button", { name: "Отправить" }).click();
  await expect(assistant().last()).toContainText("синтетический ответ");
  // back to the default for the suites that follow
  await openLearning();
  await page.getByTestId("learning-limit").fill("2");
  await page.getByRole("button", { name: "Сохранить" }).click();
  await expect(toast("Сохранено")).toBeVisible();
});
