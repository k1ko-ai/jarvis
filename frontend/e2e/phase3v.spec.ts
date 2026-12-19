/**
 * Phase 3V end-to-end: voice. Chromium's fake microphone feeds a steady tone; the test backend
 * answers with a scripted speech service (e2e/server.py), so no Azure and no real key.
 * A short phrase is heard clearly ("Создай задачу: …", which the fake model turns into a
 * tasks.create call), a phrase of 2.5 s or more comes back unsure.
 * Runs on desktop and phone 390×844. Synthetic data only (CG-1).
 */
import { expect, test, type Page } from "@playwright/test";
import { NEW_PIN, PIN, expectNoHorizontalScroll, expectTargetsAtLeast44px, launchCodes, newPage } from "./helpers";

test.describe.configure({ mode: "serial" });

const VOICE_KEY = "synthetic-e2e-voice-key"; // test value, test backend only
let page: Page;
const heading = () => page.getByRole("heading", { level: 1 });
const nav = (name: string) => page.getByRole("navigation").getByRole("link", { name });
const composer = () => page.getByTestId("composer-input");
const mic = () => page.getByTestId("mic-button");
const voiceSection = () => page.locator("section", { has: page.getByRole("heading", { name: "Голос" }) });
const messagePosts: string[] = [];

async function openChat(): Promise<void> {
  await nav("AI-чат").click();
  await expect(heading()).toHaveText("AI-чат");
}

/** Press to start, wait, press again to stop: the phrase lands in the composer. */
async function sayFor(ms: number): Promise<void> {
  await mic().click();
  await expect(mic()).toHaveAttribute("aria-pressed", "true");
  await expect(page.locator(".mic__timer")).toBeVisible(); // recording has started
  await page.waitForTimeout(ms);
  await mic().click();
  await expect(mic()).toHaveAttribute("aria-pressed", "false");
}

/**
 * The first microphone and audio start in a fresh test browser can take seconds on Windows, so the
 * first 1.5 s phrase caught only ~0.1 s of sound and came back «too short». Record one second of the
 * fake microphone the way the recorder does, so the phrases below start with the audio running.
 */
async function warmUpAudio(): Promise<void> {
  const seconds = await page.evaluate(async () => {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    const context = new AudioContext();
    await context.resume();
    const processor = context.createScriptProcessor(4096, 1, 1);
    let samples = 0;
    processor.onaudioprocess = (event) => {
      samples += event.inputBuffer.length;
    };
    context.createMediaStreamSource(stream).connect(processor);
    processor.connect(context.destination);
    const started = performance.now();
    while (samples < context.sampleRate && performance.now() - started < 20_000) await new Promise((r) => setTimeout(r, 50));
    const heard = samples / context.sampleRate;
    processor.disconnect();
    stream.getTracks().forEach((track) => track.stop());
    await context.close();
    return heard;
  });
  expect(seconds, "the test browser's microphone delivers sound").toBeGreaterThanOrEqual(1);
}

test.beforeAll(async ({ browser }, info) => {
  page = await newPage(browser, info);
  page.on("request", (r) => {
    if (r.method() === "POST" && /\/conversations\/[^/]+\/messages$/.test(r.url())) messagePosts.push(r.url());
  });
});

