/**
 * Phase 3M part 1 end-to-end: "Add device" pairing by QR link, and the installable app.
 * Runs on desktop, phone 390×844 and iPhone 17 Pro Max in WebKit (the owner's phone).
 * Synthetic data only (CG-1).
 */
import { expect, test, type Browser, type Page, type TestInfo } from "@playwright/test";
import {
  NEW_PIN,
  PIN,
  expectInputsAtLeast16px,
  expectNoHorizontalScroll,
  expectTargetsAtLeast44px,
  launchCodes,
  newPage,
} from "./helpers";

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

/** Where an element is on screen, in CSS px from the top of the viewport. */
async function edges(target: Page, selector: string): Promise<{ top: number; bottom: number }[]> {
  return target.locator(selector).evaluateAll((els) =>
    els.map((el) => {
      const r = el.getBoundingClientRect();
      return { top: Math.round(r.top), bottom: Math.round(r.bottom) };
    }),
  );
}

test("F-8: the bars stay pinned and keep clear of the iPhone status bar and home indicator", async ({}, info) => {
  test.skip(info.project.name === "desktop", "the phone layout only");
  // The Home Screen app draws under the status bar and the home indicator. Playwright reports no
  // safe areas, so the test sets those of an iPhone 17 Pro Max in portrait: 62 px top, 34 px bottom.
  const SAFE_TOP = 62;
  const SAFE_BOTTOM = 34;
  // iOS 26 reported env(safe-area-inset-top) = 0 in the Home Screen app with "black-translucent", and the
  // page went under the clock: with "black" iOS itself starts the page below the status bar.
  const html = await (await page.request.get("/")).text();
  expect(html).toMatch(/<meta name="apple-mobile-web-app-status-bar-style" content="black" \/>/);
  await openSettings();
  // The "Экран" line shows what the device reports, for a photo from the iPhone (tests cannot emulate it).
  const screenLine = page.getByTestId("screen-info");
  await expect(screenLine).toContainText("Экран: со значка «Домой» — нет; безопасные зоны: сверху 0, снизу 0;");
  await expect(screenLine).toContainText(/окно \d+×\d+; экран \d+×\d+/);
  // Screenshots of the top of the screen for the report: as iOS draws it when it reports no safe areas…
  const shot = async (name: string) =>
    page.screenshot({ path: info.outputPath(name), clip: { x: 0, y: 0, width: 440, height: 220 } });
  await shot("top-safe-area-0.png");
  const insets = await page.addStyleTag({ content: `:root { --safe-top: ${SAFE_TOP}px; --safe-bottom: ${SAFE_BOTTOM}px; }` });
  await shot(`top-safe-area-${SAFE_TOP}.png`); // …and with the iPhone 17 Pro Max safe areas
  const height = await page.evaluate(() => window.innerHeight);
  const scrollable = await page.evaluate(() => document.documentElement.scrollHeight - window.innerHeight);
  expect(scrollable, "Settings is long enough to scroll").toBeGreaterThan(300);

  for (const y of [0, Math.floor(scrollable / 2), scrollable]) {
    await page.evaluate((to) => window.scrollTo(0, to), y);
    // WebKit may round the scroll position by a pixel.
    await expect.poll(() => page.evaluate(() => window.scrollY)).toBeGreaterThanOrEqual(y - 1);
    // The top bar stays pinned at the top whatever the scroll, its background under the status bar…
    const [bar] = await edges(page, ".topbar");
    expect(bar.top, `top bar at scroll ${y}`).toBe(0);
    // …and its content (JARVIS, the space, the buttons) below the status bar.
    for (const part of await edges(page, ".topbar > *")) expect(part.top).toBeGreaterThanOrEqual(SAFE_TOP);
  }

  // The bottom bar sits on the bottom edge; its links stay clear of the home indicator
  // (the lowest 20 px) without an extra gap under them (no more than the 34 px safe area).
  const [nav] = await edges(page, "nav.sidenav");
  expect(nav.bottom).toBe(height);
  const links = await edges(page, "nav.sidenav .nav-link");
  expect(links).toHaveLength(8); // CRM-1 (D-74): «CRM» after «AI-чат»
  for (const link of links) {
    expect(height - link.bottom, "gap under the bottom bar's links").toBeGreaterThanOrEqual(20);
    expect(height - link.bottom, "gap under the bottom bar's links").toBeLessThanOrEqual(SAFE_BOTTOM);
  }
  await expectNoHorizontalScroll(page);

  // The chat fits the screen: the page itself does not scroll under it.
  await page.getByRole("navigation").getByRole("link", { name: "AI-чат" }).click();
  await expect(heading()).toHaveText("AI-чат");
  const chatScroll = await page.evaluate(() => document.documentElement.scrollHeight - window.innerHeight);
  expect(chatScroll, "the chat page scrolls by itself").toBeLessThanOrEqual(4);

  await insets.evaluate((el) => el.remove());
  await page.evaluate(() => window.scrollTo(0, 0));
  await openSettings(); // where the next test expects the laptop to be
});

