/**
 * CRM-2 end-to-end (D-75): lead statuses in the owner's colours and «Где теряем лиды»; a document template,
 * the checklist suggested on a case, marks and «истекает через N дн.»; universities and a commission in EUR
 * received at the CBU rates of its day, net of the partner; «Деньги» and the goal; the Excel export with
 * the PIN once more; F-49 «Вышла новая версия». Runs after phasecrm1 on the same server, so it uses its own
 * country (Франция) and counts only what it adds. Desktop, phone 390×844 and iPhone (WebKit).
 * Synthetic data only, phones +998 00 … (no such operator); the CBU rate is a fake (no network).
 */
import { expect, test, type Page } from "@playwright/test";
import { readFileSync, writeFileSync } from "node:fs";
import { NEW_PIN, PIN, expectNoHorizontalScroll, expectTargetsAtLeast44px, launchCodes, newPage } from "./helpers";

test.describe.configure({ mode: "serial" });
// WebKit on Windows is several times slower, more so late in the full run: triple the time there.
test.slow(({ browserName }) => browserName === "webkit", "slow WebKit on Windows");

let page: Page;
let pin = NEW_PIN;
const heading = () => page.getByRole("heading", { level: 1 });
const nav = (name: string) => page.getByRole("navigation").getByRole("link", { name, exact: true });
const NAME = "Синтетика Лид Два";
const STUDENT = "Синтетика Студент Два";

async function openCrm(tab?: string) {
  await nav("CRM").click();
  await expect(heading()).toHaveText("CRM", { timeout: 20_000 });
  if (tab) await page.getByRole("tab", { name: tab, exact: true }).click();
}

async function checkLayout() {
  await expectNoHorizontalScroll(page);
  await expectTargetsAtLeast44px(page);
}

async function newCase(name: string, phone: string, country: string, visaType: string, direction = "visa") {
  await openCrm("Дела");
  await page.getByTestId("crm-new-case").click();
  await page.getByTestId("crm-phone").fill(phone);
  await page.getByTestId("crm-name").fill(name);
  await page.getByTestId("crm-direction").selectOption(direction);
  await page.getByTestId("crm-visa-country").fill(country);
  await page.getByTestId("crm-visa-type").fill(visaType);
  await page.getByTestId("crm-create").click();
  await expect(heading()).toHaveText(name);
}

test.beforeAll(async ({ browser }, info) => {
  page = await newPage(browser, info);
});

test("pairs a device", async ({}, info) => {
  await page.goto(`/#launch=${launchCodes(info)[12]}`);
  const setup = page.getByRole("heading", { name: "Задайте PIN" });
  const login = page.getByRole("heading", { name: "Введите PIN" });
  await expect(setup.or(login)).toBeVisible();
  const pins = page.locator("input[type=password]");
  if (await setup.isVisible()) {
    pin = PIN;
    await pins.nth(0).fill(PIN);
    await pins.nth(1).fill(PIN);
    await page.getByRole("button", { name: "Задать PIN" }).click();
  } else {
    // the full run changed the PIN in phase1 (not on the iPhone server); a run of the CRM files alone did not
    for (const candidate of info.project.name === "iphone" ? [PIN, NEW_PIN] : [NEW_PIN, PIN]) {
      await pins.fill(candidate);
      await page.getByRole("button", { name: "Войти" }).click();
      const wrong = page.getByText("Неверный PIN");
      await expect(page.getByRole("heading", { name: /Добр/ }).or(wrong).first()).toBeVisible();
      if (!(await wrong.isVisible())) {
        pin = candidate;
        break;
      }
    }
  }
  await expect(heading()).toContainText(/Добр/);
});

test("the owner's lead statuses with their colours; «Boshqa viloyat» is «другой регион»", async () => {
  await openCrm("Статусы лидов");
  const rows = page.getByTestId("crm-lead-status-row");
  await expect(rows).toHaveCount(10);
  await expect(rows.first()).toContainText("O'ylab ko'radi");
  const region = rows.filter({ hasText: "Boshqa viloyat" });
  await expect(region).toContainText("другой регион");
  await expect(region.getByTestId("crm-lead-chip")).toHaveCSS("background-color", "rgb(19, 79, 92)");
  await checkLayout();
});

test("a document template for France", async () => {
  await openCrm("Шаблоны документов");
  await page.getByTestId("crm-template-add").click();
  await page.getByTestId("crm-template-country").fill("Франция");
  await page.getByTestId("crm-template-visa-type").fill("шенген");
  const titles = page.getByTestId("crm-template-item-title");
  await titles.nth(0).fill("Загранпаспорт");
  await page.getByTestId("crm-template-item-expiry").nth(0).check();
  await page.getByTestId("crm-template-item-add").click();
  await titles.nth(1).fill("Фото 3,5×4,5");
  await page.getByTestId("crm-template-item-add").click();
  await titles.nth(2).fill("Справка с работы");
  await page.getByTestId("crm-template-save").click();
  const france = page.getByTestId("crm-template").filter({ hasText: "Франция" });
  await expect(france).toContainText("пунктов: 3");
});