test("pairs a device", async ({}, info) => {
  await page.goto(`/#launch=${launchCodes(info)[5]}`);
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

test("without a key the microphone is off and says why", async () => {
  // D-30: any recognition engine with a key turns the microphone on. The phase 2 spec leaves an
  // OpenAI provider in the shared database, so the settings are played back with no key at all.
  const settings = "**/api/v1/voice/settings";
  await page.route(settings, async (route) => {
    const response = await route.fetch();
    const body = (await response.json()) as Record<string, unknown>;
    await route.fulfill({ response, json: { ...body, key_set: false, engines_ready: { azure: false, openai: false, elevenlabs: false } } });
  });
  await openChat();
  await page.getByRole("button", { name: "+ Новый чат" }).first().click();
  await expect(mic()).toBeDisabled();
  await expect(mic()).toHaveAttribute("title", "Голос не настроен: Настройки → Голос");
  await page.unroute(settings);
});

test("Settings → Голос: the key is saved, never shown, and the connection test passes", async () => {
  await nav("Настройки").click();
  await expect(heading()).toHaveText("Настройки");
  await expect(voiceSection().getByText("Ключ Azure Speech · не задан")).toBeVisible();
  await voiceSection().getByTestId("voice-key").fill(VOICE_KEY);
  await voiceSection().getByRole("button", { name: "Сохранить" }).first().click();
  await expect(voiceSection().getByText("Ключ Azure Speech · задан")).toBeVisible();
  await expect(voiceSection().getByTestId("voice-key")).toHaveValue("");
  expect(await page.content()).not.toContain(VOICE_KEY);

  await voiceSection().getByTestId("voice-test").click();
  await expect(voiceSection().getByTestId("voice-test-result")).toContainText("Соединение есть: голосов 3");
  await expect(voiceSection().getByTestId("voice-usage")).toContainText("из $5");
  // F-12: hint words per language — Russian hints spoiled Uzbek recognition
  await expect(voiceSection().getByTestId("voice-phrases-ru")).toHaveValue(""); // F-13: empty by default
  await expect(voiceSection().getByTestId("voice-phrases-uz")).toHaveValue("Jarvis\nDREAMS\nviza");
  await expect(voiceSection().getByTestId("voice-phrases-en")).toHaveValue("JARVIS\nDREAMS\nvisa");
});

test("a spoken phrase goes to the composer and is sent only with «Отправить»", async () => {
  await openChat();
  await page.getByRole("button", { name: "+ Новый чат" }).first().click();
  await expect(mic()).toBeEnabled();
  await warmUpAudio();
  await sayFor(1500);
  await expect(composer()).toHaveValue("Создай задачу: проверить голосовой ввод");
  await expect(page.getByText("Проверьте текст — распознано неуверенно")).toHaveCount(0);
  await page.waitForTimeout(500);
  expect(messagePosts, "nothing is sent before the owner presses Send").toEqual([]);

  await page.getByRole("button", { name: "Отправить" }).click();
  await expect(page.locator(".msg--user").last()).toContainText("Создай задачу: проверить голосовой ввод");
  await expect(page.locator(".msg--user").last().getByTitle("Сказано голосом")).toBeVisible();
  await expect(page.locator(".msg--assistant").last()).toContainText("Готово");
  expect(messagePosts).toHaveLength(1);
});

test("an unsure phrase is highlighted until the owner edits it", async () => {
  await sayFor(3200);
  await expect(composer()).toHaveValue("Синтетика: неуверенная фраза");
  await expect(composer()).toHaveClass(/composer__input--unsure/);
  await expect(page.getByText("Проверьте текст — распознано неуверенно")).toBeVisible();
  await composer().fill("Синтетика: исправленная фраза");
  await expect(composer()).not.toHaveClass(/composer__input--unsure/);
  await expect(page.getByText("Проверьте текст — распознано неуверенно")).toHaveCount(0);
  await composer().fill("");
  expect(messagePosts).toHaveLength(1);
});

test("F-11/D-35: «Авто» by default, or the chosen language; the phrase replaces the field", async () => {
  await expect(page.getByTestId("mic-language")).toHaveText("Авто");
  const auto = page.waitForRequest((r) => r.url().includes("/voice/transcribe?language=auto"));
  await sayFor(1500);
  await auto;
  await expect(composer()).toHaveValue("Создай задачу: проверить голосовой ввод");
  await page.getByTestId("mic-language").click();
  await expect(page.getByTestId("mic-language")).toHaveText("RU");
  const ru = page.waitForRequest((r) => r.url().includes("/voice/transcribe?language=ru"));
  await sayFor(1500);
  await ru;
  await page.getByTestId("mic-language").click();
  await expect(page.getByTestId("mic-language")).toHaveText("UZ");
  const uz = page.waitForRequest((r) => r.url().includes("/voice/transcribe?language=uz"));
  await sayFor(3200);
  await uz;
  await expect(composer()).toHaveValue("Синтетика: неуверенная фраза"); // not glued to the first phrase
  await page.getByTestId("mic-language").click();
  await expect(page.getByTestId("mic-language")).toHaveText("EN");
  await page.getByTestId("mic-language").click();
  await expect(page.getByTestId("mic-language")).toHaveText("Авто");
  await composer().fill("");
  expect(messagePosts).toHaveLength(1);
});

test("«Озвучить» plays a reply and «Стоп» ends it within 300 ms", async () => {
  const reply = page.locator(".msg--assistant").last();
  await reply.getByTestId("speak-button").click();
  const stop = reply.getByTestId("speak-stop");
  await expect(stop).toBeVisible();
  await page.waitForTimeout(500); // the reply is playing
  await expect(stop).toBeVisible();
  // Timed inside the page, so Playwright's own round trips do not count.
  const elapsed = await stop.evaluate(
    (button) =>
      new Promise<number>((resolve) => {
        const root = button.closest(".msg__speak")!;
        const began = performance.now();
        const done = () => root.querySelector("[data-testid=speak-button]") !== null;
        new MutationObserver((_, observer) => {
          if (done()) {
            observer.disconnect();
            resolve(performance.now() - began);
          }
        }).observe(root, { childList: true, subtree: true, attributes: true });
        (button as HTMLButtonElement).click();
      }),
  );
  expect(elapsed).toBeLessThanOrEqual(300);
  await expect(reply.getByTestId("speak-button")).toBeVisible();
});

test("F-15: without the laptop the microphone and «Отправить» are off and say why", async () => {
  await composer().fill("Синтетика: без связи");
  // The laptop stops answering (airplane mode on the iPhone): the health check fails.
  await page.route("**/api/v1/health", (route) => route.abort("internetdisconnected"));
  await page.evaluate(() => document.dispatchEvent(new Event("visibilitychange")));
  await expect(mic()).toBeDisabled({ timeout: 35_000 });
  await expect(mic()).toHaveAttribute("title", "Говорить · нужна связь с ноутбуком");
  await expect(page.getByRole("button", { name: "Отправить" })).toBeDisabled();
  // The laptop is back.
  await page.unroute("**/api/v1/health");
  await page.evaluate(() => document.dispatchEvent(new Event("visibilitychange")));
  const retry = page.getByRole("button", { name: "Повторить сейчас" });
  if (await retry.isVisible()) await retry.click();
  await expect(mic()).toBeEnabled({ timeout: 60_000 });
  await expect(page.getByRole("button", { name: "Отправить" })).toBeEnabled();
  await composer().fill("");
  expect(messagePosts).toHaveLength(1);
});

test("the chat with voice controls fits the screen", async () => {
  await expectTargetsAtLeast44px(page);
  await expectNoHorizontalScroll(page);
  // the RU/UZ/EN switch and a microphone message never squeeze the input into a column
  await page.evaluate(() => {
    const note = document.createElement("span");
    note.className = "mic__error small";
    note.textContent = "Запись не получилась — попробуйте ещё раз";
    document.querySelector(".mic")?.append(note);
  });
  expect((await composer().boundingBox())!.width).toBeGreaterThanOrEqual(110);
  await expectNoHorizontalScroll(page);
  await page.locator(".mic .mic__error").evaluate((el) => el.remove());
});

test("the task asked for by voice is in «Задачи» with the voice mark", async () => {
  await nav("Задачи").click();
  await expect(heading()).toHaveText("Задачи");
  const task = page.locator(".task").filter({ hasText: "проверить голосовой ввод" });
  await expect(task).toHaveCount(1);
  await expect(task.getByTitle("Сказано голосом")).toHaveText("🎙︎ голос");
});
