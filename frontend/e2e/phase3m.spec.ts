/**
 * Phase 3M part 1 end-to-end: "Add device" pairing by QR link, and the installable app.
 * Runs on desktop, phone 390×844 and iPhone 17 Pro Max in WebKit (the owner's phone).
 * Synthetic data only (CG-1).
 */
import { expect, test, type Browser, type Page, type TestInfo } from "@playwright/test";
import { NEW_PIN, PIN, expectNoHorizontalScroll, expectTargetsAtLeast44px, launchCodes, newPage } from "./helpers";

test.describe.configure({ mode: "serial" });

let page: Page;
let pin = PIN; // the iPhone project starts fresh; the others run after phase1 changed the PIN
const heading = () => page.getByRole("heading", { level: 1 });
const modal = () => page.getByRole("dialog");
const devices = () => page.locator("section", { has: page.getByRole("heading", { name: "Устройства" }) });

async function signIn(target: Page, value: string): Promise<void> {
  await expect(target.getByRole("heading", { name: "Введите PIN" })).toBeVisible();
  await target.locator("input[type=password]").fill(value);
  await target.getByRole("button", { name: "Войти" }).click();
  await expect(target.getByRole("heading", { level: 1 })).toContainText(/Добр/);
}

async function openSettings(): Promise<void> {
  await page.getByRole("navigation").getByRole("link", { name: "Настройки" }).click();
  await expect(heading()).toHaveText("Настройки");
}

/** Opens "Add device", enters the PIN and returns the pairing link the QR encodes. */
async function newPairingLink(): Promise<string> {
  await devices().getByRole("button", { name: "+ Добавить устройство" }).click();
  await modal().locator("input[type=password]").fill(pin);
  const [response] = await Promise.all([
    page.waitForResponse((r) => r.url().endsWith("/api/v1/devices/pairing") && r.request().method() === "POST"),
    modal().getByRole("button", { name: "Получить код" }).click(),
  ]);
  expect(response.status()).toBe(201);
  const body = (await response.json()) as { url: string };
  await expect(modal().getByRole("img", { name: "Добавить устройство" })).toBeVisible();
  return body.url;
}

async function otherDevice(browser: Browser, info: TestInfo): Promise<Page> {
  return newPage(browser, info);
}

test.beforeAll(async ({ browser }, info) => {
  page = await newPage(browser, info);
});

test("pairs the laptop", async ({}, info) => {
  await page.goto(`/#launch=${launchCodes(info)[4]}`);
  const setup = page.getByRole("heading", { name: "Задайте PIN" });
  const login = page.getByRole("heading", { name: "Введите PIN" });
  await expect(setup.or(login)).toBeVisible();
  const pins = page.locator("input[type=password]");
  if (await setup.isVisible()) {
    await pins.nth(0).fill(PIN);
    await pins.nth(1).fill(PIN);
    await page.getByRole("button", { name: "Задать PIN" }).click();
  } else {
    pin = NEW_PIN;
    await pins.fill(pin);
    await page.getByRole("button", { name: "Войти" }).click();
  }
  await expect(heading()).toContainText(/Добр/);
});

test("Add device: a wrong PIN gives no code", async () => {
  await openSettings();
  await devices().getByRole("button", { name: "+ Добавить устройство" }).click();
  await modal().locator("input[type=password]").fill("000000");
  await modal().getByRole("button", { name: "Получить код" }).click();
  await expect(modal().getByText("Неверный PIN")).toBeVisible();
  await expect(modal().getByRole("img")).toHaveCount(0);
  await modal().getByRole("button", { name: "Закрыть" }).click();
});

test("Add device: the QR, the countdown and the Tailscale warning", async () => {
  await newPairingLink();
  await expect(modal().getByText(/Действует ещё [45]:\d\d/)).toBeVisible();
  // The e2e backend has no tailnet address: the owner is told the link works only here.
  await expect(modal().getByText("Адрес Tailscale не задан")).toBeVisible();
  await expectTargetsAtLeast44px(page);
  await expectNoHorizontalScroll(page);
  await modal().getByRole("button", { name: "Закрыть" }).click();
});

/** What the app on the Home Screen does: the owner pastes the link (a QR always opens Safari). */
async function pasteLink(target: Page, link: string): Promise<void> {
  await expect(target.getByRole("heading", { name: "Подключите это устройство" })).toBeVisible();
  await target.getByLabel("Ссылка подключения").fill(link);
  await target.getByRole("button", { name: "Подключить" }).click();
}

