/**
 * Phase 3V-2 end-to-end: three recognisers, the comparison, Claude's correction and the dictionary.
 * The test backend answers with scripted speech for every engine (e2e/server.py), so no Azure,
 * OpenAI or ElevenLabs and no real keys. Runs after phase3v.spec.ts on the same backend, so the
 * Azure key is already set. Desktop and phone 390×844. Synthetic data only (CG-1).
 */
import { expect, test, type Page } from "@playwright/test";
import { NEW_PIN, PIN, expectNoHorizontalScroll, expectTargetsAtLeast44px, launchCodes, newPage } from "./helpers";

test.describe.configure({ mode: "serial" });

const ELEVEN_KEY = "synthetic-e2e-eleven"; // test value, test backend only
const AZURE_KEY = "synthetic-e2e-voice-key";
let page: Page;
const heading = () => page.getByRole("heading", { level: 1 });
const nav = (name: string) => page.getByRole("navigation").getByRole("link", { name });
const composer = () => page.getByTestId("composer-input");
const mic = () => page.getByTestId("mic-button");
const voiceSection = () => page.getByTestId("voice-section");
const compare = () => page.getByTestId("voice-compare");

async function openSettings(): Promise<void> {
  await nav("Настройки").click();
  await expect(heading()).toHaveText("Настройки");
  await expect(voiceSection()).toBeVisible();
}

test.beforeAll(async ({ browser }, info) => {
  page = await newPage(browser, info);
});

