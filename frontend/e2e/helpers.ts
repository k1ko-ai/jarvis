import { expect, type Browser, type Locator, type Page, type TestInfo } from "@playwright/test";
import { readFileSync } from "node:fs";

export const PIN = "482915";
export const NEW_PIN = "135790";

export function launchCodes(info: TestInfo): string[] {
  const dir = info.project.metadata.dataDir as string;
  return readFileSync(`${dir}/launch-codes.txt`, "utf-8").split("\n").filter(Boolean);
}

export async function newPage(browser: Browser, info: TestInfo): Promise<Page> {
  const { baseURL, viewport, isMobile, hasTouch, userAgent, deviceScaleFactor } = info.project.use;
  const context = await browser.newContext({ baseURL, viewport, isMobile, hasTouch, userAgent, deviceScaleFactor });
  return context.newPage();
}

/** Accessible-ish name used both when clicking and when sweeping for unexercised controls. */
function controlName(el: Element): string {
  const label = el.getAttribute("aria-label");
  if (label) return label;
  if (el.tagName === "SELECT") return el.closest("label")?.querySelector("span")?.textContent?.trim() ?? "select";
  return (el.textContent ?? "").replace(/\s+/g, " ").trim() || el.getAttribute("title") || "?";
}

export async function nameOf(locator: Locator): Promise<string> {
  return locator.evaluate(controlName);
}

/**
 * Tracks every control the suite operates. At the end, `expectAllExercised` lists the
 * visible buttons, links and selects on each screen and fails on any the suite never used:
 * acceptance criterion 8 ("every visible button has a working effect").
 */
export class Coverage {
  readonly used = new Set<string>();

  async click(locator: Locator): Promise<void> {
    await expect(locator).toBeVisible();
    this.used.add(await nameOf(locator));
    await locator.click();
  }

  async select(locator: Locator, value: string | { label: string }): Promise<void> {
    await expect(locator).toBeVisible();
    this.used.add(await nameOf(locator));
    await locator.selectOption(value);
  }

  async unexercised(page: Page): Promise<string[]> {
    const controls = page.locator("main button:visible, main a[href]:visible, main select:visible, header button:visible, header select:visible, nav a:visible");
    // One pass in the page: a re-render between listing and reading cannot leave a stale handle.
    // Same naming rule as controlName (a page function cannot call helpers from this file).
    const found = await controls.evaluateAll((els) =>
      els.map((el) => {
        const label = el.getAttribute("aria-label");
        if (label) return label;
        if (el.tagName === "SELECT") return el.closest("label")?.querySelector("span")?.textContent?.trim() ?? "select";
        return (el.textContent ?? "").replace(/\s+/g, " ").trim() || el.getAttribute("title") || "?";
      }),
    );
    const names = new Set(found);
    return [...names].filter((name) => !this.used.has(name));
  }
}

/**
 * Phase 3V: the voice controls are exercised in phase3v.spec.ts, not in the older suites' sweeps.
 * Their names depend on state that loads late (key set or not), so every name they can have is
 * listed here instead of being read from the page.
 */
const VOICE_CONTROL_NAMES = [
  "Говорить", "Остановить запись", "Озвучить", "Стоп", "Загрузка…",
  "Голос не настроен: Настройки → Голос", "Голос выключен в пространстве с данными клиентов",
  "Включена экстренная остановка", "Проверить соединение", "Прослушать",
  "Голос: русский", "Голос: узбекский", "Голос: английский",
  // F-11: the recording language switch next to the microphone
  "Язык записи: русский (нажмите, чтобы сменить)", "Язык записи: узбекский (нажмите, чтобы сменить)",
  "Язык записи: английский (нажмите, чтобы сменить)", "Язык записи: автоопределение (нажмите, чтобы сменить)",
  "Говорить · нужна связь с ноутбуком",
  // Phase 3V-2: a test per engine, the main engine per language, the comparison, correction, dictionary
  "Проверить Azure", "Проверить OpenAI", "Проверить ElevenLabs",
  "Основной сервис: русский", "Основной сервис: узбекский", "Основной сервис: английский",
  "Фраза на", "🎙︎ Записать фразу", "■ Стоп и сравнить", "Распознаю…", "Лучше всех",
  "Применить: лучший — основной", "Сбросить отметки", "Исходный текст", "Вернуть исходный",
  // Phase 3V-3: «Разговор» and its settings, exercised in phase3v3.spec.ts
  "Разговор", "Модель разговора", "Голос разговора", "Закончить", "Открыть текст разговора",
];

export function skipVoiceControls(cov: Coverage): void {
  VOICE_CONTROL_NAMES.forEach((name) => cov.used.add(name));
}

export async function expectTargetsAtLeast44px(page: Page): Promise<void> {
  const small = await page
    .locator("button:visible, a.btn:visible, a.nav-link:visible, select:visible, input:visible")
    .evaluateAll((els) =>
      els
        .filter((el) => (el as HTMLInputElement).type !== "checkbox" && (el as HTMLInputElement).type !== "color")
        .map((el) => ({ el, r: el.getBoundingClientRect() }))
        // A toast that closes while the list is read is already gone (0×0): not a target any more.
        .filter(({ el, r }) => el.isConnected && (r.width > 0 || r.height > 0))
        .filter(({ r }) => r.height < 43.5)
        .map(({ el, r }) => `${el.tagName} "${(el.textContent ?? el.getAttribute("aria-label") ?? "").trim()}" ${Math.round(r.height)}px`),
    );
  expect(small, "touch targets below 44 px").toEqual([]);
  await expectInputsAtLeast16px(page);
}

/** F-7: iOS zooms the page in when a field with text under 16 px gets focus, and it stays zoomed. */
export async function expectInputsAtLeast16px(page: Page): Promise<void> {
  const small = await page
    .locator("input:visible, select:visible, textarea:visible")
    .evaluateAll((els) =>
      els
        .filter((el) => !["checkbox", "radio", "color", "range", "file"].includes((el as HTMLInputElement).type))
        .map((el) => ({ el, size: parseFloat(getComputedStyle(el).fontSize) }))
        .filter(({ size }) => size < 16)
        .map(({ el, size }) => `${el.tagName} ${(el as HTMLInputElement).type || ""} "${el.getAttribute("aria-label") ?? el.getAttribute("name") ?? ""}" ${size}px`),
    );
  expect(small, "fields with text under 16 px (iOS zooms in on focus)").toEqual([]);
}

export async function expectNoHorizontalScroll(page: Page): Promise<void> {
  const report = await page.evaluate(() => {
    const overflow = document.documentElement.scrollWidth - window.innerWidth;
    const culprits = [...document.querySelectorAll("body *")]
      .filter((el) => el.getBoundingClientRect().right > window.innerWidth + 0.5)
      .slice(0, 5)
      .map((el) => `${el.tagName}.${(el as HTMLElement).className} right=${Math.round(el.getBoundingClientRect().right)}`);
    return { overflow, culprits };
  });
  expect(report.overflow, `page wider than the viewport: ${report.culprits.join("; ")}`).toBeLessThanOrEqual(0);
}

export function localDateTime(offsetDays: number, hour = 10): string {
  const d = new Date();
  d.setDate(d.getDate() + offsetDays);
  d.setHours(hour, 0, 0, 0);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}