// F-56: a test of its own, so that on slow WebKit (F-45) creating and archiving do not share one time limit
test("the template for France goes to «Архив» and back", async () => {
  const france = page.getByTestId("crm-template").filter({ hasText: "Франция" });
  // remark 3: archiving asks first; «Вернуть из архива» works. The result is checked in the list,
  // not by the message that disappears after 3.5 s (on slow WebKit a step can take longer than that)
  await france.getByTestId("crm-template-archive").click();
  await expect(page.getByRole("dialog")).toContainText("Отправить шаблон в архив?");
  await page.getByRole("dialog").getByRole("button", { name: "В архив" }).click();
  await expect(france).toHaveCount(0); // gone from the list
  await page.getByTestId("crm-templates").getByRole("checkbox").check();
  await expect(france.getByTestId("crm-template-archive")).toHaveText("Вернуть из архива"); // in «Архив»
  await france.getByTestId("crm-template-archive").click();
  await expect(france).toHaveCount(0); // gone from «Архив»
  await page.getByTestId("crm-templates").getByRole("checkbox").uncheck();
  await expect(france).toHaveCount(1); // back in the list
  await expect(france.getByTestId("crm-template-archive")).toHaveText("В архив");
  await checkLayout();
});

test("the case gets the suggested checklist; marks, «истекает через N дн.», the summary", async () => {
  await newCase(NAME, "+998 00 000-00-21", "Франция", "шенген");
  await expect(page.getByTestId("crm-docs-suggestion")).toContainText("Франция · Виза · шенген");
  await page.getByTestId("crm-docs-apply-suggested").click();
  const docs = page.getByTestId("crm-doc");
  await expect(docs).toHaveCount(3);
  await expect(page.getByTestId("crm-docs-summary")).toContainText("0 из 3 обязательных");
  const passport = docs.filter({ hasText: "Загранпаспорт" });
  await passport.getByTestId("crm-doc-status").selectOption("present");
  const soon = new Date(Date.now() + 10 * 86_400_000);
  const iso = `${soon.getFullYear()}-${String(soon.getMonth() + 1).padStart(2, "0")}-${String(soon.getDate()).padStart(2, "0")}`;
  await passport.getByTestId("crm-doc-valid").fill(iso);
  await expect(passport.getByTestId("crm-doc-expiring")).toContainText(/истекает через (9|10|11) дн\./);
  await expect(page.getByTestId("crm-docs-summary")).toContainText("1 из 3 обязательных");

  // remark 4: a refused note stays visible but red and marked «не сохранено»
  const note = passport.getByTestId("crm-doc-note");
  await note.fill("паспорт AB1234567");
  await note.press("Tab");
  await expect(passport.getByTestId("crm-doc-note-error")).toContainText("Не сохранено");
  await expect(note).toHaveAttribute("aria-invalid", "true");
  await note.fill("принесёт в понедельник");
  await note.press("Tab");
  await expect(passport.getByTestId("crm-doc-note-error")).toHaveCount(0);
  await checkLayout();
});

test("a lead status on the case: the stage stays, the chip shows in the list and the report", async () => {
  await page.getByTestId("crm-lead-select").selectOption({ label: "Boshqa viloyat — другая область" });
  await page.getByTestId("crm-lead-save").click();
  await expect(page.getByTestId("crm-lead-block").getByTestId("crm-lead-chip")).toHaveText("Boshqa viloyat");
  await expect(page.getByTestId("crm-case-stage")).toContainText("1. Новое обращение");
  await expect(page.getByTestId("crm-history")).toContainText("Статус лида");

  await openCrm("Дела");
  await page.getByTestId("crm-filter-lead").selectOption({ label: "Boshqa viloyat" });
  await expect(page.getByTestId("crm-case")).toHaveCount(1);
  await expect(page.getByTestId("crm-case")).toContainText(NAME);
  await expect(page.getByTestId("crm-case").getByTestId("crm-docs-badge")).toContainText("Док. 1/3");

  await openCrm("Отчёты");
  await expect(page.getByTestId("crm-report-group")).toContainText("другой регион");
  await expect(page.getByTestId("crm-report-status")).toContainText("Boshqa viloyat");
  await checkLayout();
});