test("a second device pairs with the link and the laptop sees it connect", async ({ browser }, info) => {
  const before = await devices().locator(".device").count();
  const link = await newPairingLink();
  const phone = await otherDevice(browser, info);
  await phone.goto(link);
  if (info.project.name === "iphone") {
    // In a Safari tab on iPhone the code is kept for the Home Screen app, not used up.
    await expect(phone.getByRole("heading", { name: "Сначала установите JARVIS" })).toBeVisible();
    await expect(phone.getByRole("button", { name: "Скопировать ссылку" })).toBeVisible();
    await phone.getByRole("button", { name: "Подключить здесь, в Safari" }).click();
  }
  await signIn(phone, pin);
  expect(phone.url()).not.toContain("pair=");
  // The open dialog notices the new device by itself ("Подключено: …"), closes and lists it.
  await expect(modal()).toHaveCount(0, { timeout: 15_000 });
  await expect(devices().locator(".device")).toHaveCount(before + 1);

  // Acceptance 5: the same code does not work a second time.
  const again = await otherDevice(browser, info);
  await again.goto("/");
  await pasteLink(again, link);
  await expect(again.getByText("Ссылка запуска недействительна")).toBeVisible();
  await again.context().close();
  await phone.context().close();
});

test("the Home Screen app pairs by pasting the link", async ({ browser }, info) => {
  const link = await newPairingLink();
  const app = await otherDevice(browser, info);
  await app.goto("/");
  await app.getByLabel("Ссылка подключения").fill("https://example.com/no-code-here");
  await expect(app.getByRole("button", { name: "Подключить" })).toBeDisabled();
  await pasteLink(app, `  ${link}
`);
  await signIn(app, pin);
  await expect(modal()).toHaveCount(0, { timeout: 15_000 });
  await app.context().close();
});

test("closing the dialog cancels the code it showed", async ({ browser }, info) => {
  const link = await newPairingLink();
  await modal().getByRole("button", { name: "Закрыть" }).click();
  const late = await otherDevice(browser, info);
  await late.goto("/");
  await pasteLink(late, link);
  await expect(late.getByText("Ссылка запуска недействительна")).toBeVisible();
  await late.context().close();
});

test("Copy link puts the link on the clipboard", async ({ browserName }) => {
  test.skip(browserName !== "chromium", "clipboard permissions are a Chromium feature in Playwright");
  await page.context().grantPermissions(["clipboard-read", "clipboard-write"]);
  const link = await newPairingLink();
  await modal().getByRole("button", { name: "Скопировать ссылку" }).click();
  await expect(page.getByRole("status").filter({ hasText: "Ссылка скопирована" })).toBeVisible();
  expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(link);
  await modal().getByRole("button", { name: "Закрыть" }).click();
});

test("the app is installable: manifest, icons and the shell-only service worker", async ({ request }) => {
  const manifest = await request.get("/manifest.webmanifest");
  expect(manifest.ok()).toBe(true);
  expect(manifest.headers()["content-type"]).toContain("application/manifest+json");
  const body = (await manifest.json()) as { name: string; display: string; icons: { src: string }[] };
  expect(body.name).toBe("JARVIS");
  expect(body.display).toBe("standalone");
  for (const icon of [...body.icons.map((i) => i.src), "/apple-touch-icon.png"]) {
    const response = await request.get(icon);
    expect(response.ok(), icon).toBe(true);
    expect(response.headers()["content-type"]).toBe("image/png");
  }
  await expect(page.locator('link[rel="apple-touch-icon"]')).toHaveAttribute("href", "/apple-touch-icon.png");
  const worker = await request.get("/sw.js");
  expect(worker.headers()["cache-control"]).toBe("no-cache");
  expect(await worker.text()).toContain('url.pathname.startsWith("/api/")');

  const hasWorkers = await page.evaluate(() => "serviceWorker" in navigator);
  if (hasWorkers) {
    const scope = await page.evaluate(async () => (await navigator.serviceWorker.ready).scope);
    expect(new URL(scope).pathname).toBe("/");
  }
});

test("iPhone: Settings explains how to add JARVIS to the Home Screen", async ({}, info) => {
  await openSettings();
  const hint = page.getByText("Установите JARVIS на экран «Домой»");
  if (info.project.name === "iphone") await expect(hint).toBeVisible();
  else await expect(hint).toHaveCount(0);
});
