/**
 * Stage 2 «Карта JARVIS» end-to-end (D-51): Settings → Карта, the map of JARVIS's parts, services and
 * data flows with each service's limits. Runs after phase2.spec.ts on the same backend, so an
 * OpenAI provider with a synthetic key exists. Desktop and phone 390×844. Synthetic data only.
 */
import { expect, test, type Page } from "@playwright/test";
import { NEW_PIN, PIN, expectNoHorizontalScroll, expectTargetsAtLeast44px, launchCodes, newPage } from "./helpers";

test.describe.configure({ mode: "serial" });

let page: Page;
const heading = () => page.getByRole("heading", { level: 1 });
const nav = (name: string) => page.getByRole("navigation").getByRole("link", { name });
const card = () => page.getByTestId("map-card");

test.beforeAll(async ({ browser }, info) => {
  page = await newPage(browser, info);
});

test("pairs a device", async ({}, info) => {
  await page.goto(`/#launch=${launchCodes(info)[8]}`);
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

test("Settings → Карта shows the parts and the services, fitting the screen", async () => {
  await nav("Настройки").click();
  await page.getByTestId("open-map").click();
  await expect(heading()).toHaveText("Карта JARVIS");
  for (const name of ["iPhone", "Tailscale", "JARVIS", "База данных", "Память", "Хранилище ключей", "Резервные копии", "Автозапуск"]) {
    await expect(page.getByRole("button", { name, exact: true })).toBeVisible();
  }
  await expect(page.getByTestId("map").locator("[data-testid^='node-provider:']").first()).toBeVisible();
  await expect(card()).toContainText("127.0.0.1");
  await expectNoHorizontalScroll(page);
  await expectTargetsAtLeast44px(page);
});

test("a tapped service shows what it is used for, its limits and links; no keys or addresses", async () => {
  const provider = page.getByTestId("map").locator("[data-testid^='node-provider:']").first();
  await provider.click();
  await expect(card().getByTestId("map-limits")).toContainText("Общий бюджет AI");
  await expect(card().getByTestId("map-flows")).toContainText("JARVIS");
  const text = ((await page.getByTestId("map-page").textContent()) ?? "").replaceAll("127.0.0.1", "");
  expect(text).not.toMatch(/sk-|\b\d{1,3}(\.\d{1,3}){3}\b|\.ts\.net/);
  await page.getByRole("button", { name: "Хранилище ключей", exact: true }).click();
  await expect(card()).toContainText("Ключи не показываются нигде");
  await page.getByRole("link", { name: /Настройки/ }).first().click();
  await expect(heading()).toHaveText("Настройки");
});