test("a university and a commission in EUR, received at the day's CBU rates minus the partner", async () => {
  await openCrm("Вузы");
  await expect(page.getByTestId("crm-owner-only")).toContainText("Видит только владелец");
  await page.getByTestId("crm-university-add").click();
  await page.getByTestId("crm-university-name").fill("Synthetic University");
  await expect(page.getByTestId("crm-university-form")).toContainText("Страна вуза"); // remark 5
  await page.getByTestId("crm-university-country").fill("Франция");
  await page.getByTestId("crm-university-percent").fill("120"); // remark 8: above 100 is refused out loud
  await expect(page.getByTestId("crm-university-percent-error")).toContainText("не больше 100");
  await expect(page.getByTestId("crm-university-save")).toBeDisabled();
  await page.getByTestId("crm-university-percent").fill("10");
  await page.getByTestId("crm-university-save").click();
  await expect(page.getByTestId("crm-university")).toContainText("10 %");

  await newCase(STUDENT, "+998 00 000-00-22", "Франция", "учебная", "study");
  await page.getByTestId("crm-commission-add").click();
  await page.getByTestId("crm-commission-university").selectOption({ label: "Synthetic University · Франция" });
  await page.getByTestId("crm-commission-tuition").fill("10 000");
  await page.getByTestId("crm-commission-tuition-currency").selectOption("EUR");
  await expect(page.getByTestId("crm-commission-computed")).toContainText("1 000 EUR");
  await page.getByTestId("crm-commission-partner").fill("Synthetic Platform");
  await page.getByTestId("crm-commission-save").click(); // remark 8: a name with «Без партнёра» is asked about
  await expect(page.getByTestId("crm-commission-no-share")).toContainText("Synthetic Platform");
  await expect(page.getByTestId("crm-commission-save")).toHaveText("Да, сохранить без доли партнёра");
  await page.getByTestId("crm-commission-partner-kind").selectOption("percent");
  await expect(page.getByTestId("crm-commission-no-share")).toHaveCount(0);
  await page.getByTestId("crm-commission-partner-value").fill("20");
  await page.getByTestId("crm-commission-save").click();
  await expect(page.getByTestId("crm-commission")).toContainText("1 000 EUR");
  await checkLayout();
});

test("receiving the commission: 1 000 EUR = 1 100 USD, 880 USD stay after the partner", async () => {
  await page.getByTestId("crm-commission-receive").click();
  await expect(page.getByTestId("crm-commission-rate")).toContainText("1 USD = 12");
  await page.getByTestId("crm-commission-receive-save").click();
  await expect(page.getByTestId("crm-commission-received")).toContainText("наша часть: 880 USD"); // remark 6
  // remark 7: a sum is never broken across lines
  const wrap = await page.getByTestId("crm-student-total").locator(".money-amount").first().evaluate((el) => getComputedStyle(el).whiteSpace);
  expect(wrap).toBe("nowrap");
  await expect(page.getByTestId("crm-student-total")).toContainText("880 USD");
  await checkLayout();
});

test("«Деньги»: the commission net of the partner, the goal from received money only", async () => {
  await openCrm("Деньги");
  await expect(page.getByTestId("crm-money-commissions")).toContainText("880 USD");
  await expect(page.getByTestId("crm-goal")).toContainText("1 000 000 USD");
  await page.getByTestId("crm-goal-edit").click();
  const today = new Date();
  await page.getByTestId("crm-goal-start").fill(`${today.getFullYear()}-01-01`);
  await page.getByTestId("crm-goal-save").click();
  await expect(page.getByTestId("crm-goal-progress")).toContainText(`с 01.01.${today.getFullYear()}`);
  await checkLayout();
});

test("the Excel export asks the PIN once more and downloads the file", async () => {
  await openCrm("Дела");
  await page.getByTestId("crm-export").click();
  await page.getByTestId("crm-export-pin").fill("000000");
  await page.getByTestId("crm-export-save").click();
  await expect(page.getByTestId("crm-error")).toContainText("Неверный PIN");
  await page.getByTestId("crm-export-pin").fill(pin);
  const download = page.waitForEvent("download");
  await page.getByTestId("crm-export-save").click();
  expect((await download).suggestedFilename()).toMatch(/^dreams-lidlar-\d{4}-\d{2}\.xlsx$/);
  await expect(page.getByTestId("crm-export-form")).toHaveCount(0);
});

/** After a reload the session is gone from memory: the PIN again. */
async function signInAgain() {
  await expect(page.getByRole("heading", { name: "Введите PIN" })).toBeVisible({ timeout: 20_000 });
  await page.locator("input[type=password]").fill(pin);
  await page.getByRole("button", { name: "Войти" }).click();
  await expect(page.getByRole("heading", { name: "Введите PIN" })).toHaveCount(0);
  await expect(heading()).toBeVisible();
}

test("F-49: a newer build on the laptop shows «Вышла новая версия»", async () => {
  // the laptop starts serving a «newer» build: the real file, through the real path (service worker too)
  const file = "dist/version.json";
  const original = readFileSync(file, "utf-8");
  try {
    writeFileSync(file, JSON.stringify({ build: "a-newer-build" }));
    await page.reload();
    await signInAgain();
    await expect(page.getByTestId("update-banner")).toContainText("Вышла новая версия JARVIS", { timeout: 20_000 });
  } finally {
    writeFileSync(file, original);
  }
  await page.getByTestId("update-reload").click();
  await signInAgain();
  await expect(page.getByTestId("update-banner")).toHaveCount(0);
});

test("the Journal: CRM-2 lines without names, phones or the university", async () => {
  await nav("Журнал").click();
  await expect(heading()).toHaveText("Журнал");
  await expect(page.getByText("CRM: выгрузка в Excel").first()).toBeVisible();
  await expect(page.getByText("CRM: комиссия вуза получена").first()).toBeVisible();
  const text = await page.locator("main").innerText();
  for (const value of [NAME, STUDENT, "000-00-21", "Synthetic University"]) expect(text).not.toContain(value);
});
