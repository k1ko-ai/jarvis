/**
 * UZ-1 end-to-end (D-76): a workspace marked «Ответы клиентам» keeps the mark, Personal has no such
 * mark; Settings → Голос → «Сравнить голоса»: numbered voices without the service's name, a mark and a
 * note are kept, «Показать, какой голос какой» opens the names. The speech service is a fake (no
 * network). Desktop, phone 390×844 and iPhone (WebKit). Made-up data only.
 */
import { expect, test, type Page } from "@playwright/test";
import { NEW_PIN, PIN, expectNoHorizontalScroll, launchCodes, newPage } from "./helpers";

test.describe.configure({ mode: "serial" });
test.slow(({ browserName }) => browserName === "webkit", "slow WebKit on Windows");

let page: Page;
const heading = () => page.getByRole("heading", { level: 1 });
const nav = (name: string) => page.getByRole("navigation").getByRole("link", { name, exact: true });
const modal = () => page.getByRole("dialog");
const spaces = () => page.locator("section", { has: page.getByRole("heading", { name: "Пространства" }) });
const voiceSection = () => page.locator("section", { has: page.getByRole("heading", { name: "Голос" }) });
const WORKSPACE = "Тест DREAMS клиенты";

test.beforeAll(async ({ browser }, info) => {
  page = await newPage(browser, info);
});

test("pairs a device", async ({}, info) => {
  await page.goto(`/#launch=${launchCodes(info)[13]}`);
  const setup = page.getByRole("heading", { name: "Задайте PIN" });
  const login = page.getByRole("heading", { name: "Введите PIN" });
  await expect(setup.or(login)).toBeVisible();
  const pins = page.locator("input[type=password]");
  if (await setup.isVisible()) {
    await pins.nth(0).fill(PIN);
    await pins.nth(1).fill(PIN);
    await page.getByRole("button", { name: "Задать PIN" }).click();
  } else {
    for (const candidate of info.project.name === "iphone" ? [PIN, NEW_PIN] : [NEW_PIN, PIN]) {
      await pins.fill(candidate);
      await page.getByRole("button", { name: "Войти" }).click();
      const wrong = page.getByText("Неверный PIN");
      await expect(page.getByRole("heading", { name: /Добр/ }).or(wrong).first()).toBeVisible();
      if (!(await wrong.isVisible())) break;
    }
  }
  await expect(heading()).toContainText(/Добр/);
});

test("a workspace for clients keeps «Ответы клиентам»; Personal cannot have it", async () => {
  await nav("Настройки").click();
  await expect(heading()).toHaveText("Настройки");
  await spaces().getByRole("button", { name: "+ Новое пространство" }).click();
  await modal().getByLabel("Название").fill(WORKSPACE);
  await modal().getByTestId("ws-client-chat").check();
  await modal().getByRole("button", { name: "Создать" }).click();
  const item = spaces().locator(".device", { hasText: WORKSPACE });
  await item.getByRole("button", { name: "Изменить" }).click();
  await expect(modal().getByTestId("ws-client-chat")).toBeChecked();
  await modal().getByRole("button", { name: "Закрыть" }).click();
  await spaces().locator(".device", { hasText: "Personal" }).getByRole("button", { name: "Изменить" }).click();
  await expect(modal().getByTestId("ws-client-chat")).toHaveCount(0);
  await modal().getByRole("button", { name: "Закрыть" }).click();
});

test("«Сравнить голоса»: numbered voices, a mark and a note, then the names", async () => {
  if (await voiceSection().getByText("Ключ Azure Speech · не задан").isVisible()) {
    await voiceSection().getByTestId("voice-key").fill("synthetic-e2e-voice-key");
    await voiceSection().getByRole("button", { name: "Сохранить" }).first().click();
    await expect(voiceSection().getByText("Ключ Azure Speech · задан")).toBeVisible();
  }
  const compare = page.getByTestId("voice-tts-compare");
  await compare.locator("summary").click();
  await expect(compare.getByText("Латиница:").first()).toBeVisible();
  await expect(compare).not.toContainText("Madina");
  await expect(compare).not.toContainText("Azure");
  const first = compare.locator("li[data-testid^='tts-1-latn-']").first();
  // The fake service sends no real MP3, so the browser may refuse to play it: check the audio arrives.
  const played = page.waitForResponse((r) => r.url().endsWith("/voice/tts-compare/play"));
  await first.getByRole("button", { name: /^▶ Голос \d$/ }).click();
  const response = await played;
  expect(response.status()).toBe(200);
  expect(response.headers()["cache-control"]).toBe("no-store");
  const saved = page.waitForResponse((r) => r.url().endsWith("/voice/tts-compare/mark"));
  await first.locator("select").selectOption("4");
  await saved;
  const noted = page.waitForResponse((r) => r.url().endsWith("/voice/tts-compare/mark"));
  await first.locator("input").fill("ударение в «Aziz»");
  await first.locator("input").blur();
  await noted;
  await expect(compare.locator("li[data-testid^='tts-1-cyrl-']")).toHaveCount(4); // as written and → Latin
  await expectNoHorizontalScroll(page);
  await nav("Журнал").click(); // leave and come back: the marks come from the server again
  await expect(heading()).toHaveText("Журнал");
  await nav("Настройки").click();
  await page.getByTestId("voice-tts-compare").locator("summary").click();
  const again = page.getByTestId("voice-tts-compare").locator("li[data-testid^='tts-1-latn-']").first();
  await expect(again.locator("select")).toHaveValue("4");
  await expect(again.locator("input")).toHaveValue("ударение в «Aziz»");
  await page.getByTestId("voice-tts-reveal").click();
  const revealed = page.getByTestId("voice-tts-revealed");
  await expect(revealed.locator("li")).toHaveCount(6);
  await expect(revealed).toContainText("Azure Madina");
  await expect(revealed).toContainText(": 4");
});