test("pairs a device", async ({}, info) => {
  await page.goto(`/#launch=${launchCodes(info)[6]}`);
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

test("Settings → Голос: the ElevenLabs key is saved and never shown; each engine has its own test", async () => {
  await openSettings();
  if (await voiceSection().getByText("Ключ Azure Speech · не задан").isVisible()) {
    await voiceSection().getByTestId("voice-key").fill(AZURE_KEY);
    await voiceSection().getByTestId("voice-key").press("Enter");
    await expect(voiceSection().getByText("Ключ Azure Speech · задан")).toBeVisible();
  }
  await expect(voiceSection().getByText("Ключ ElevenLabs · не задан")).toBeVisible();
  await voiceSection().getByTestId("voice-key-elevenlabs").fill(ELEVEN_KEY);
  await voiceSection().getByTestId("voice-key-elevenlabs").press("Enter");
  await expect(voiceSection().getByText("Ключ ElevenLabs · задан")).toBeVisible();
  await expect(voiceSection().getByTestId("voice-key-elevenlabs")).toHaveValue("");
  expect(await page.content()).not.toContain(ELEVEN_KEY);
  await expect(voiceSection().getByTestId("voice-openai-key")).toContainText("OpenAI: берётся ключ AI-провайдера OpenAI");

  await voiceSection().getByTestId("voice-test-elevenlabs").click();
  await expect(voiceSection().getByTestId("voice-test-result")).toContainText("ElevenLabs: распознавание работает");
  await voiceSection().getByTestId("voice-test").click();
  await expect(voiceSection().getByTestId("voice-test-result")).toContainText("Azure: Соединение есть");

  // F-17/F-18: a failed check names its own service and the real reason, never «Azure Speech».
  const failures = [
    ["elevenlabs", "voice_permission", "ElevenLabs: Не прошло (распознавание): у ключа ElevenLabs нет доступа Speech to Text"],
    ["elevenlabs", "voice_auth", "ElevenLabs: Не прошло (распознавание): ElevenLabs не принял ключ"],
    ["openai", "voice_no_credit", "OpenAI: Не прошло (распознавание): на счёте OpenAI нет денег — пополните баланс"],
    ["openai", "voice_rate_limited", "OpenAI: Не прошло (распознавание): OpenAI: лимит запросов"],
  ] as const;
  for (const [engine, code, text] of failures) {
    await page.route(`**/voice/test?engine=${engine}`, (route) =>
      route.fulfill({ json: { ok: false, engine, voices: null, step: "recognition", error: { code, message: "synthetic" }, latency_ms: 0 } }),
    );
    await voiceSection().getByTestId(`voice-test-${engine}`).click();
    await expect(voiceSection().getByTestId("voice-test-result")).toContainText(text);
    await expect(voiceSection().getByTestId("voice-test-result")).not.toContainText("Azure");
    await page.unroute(`**/voice/test?engine=${engine}`);
  }

  // Claude's correction is on by default; the main engine is Azure for every language
  await expect(voiceSection().getByTestId("voice-correct")).toBeChecked();
  for (const lang of ["ru", "uz", "en"]) await expect(voiceSection().getByTestId(`voice-engine-${lang}`)).toHaveValue("azure");
  await expect(voiceSection().getByTestId("voice-dictionary")).toContainText("Пока пусто");
  await expectTargetsAtLeast44px(page);
  await expectNoHorizontalScroll(page);
});

test("the comparison sends one phrase to every engine, the owner marks the best and applies it", async () => {
  await expect(compare().getByTestId("voice-compare-apply")).toBeDisabled(); // no marks yet
  const sent = page.waitForRequest((r) => r.url().includes("/voice/compare?language=ru"));
  await compare().getByTestId("voice-compare-record").click();
  await expect(compare().getByTestId("voice-compare-record")).toHaveText("■ Стоп и сравнить");
  await page.waitForTimeout(1500);
  await compare().getByTestId("voice-compare-record").click();
  await sent;
  await expect(compare().getByTestId("voice-compare-azure")).toContainText("Создай задачу: проверить голосовой ввод");
  await expect(compare().getByTestId("voice-compare-elevenlabs")).toContainText("Создай задачу: проверить голосовой ввод");

  await compare().getByTestId("voice-vote-elevenlabs").click();
  await expect(compare().getByText("Отмечено. Можно записать следующую фразу.")).toBeVisible();
  await expect(compare().getByTestId("voice-vote-azure")).toHaveCount(0); // one mark per phrase
  const ru = compare().getByTestId("voice-compare-votes").getByRole("row", { name: /^RU/ });
  await expect(ru.getByRole("cell").nth(3)).toHaveText("1");

  await compare().getByTestId("voice-compare-apply").click();
  await expect(voiceSection().getByTestId("voice-engine-ru")).toHaveValue("elevenlabs");
  await expect(voiceSection().getByTestId("voice-engine-uz")).toHaveValue("azure"); // no marks: unchanged
  await expectNoHorizontalScroll(page);
});

test("a phrase in RU now goes to the engine the owner chose", async () => {
  await nav("AI-чат").click();
  await page.getByRole("button", { name: "+ Новый чат" }).first().click();
  await expect(page.getByTestId("mic-language")).toHaveText("Авто"); // D-35: the default
  await page.getByTestId("mic-language").click();
  await expect(page.getByTestId("mic-language")).toHaveText("RU");
  const answer = page.waitForResponse((r) => r.url().includes("/voice/transcribe?language=ru"));
  await mic().click();
  await expect(page.locator(".mic__timer")).toBeVisible();
  await page.waitForTimeout(1500);
  await mic().click();
  expect(((await (await answer).json()) as { engine: string }).engine).toBe("elevenlabs");
  await expect(composer()).toHaveValue("Создай задачу: проверить голосовой ввод");
  await composer().fill("");
});

test("Claude's correction shows the original on request; a word the owner fixes is offered for the dictionary", async () => {
  // The scripted backend has no «fast» model here: the corrected answer is played back in the browser.
  await page.route("**/voice/transcribe?language=ru", (route) =>
    route.fulfill({
      json: {
        text: "Жарвис, привет", original: "джарис привет", corrected: true,
        engine: "elevenlabs", language: "ru", confidence: 0.9, duration_s: 1.2,
      },
    }),
  );
  await mic().click();
  await expect(page.locator(".mic__timer")).toBeVisible();
  await page.waitForTimeout(1200);
  await mic().click();
  await expect(composer()).toHaveValue("Жарвис, привет");
  await page.getByTestId("voice-original").getByRole("button", { name: "Исходный текст" }).click();
  await expect(page.getByTestId("voice-original")).toContainText("«джарис привет»");
  await page.unroute("**/voice/transcribe?language=ru");

  await composer().fill("Жарвис, здравствуй");
  await page.getByRole("button", { name: "Отправить" }).click();
  await expect(page.locator(".msg--user").last()).toContainText("Жарвис, здравствуй");
  await expect(page.getByTestId("voice-learn")).toContainText("Добавить в словарь RU: «привет» → «здравствуй»?");
  await page.getByTestId("voice-learn").getByRole("button", { name: "Да" }).click();
  await expect(page.getByText("Добавлено в словарь")).toBeVisible();
  await expect(page.getByTestId("voice-learn")).toHaveCount(0);

  await openSettings();
  await expect(voiceSection().getByTestId("voice-dictionary")).toContainText("привет → здравствуй");
  await expect(voiceSection().getByTestId("voice-phrases-ru")).toHaveValue(/здравствуй/); // «Да» added a hint
  await voiceSection().getByRole("button", { name: "Убрать «привет»" }).click();
  await expect(voiceSection().getByTestId("voice-dictionary")).toContainText("Пока пусто");
  await expect(voiceSection().getByTestId("voice-phrases-ru")).not.toHaveValue(/здравствуй/); // and «Убрать» takes it back
});

test("the marks can be cleared and RU goes back to Azure", async () => {
  await compare().getByRole("button", { name: "Сбросить отметки" }).click();
  await expect(compare().getByTestId("voice-compare-apply")).toBeDisabled();
  await voiceSection().getByTestId("voice-engine-ru").selectOption("azure");
  await voiceSection().getByRole("button", { name: "Сохранить" }).last().click();
  await expect(page.getByText("Сохранено").first()).toBeVisible();
  await nav("AI-чат").click(); // leave and come back: the saved value is read again
  await openSettings();
  await expect(voiceSection().getByTestId("voice-engine-ru")).toHaveValue("azure");
});