/** The phone's offline copy as stored: how many records, and whether any text is readable. */
async function offlineStore(target: Page): Promise<{ records: number; readable: boolean }> {
  return target.evaluate(
    () =>
      new Promise((resolve) => {
        const request = indexedDB.open("jarvis-offline", 1);
        request.onupgradeneeded = () => request.result.createObjectStore("kv");
        request.onsuccess = () => {
          const all = request.result.transaction("kv").objectStore("kv").getAll();
          all.onsuccess = () => {
            const text = all.result
              .flatMap((value) => Object.values(value as object))
              .map((part) => (part instanceof Uint8Array ? new TextDecoder().decode(part) : JSON.stringify(part)))
              .join(" ");
            resolve({ records: all.result.length, readable: /Офлайн-проверка|Синтетический/.test(text) });
          };
        };
      }),
  );
}

test("offline mode: the phone works without the laptop and catches up exactly once", async ({ browser }, info) => {
  test.setTimeout(240_000);
  if (info.project.name === "iphone") {
    // A Safari tab on iPhone may lose site data after 7 days: offline mode only in the Home Screen app.
    await openSettings();
    await expect(page.getByText("Офлайн-режим работает только в приложении на экране «Домой»")).toBeVisible();
    return;
  }
  const link = await newPairingLink();
  const phone = await otherDevice(browser, info);
  await phone.goto("/");
  await pasteLink(phone, link);
  await signIn(phone, pin);
  await expect(modal()).toHaveCount(0, { timeout: 15_000 });

  // A conversation to keep: the fake model answers "Это синтетический ответ".
  await phone.getByRole("navigation").getByRole("link", { name: "AI-чат" }).click();
  await phone.getByRole("button", { name: "+ Новый чат" }).first().click();
  await phone.getByRole("textbox", { name: "Сообщение для JARVIS…" }).fill("Офлайн-проверка: первый вопрос");
  // F-43: the field and «Отправить» were cut off at the right edge of the owner's iPhone.
  for (const control of [phone.getByRole("textbox", { name: "Сообщение для JARVIS…" }), phone.getByRole("button", { name: "Отправить" })]) {
    const box = await control.boundingBox();
    expect(box && box.x + box.width).toBeLessThanOrEqual(phone.viewportSize()!.width);
  }
  await phone.getByRole("button", { name: "Отправить" }).click();
  await expect(phone.getByText("Это синтетический ответ").last()).toBeVisible({ timeout: 20_000 });

  // Settings → offline mode on, with the PIN; the first copy is made at once.
  await phone.getByRole("navigation").getByRole("link", { name: "Настройки" }).click();
  const section = phone.locator("section", { has: phone.getByRole("heading", { name: "Офлайн-режим на этом устройстве" }) });
  // F-7: on the owner's iPhone this PIN field zoomed the page in (its text was 15 px).
  await expectInputsAtLeast16px(phone);
  await section.getByLabel("PIN, чтобы включить").fill(pin);
  await section.getByRole("button", { name: "Включить" }).click();
  await expect(section.getByText("Включён")).toBeVisible();
  await expect(section.getByText(/Копия от \d/)).toBeVisible({ timeout: 20_000 });
  const stored = await offlineStore(phone); // meta, check, snapshot, outbox: all sealed
  expect(stored.records).toBeGreaterThanOrEqual(3);
  expect(stored.readable).toBe(false);

  // The laptop goes away: every API call fails, as when Tailscale cannot reach it.
  await phone.route("**/api/**", (route) => route.abort("internetdisconnected"));
  await phone.getByRole("navigation").getByRole("link", { name: "Задачи" }).click();
  await expect(phone.getByTestId("offline-banner")).toContainText("Ноутбук недоступен — работаю офлайн", { timeout: 30_000 });
  await expect(phone.getByRole("button", { name: /Экстренная остановка · нужна связь с ноутбуком/ })).toBeDisabled();
  await expectTargetsAtLeast44px(phone);
  await expectNoHorizontalScroll(phone);

  // Read the saved chat and queue a message and a task.
  await phone.getByRole("tab", { name: "Чат" }).click();
  await phone.getByRole("button", { name: "Офлайн-проверка: первый вопрос" }).click();
  await expect(phone.locator(".offline-msg").first()).toHaveText("Офлайн-проверка: первый вопрос");
  // Phase 3V: no voice offline, and the button says why.
  await expect(phone.getByTestId("mic-button-offline")).toBeDisabled();
  await expect(phone.getByTestId("mic-button-offline")).toHaveAttribute("title", "Говорить · нужна связь с ноутбуком");
  await phone.getByLabel("Сообщение", { exact: true }).fill("Офлайн-проверка: из очереди");
  await phone.getByRole("button", { name: "В очередь" }).click();
  await expect(phone.locator(".offline-msg--queued")).toContainText("в очереди");
  await phone.getByRole("tab", { name: "Задачи" }).click();
  await phone.getByLabel("Новая задача").fill("Офлайн-проверка: задача");
  await phone.getByRole("button", { name: "В очередь" }).click();
  await expect(phone.getByRole("tab", { name: "Очередь · 2" })).toBeVisible();
  await phone.getByRole("tab", { name: /Память/ }).click();
  await expect(phone.getByText("Память только для чтения")).toBeVisible();

  // The app is closed and opened again, still without the laptop: the PIN opens the copy.
  await phone.reload();
  await expect(phone.getByRole("heading", { name: "Ноутбук недоступен" })).toBeVisible({ timeout: 20_000 });
  await phone.locator("input[type=password]").fill("000000");
  await phone.getByRole("button", { name: "Разблокировать" }).click();
  await expect(phone.getByText("Неверный PIN")).toBeVisible();
  await phone.locator("input[type=password]").fill(pin);
  await phone.getByRole("button", { name: "Разблокировать" }).click();
  await expect(phone.getByRole("tab", { name: "Очередь · 2" })).toBeVisible();
  await phone.getByRole("tab", { name: "Очередь · 2" }).click();
  await expect(phone.locator("[data-status=queued]")).toHaveCount(2);

  // The laptop is back: the phone signs in by itself and sends the outbox, in order.
  await phone.unroute("**/api/**");
  await phone.getByRole("button", { name: "Повторить сейчас" }).click();
  await expect(phone.getByRole("navigation").getByRole("link", { name: "Настройки" })).toBeVisible({ timeout: 30_000 });
  await expect(phone.getByTestId("offline-banner")).toHaveCount(0);
  await phone.getByRole("navigation").getByRole("link", { name: "Настройки" }).click();
  await expect(section.getByText(/Копия от \d/)).toBeVisible(); // the section is there…
  await expect(section.getByText("в очереди:")).toHaveCount(0, { timeout: 20_000 }); // …and the outbox is sent

  // Exactly once, as the laptop sees it (its task list is fetched again, not live-updated).
  await expect(async () => {
    await page.getByRole("navigation").getByRole("link", { name: "Главная" }).click();
    await page.getByRole("navigation").getByRole("link", { name: "Задачи" }).click();
    await expect(page.locator(".task", { hasText: "Офлайн-проверка: задача" })).toHaveCount(1, { timeout: 2_000 });
  }).toPass({ timeout: 30_000 });
  await phone.getByRole("navigation").getByRole("link", { name: "AI-чат" }).click();
  await phone.getByText("Офлайн-проверка: первый вопрос").first().click();
  await expect(phone.getByText("Офлайн-проверка: из очереди")).toHaveCount(1, { timeout: 20_000 });

  // «Выйти и стереть данные»: the copy is gone and the device is disconnected.
  await phone.getByRole("navigation").getByRole("link", { name: "Настройки" }).click();
  await section.getByRole("button", { name: "Выйти и стереть данные" }).click();
  await phone.getByRole("dialog").getByRole("button", { name: "Выйти и стереть данные" }).click();
  await expect(phone.getByRole("heading", { name: "Подключите это устройство" })).toBeVisible();
  expect((await offlineStore(phone)).records).toBe(0);
  await phone.context().close();
});
