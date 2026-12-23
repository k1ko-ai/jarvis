/**
 * Phase 3V-3 end-to-end: «Разговор», a live voice conversation (D-32). The test backend plays a
 * scripted conversation instead of OpenAI Realtime (e2e/server.py), so no network and no real
 * keys; Chromium's fake microphone supplies the audio. Runs after phase2.spec.ts on the same
 * backend, so an OpenAI provider with a key already exists. Desktop and phone 390×844.
 * Synthetic data only (CG-1).
 */
import { expect, test, type Page } from "@playwright/test";
import { NEW_PIN, PIN, expectNoHorizontalScroll, expectTargetsAtLeast44px, launchCodes, newPage } from "./helpers";

test.describe.configure({ mode: "serial" });

let page: Page;
const heading = () => page.getByRole("heading", { level: 1 });
const nav = (name: string) => page.getByRole("navigation").getByRole("link", { name });
const section = () => page.getByTestId("talk-section");
const talk = () => page.getByTestId("talk-button");
const panel = () => page.getByTestId("talk-panel");
const log = () => page.getByTestId("talk-log");
const switcher = () => page.getByRole("combobox", { name: "Пространство" });

async function openChat(): Promise<void> {
  await nav("Чат").click();
  await expect(heading()).toHaveText("AI-чат");
}

test.beforeAll(async ({ browser }, info) => {
  page = await newPage(browser, info);
});

test("pairs a device", async ({}, info) => {
  await page.goto(`/#launch=${launchCodes(info)[7]}`);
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

test("Settings → Разговор: model, voice, limit and the memory switch with its warning", async () => {
  await nav("Настройки").click();
  await expect(heading()).toHaveText("Настройки");
  await expect(section().getByTestId("talk-ready")).toHaveText("Ключ OpenAI: задан");
  await expect(section().getByTestId("talk-model")).toHaveValue("gpt-realtime-2.1-mini");
  await expect(section().getByTestId("talk-limit")).toHaveValue("10");
  // D4: memory search is off by default; turning it on warns that what is found goes to OpenAI.
  await expect(section().getByTestId("talk-memory")).not.toBeChecked();
  await expect(section().getByTestId("talk-memory-warning")).toHaveCount(0);
  await section().getByTestId("talk-memory").check();
  await expect(section().getByTestId("talk-memory-warning")).toHaveText("Внимание: найденное в памяти будет отправлено в OpenAI.");
  await section().getByTestId("talk-memory").uncheck();

  await section().getByTestId("talk-model").selectOption("gpt-realtime-2.1");
  await section().getByTestId("talk-voice").selectOption("cedar");
  await section().getByTestId("talk-limit").fill("12");
  await section().getByRole("button", { name: "Сохранить" }).click();
  await expect(page.getByText("Сохранено").first()).toBeVisible();
  await openChat(); // away and back: what was saved comes back from the laptop
  await nav("Настройки").click();
  await expect(heading()).toHaveText("Настройки");
  await expect(section().getByTestId("talk-model")).toHaveValue("gpt-realtime-2.1");
  await expect(section().getByTestId("talk-voice")).toHaveValue("cedar");
  await expect(section().getByTestId("talk-limit")).toHaveValue("12");
  // Back to the defaults the owner chose (D1), so the rest of the suite talks to mini.
  await section().getByTestId("talk-model").selectOption("gpt-realtime-2.1-mini");
  await section().getByTestId("talk-voice").selectOption("marin");
  await section().getByTestId("talk-limit").fill("10");
  await section().getByRole("button", { name: "Сохранить" }).click();
  await expect(section().getByRole("button", { name: "Сохранить" })).toBeDisabled();
  await expect(section().getByTestId("talk-usage")).toContainText("разговор 0.0 мин");
  await expectTargetsAtLeast44px(page);
  await expectNoHorizontalScroll(page);
});

test("a conversation: both sides are shown, a task needs the on-screen button, the text stays in chat", async () => {
  await openChat();
  await page.getByRole("button", { name: "+ Новый чат" }).first().click();
  await expect(talk()).toBeEnabled();
  await expect(talk()).toHaveAttribute("title", "Разговор");
  await talk().click();
  await expect(panel()).toBeVisible();

  await expect(log()).toContainText("Вы: Привет, Jarvis");
  await expect(log()).toContainText("Jarvis: Здравствуйте! Чем помочь?");
  // The model asked to create a task: nothing is created until the owner presses the button.
  const confirm = page.getByTestId("talk-confirm");
  await expect(confirm).toContainText("Создать задачу «Позвонить в банк»?"); // F-26: no «Синтетика» label
  await expect(confirm).toContainText("Голосом подтвердить нельзя — только кнопкой.");
  await expectTargetsAtLeast44px(page);
  await expectNoHorizontalScroll(page);
  await confirm.getByRole("button", { name: "Подтвердить" }).click();
  await expect(confirm).toHaveCount(0);
  await expect(page.getByTestId("talk-notice")).toHaveText("Задача создана");
  await expect(log()).toContainText("Jarvis: Готово, задача создана.");
  await expect(page.getByTestId("talk-cost")).toContainText("из $10.00");

  await page.getByTestId("talk-end").click();
  await expect(page.getByTestId("talk-status")).toHaveText(/Разговор закончен/);
  await page.getByTestId("talk-close").click();
  await expect(panel()).toHaveCount(0);
  await expect(page).toHaveURL(/c=/); // the conversation's text is opened in the chat
  await expect(page.getByText("Здравствуйте! Чем помочь?")).toBeVisible();
  await expect(page.getByText("Готово, задача создана.")).toBeVisible();

  await nav("Задачи").click();
  await expect(heading()).toHaveText("Задачи");
  await expect(page.getByText("Позвонить в банк").first()).toBeVisible();

});

test("off in a client space (CG-1)", async () => {
  await openChat();
  const client = switcher().locator("option", { hasText: "Synthetic Travel LLC" });
  await switcher().selectOption({ label: (await client.textContent()) ?? "" });
  await page.getByRole("button", { name: "+ Новый чат" }).first().click();
  await expect(talk()).toBeDisabled(); // grey (aria-disabled), but a press says why (F-31)
  await expect(talk()).toHaveAttribute("title", "Голос выключен в клиентском пространстве (CG-1)");
  await talk().click({ force: true });
  await expect(page.getByText("Голос выключен в клиентском пространстве (CG-1)").first()).toBeVisible();
  await expect(page.getByTestId("talk-panel")).toHaveCount(0);
  await switcher().selectOption({ label: "Personal" });
  // L-2: the client conversation closes on the switch; a Personal conversation has the voice again
  await page.getByRole("button", { name: "+ Новый чат" }).first().click();
  await expect(talk()).toBeEnabled();
});
