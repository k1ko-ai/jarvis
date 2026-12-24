/**
 * CRM-1 end-to-end (D-74): «CRM» in the menu after «AI-чат», the CG-1 banner; a manager; a new client and
 * case; the same phone typed another way is found (no duplicate); a passport number is refused; the case
 * through stages 1 → 9 with the decision at 8; payments in USD and UZS at the CBU rate, a missing rate typed
 * by hand; an overdue payment in «Долги» that leaves once received; consular fee apart; closing with a
 * reason (and «Другое» needs a comment), reopening; Journal lines without the client's name.
 * Desktop, phone 390×844 and iPhone (WebKit). Synthetic data only; the CBU rate is a fake (no network).
 */
import { expect, test, type Page } from "@playwright/test";
import { NEW_PIN, PIN, expectNoHorizontalScroll, expectTargetsAtLeast44px, launchCodes, newPage } from "./helpers";

test.describe.configure({ mode: "serial" });
// WebKit on Windows is several times slower, more so late in the full run: triple the time there.
test.slow(({ browserName }) => browserName === "webkit", "slow WebKit on Windows");

let page: Page;
const heading = () => page.getByRole("heading", { level: 1 });
const nav = (name: string) => page.getByRole("navigation").getByRole("link", { name, exact: true });
const modal = () => page.getByRole("dialog");
const NAME = "Синтетика Клиент Один";
const PHONE = "+998 90 000-00-11";

async function openCrm(tab?: string) {
  await nav("CRM").click();
  await expect(heading()).toHaveText("CRM", { timeout: 20_000 }); // the CRM screens load on first use (slow WebKit)
  if (tab) await page.getByRole("tab", { name: tab }).click();
}

/** WebKit may drop a date typed while the window is still opening: type it until the field shows it. */
async function fillDate(testId: string, value: string) {
  const field = page.getByTestId(testId);
  await expect(async () => {
    await field.fill(value);
    await expect(field).toHaveValue(value, { timeout: 1_000 });
  }).toPass();
}

async function checkLayout() {
  await expectNoHorizontalScroll(page);
  await expectTargetsAtLeast44px(page);
}

test.beforeAll(async ({ browser }, info) => {
  page = await newPage(browser, info);
});

test("pairs a device", async ({}, info) => {
  await page.goto(`/#launch=${launchCodes(info)[11]}`);
  const setup = page.getByRole("heading", { name: "Задайте PIN" });
  const login = page.getByRole("heading", { name: "Введите PIN" });
  await expect(setup.or(login)).toBeVisible();
  const pins = page.locator("input[type=password]");
  if (await setup.isVisible()) {
    await pins.nth(0).fill(PIN);
    await pins.nth(1).fill(PIN);
    await page.getByRole("button", { name: "Задать PIN" }).click();
  } else {
    // phase1 changes the PIN on the laptop and the phone; on the iPhone server phase3m keeps the first one
    await pins.fill(info.project.name === "iphone" ? PIN : NEW_PIN);
    await page.getByRole("button", { name: "Войти" }).click();
  }
  await expect(heading()).toContainText(/Добр/);
});

test("«CRM» comes right after «AI-чат»; every CRM screen says made-up data only", async () => {
  const labels = await page.locator("nav.sidenav .nav-link__label").allTextContents();
  expect(labels.indexOf("CRM")).toBe(labels.indexOf("AI-чат") + 1);
  await openCrm();
  await expect(page.getByTestId("crm-cg1")).toContainText("Только выдуманные данные");
  await expect(page.getByText("Дел пока нет")).toBeVisible();
  await expect(page.getByTestId("crm-new-case")).toHaveText("+ Дело");
  await checkLayout();
});

test("a manager is added on the «Менеджеры» tab", async () => {
  await openCrm("Менеджеры");
  await page.getByTestId("crm-manager-name").fill("Синтетика Менеджер");
  await page.getByTestId("crm-manager-add").click();
  await expect(page.getByTestId("crm-manager-row")).toContainText("Синтетика Менеджер");
  await checkLayout();
});

test("a new case with a new client; a passport number is refused and nothing is saved", async () => {
  await openCrm("Дела");
  await page.getByTestId("crm-new-case").click();
  await page.getByTestId("crm-phone").fill(PHONE);
  await page.getByTestId("crm-name").fill(NAME);
  await page.getByTestId("crm-client-note").fill("паспорт AB1234567");
  await page.getByTestId("crm-visa-country").fill("Германия");
  await page.getByTestId("crm-visa-type").fill("туристическая");
  await page.getByTestId("crm-manager").selectOption({ label: "Синтетика Менеджер" });
  await page.getByTestId("crm-price").fill("1 000");
  await checkLayout();
  await page.getByTestId("crm-create").click();
  await expect(page.getByTestId("crm-error")).toContainText("похоже на номер паспорта");
  await page.getByTestId("crm-client-note").fill("Синтетика: просит перезвонить вечером");
  await page.getByTestId("crm-create").click();
  await expect(page.getByTestId("crm-case-page")).toBeVisible();
  await expect(heading()).toHaveText(NAME);
  await expect(page.getByTestId("crm-case-stage")).toContainText("1. Новое обращение");
  await expect(page.getByTestId("crm-totals")).toContainText("1 000 USD");
  await expect(page.getByTestId("crm-cg1")).toBeVisible();
  await checkLayout();
});

test("the same phone typed another way finds the client: no second client is made", async () => {
  await openCrm("Дела");
  await page.getByTestId("crm-new-case").click();
  await page.getByTestId("crm-phone").fill("900000011");
  await expect(page.getByTestId("crm-duplicate")).toContainText(NAME);
  await expect(page.getByTestId("crm-create")).toBeDisabled();
  await page.getByTestId("crm-use-existing").click();
  await expect(page.getByTestId("crm-chosen-client")).toContainText(NAME);
  await page.getByTestId("crm-brand").selectOption("goforvisa");
  await page.getByTestId("crm-visa-country").fill("Италия");
  await page.getByTestId("crm-visa-type").fill("учебная");
  await page.getByTestId("crm-create").click();
  await expect(page.getByTestId("crm-case-page")).toBeVisible();
  await openCrm("Клиенты");
  await expect(page.getByTestId("crm-client")).toHaveCount(1);
  await expect(page.getByTestId("crm-client")).toContainText("дел: 2");
});

test("the case goes through stages 1 → 9; at 8 the decision is asked", async () => {
  await openCrm("Дела");
  await page.getByTestId("crm-filter-brand").selectOption("dreams");
  await expect(page.getByTestId("crm-case")).toHaveCount(1);
  await page.getByTestId("crm-stage-1").getByRole("link", { name: NAME }).click();
  await expect(page.getByTestId("crm-case-page")).toContainText("Германия · туристическая");
  for (let stage = 2; stage <= 7; stage++) {
    await page.getByTestId("crm-next-stage").click();
    await expect(page.getByTestId("crm-case-stage").getByRole("heading")).toContainText(`${stage}.`);
  }
  await page.getByTestId("crm-next-stage").click();
  await expect(modal()).toBeVisible();
  await expect(page.getByTestId("crm-outcome-save")).toBeDisabled();
  await page.getByTestId("crm-outcome").selectOption("visa");
  await page.getByTestId("crm-outcome-save").click();
  await expect(page.getByTestId("crm-case-stage").getByRole("heading")).toContainText("8. Решение получено · Виза выдана");
  // back one stage and forward again: both in the history
  await page.getByTestId("crm-set-stage-7").click();
  await expect(page.getByTestId("crm-case-stage").getByRole("heading")).toContainText("7. Ожидание решения");
  await page.getByTestId("crm-set-stage-8").click();
  await page.getByTestId("crm-outcome").selectOption("visa");
  await page.getByTestId("crm-outcome-save").click();
  // the decision is known: stage 9 needs no question
  await page.getByTestId("crm-next-stage").click();
  await expect(page.getByTestId("crm-case-stage").getByRole("heading")).toContainText("9. Просьба об отзыве и рекомендации · Виза выдана");
  await expect(page.getByTestId("crm-history")).toContainText("8 → 7. Ожидание решения");
  await expect(page.getByTestId("crm-history")).toContainText("7 → 8. Решение получено · Виза выдана");
  await expect(page.getByTestId("crm-history")).toContainText("Дело создано");
  await expect(page.getByTestId("crm-history")).toContainText("владелец");
  await checkLayout();
});

test("payments: an overdue one shows in «Долги»; the consular fee apart", async () => {
  const add = async (kind: string, amount: string, currency: string, due: string) => {
    await page.getByTestId("crm-add-payment").click();
    await page.getByTestId("crm-payment-kind").selectOption(kind);
    await page.getByTestId("crm-payment-amount").fill(amount);
    await page.getByTestId("crm-payment-currency").selectOption(currency);
    await fillDate("crm-payment-due", due);
    await page.getByTestId("crm-payment-save").click();
    await expect(modal()).toBeHidden();
  };
  await add("service", "600", "USD", "2026-01-15");
  await add("service", "2 000 000", "UZS", "2026-01-20");
  await add("consular_fee", "80", "USD", "2099-01-01");
  await expect(page.getByTestId("crm-payment")).toHaveCount(3);
  await expect(page.getByTestId("crm-total-expected")).toContainText("600 USD + 2 000 000 UZS");

  await openCrm("Долги");
  await expect(page.getByTestId("crm-debts-overdue").getByTestId("crm-debt")).toHaveCount(2);
  await expect(page.getByTestId("crm-debts-overdue")).toContainText(NAME);
  await expect(page.getByTestId("crm-debts-consular")).toContainText("80 USD");
  await checkLayout();
  await page.getByTestId("crm-debts-overdue").getByRole("link", { name: NAME }).first().click();
  await expect(heading()).toHaveText(NAME);
});

test("receiving: USD needs no rate; UZS is counted at the CBU rate of its day, or not at all without one", async () => {
  // USD: no rate needed
  await page.getByTestId("crm-payment").filter({ hasText: "600 USD" }).getByTestId("crm-receive").click();
  await expect(page.getByTestId("crm-rate-cbu")).toHaveCount(0);
  await page.getByTestId("crm-receive-save").click();
  await expect(page.getByTestId("crm-payment").filter({ hasText: "600 USD" }).getByTestId("crm-payment-received")).toBeVisible();

  // UZS on 1 January: the CBU rate is not to be had — the owner types it, it is marked as typed
  await page.getByTestId("crm-payment").filter({ hasText: "2 000 000 UZS" }).getByTestId("crm-receive").click();
  await fillDate("crm-receive-date", "2026-01-01");
  await expect(page.getByTestId("crm-rate-unavailable")).toContainText("Курс ЦБ на 01.01.2026 получить не удалось");
  await expect(page.getByTestId("crm-receive-save")).toBeDisabled();
  // another day: the CBU rate of that day is shown and used
  await fillDate("crm-receive-date", "2026-01-20");
  await expect(page.getByTestId("crm-rate-cbu")).toContainText("Курс ЦБ на 20.01.2026: 12");
  await page.getByTestId("crm-receive-save").click();
  const uzs = page.getByTestId("crm-payment").filter({ hasText: "2 000 000 UZS" });
  await expect(uzs).toContainText("курс ЦБ 12");
  await expect(page.getByTestId("crm-balance")).toContainText("234,32 USD");
});

test("a rate typed by hand is marked so; received payments leave «Долги»", async () => {
  const uzs = page.getByTestId("crm-payment").filter({ hasText: "2 000 000 UZS" });
  // undo, then receive on 1 January with the typed rate
  await uzs.getByTestId("crm-unreceive").click();
  await uzs.getByTestId("crm-receive").click();
  await fillDate("crm-receive-date", "2026-01-01");
  await page.getByTestId("crm-rate-input").fill("12 500");
  await page.getByTestId("crm-receive-save").click();
  await expect(uzs).toContainText("введён вручную");
  await expect(page.getByTestId("crm-balance")).toContainText("240 USD");
  await checkLayout();

  await openCrm("Долги");
  await expect(page.getByTestId("crm-debts-overdue").getByTestId("crm-debt")).toHaveCount(0);
  await expect(page.getByTestId("crm-debts-consular").getByTestId("crm-debt")).toHaveCount(1);
});

// Owner remarks 2026-12-24, in three short steps (WebKit on Windows is slow: F-45 — no higher limits).
test("remarks 1–2: a payment above the price is questioned, then fixed with a history line", async () => {
  await page.getByTestId("crm-debts-consular").getByRole("link", { name: NAME }).click();
  await expect(heading()).toHaveText(NAME);
  // 12 000 000 USD against a price of 1 000 USD: asked before it is saved
  await page.getByTestId("crm-add-payment").click();
  await page.getByTestId("crm-payment-amount").fill("12 000 000");
  await page.getByTestId("crm-payment-currency").selectOption("USD");
  await fillDate("crm-payment-due", "2026-01-25");
  await expect(page.getByTestId("crm-big-amount")).toContainText("больше цены дела (1 000 USD)");
  await expect(page.getByTestId("crm-payment-save")).toBeDisabled();
  await page.getByTestId("crm-big-amount-yes").click();
  await page.getByTestId("crm-payment-save").click();
  await expect(modal()).toBeHidden();
  // …then fixed to UZS: the history keeps both amounts
  const wrong = page.getByTestId("crm-payment").filter({ hasText: "12 000 000 USD" });
  await wrong.getByTestId("crm-payment-edit").click();
  await page.getByTestId("crm-payment-currency").selectOption("UZS");
  await expect(page.getByTestId("crm-big-amount")).toHaveCount(0);
  await page.getByTestId("crm-payment-save").click();
  await expect(modal()).toBeHidden();
  await expect(page.getByTestId("crm-history")).toContainText("Оплата изменена · Оплата услуг 12 000 000 USD → 12 000 000 UZS");
});

test("remarks 1, 3: a payment entered by mistake is deleted; receiving above the balance is asked, then «Переплата»", async () => {
  // a payment entered by mistake is deleted, with a trace
  await page.getByTestId("crm-add-payment").click();
  await page.getByTestId("crm-payment-label").fill("Ошибка");
  await page.getByTestId("crm-payment-amount").fill("5");
  await page.getByTestId("crm-payment-save").click();
  await expect(modal()).toBeHidden();
  await page.getByTestId("crm-payment").filter({ hasText: "Ошибка" }).getByTestId("crm-payment-delete").click();
  await modal().getByRole("button", { name: "Удалить" }).click();
  await expect(page.getByTestId("crm-payment").filter({ hasText: "Ошибка" })).toHaveCount(0);
  await expect(page.getByTestId("crm-history")).toContainText("Оплата удалена · Оплата услуг 5 USD");
  // receiving more than is left asks first, then shows «Переплата»
  const uzs = page.getByTestId("crm-payment").filter({ hasText: "12 000 000 UZS" });
  await uzs.getByTestId("crm-receive").click();
  await fillDate("crm-receive-date", "2026-01-20");
  await expect(page.getByTestId("crm-overpay")).toContainText("остатка по делу (240 USD)");
  await expect(page.getByTestId("crm-receive-save")).toBeDisabled();
  await page.getByTestId("crm-overpay-yes").click();
  await page.getByTestId("crm-receive-save").click();
  await expect(page.getByTestId("crm-balance")).toContainText("Переплата 754,11 USD");
  await expect(uzs).toContainText("получено 20.01.2026");
});

test("remark 4: no debt on an overpaid case; an overdue consular fee is marked", async () => {
  // an overdue service payment of an overpaid case is no debt; an overdue consular fee is marked
  for (const [kind, amount, due] of [["service", "50", "2026-01-10"], ["consular_fee", "30", "2026-01-05"]]) {
    await page.getByTestId("crm-add-payment").click();
    await page.getByTestId("crm-payment-kind").selectOption(kind);
    await page.getByTestId("crm-payment-amount").fill(amount);
    await fillDate("crm-payment-due", due);
    await page.getByTestId("crm-payment-save").click();
    await expect(modal()).toBeHidden();
  }
  await openCrm("Долги");
  await expect(page.getByTestId("crm-debts-overdue").getByTestId("crm-debt")).toHaveCount(0);
  await expect(page.getByTestId("crm-consular-overdue")).toContainText("срок 05.01.2026");
  await checkLayout();
});

test("closing needs a reason; «Другое» needs a comment; a closed case can be reopened", async () => {
  await openCrm("Дела");
  await page.getByTestId("crm-stage-1").getByRole("link", { name: NAME }).click();
  await page.getByTestId("crm-close").click();
  await expect(page.getByTestId("crm-close-save")).toBeDisabled();
  await page.getByTestId("crm-reason").selectOption("other");
  await expect(page.getByTestId("crm-close-save")).toBeDisabled();
  await page.getByTestId("crm-reason").selectOption("expensive");
  await page.getByTestId("crm-close-save").click();
  await expect(page.getByTestId("crm-close-info")).toContainText("закрыто на этапе 1 · Дорого");
  await expect(page.getByTestId("crm-next-stage")).toHaveCount(0);
  await openCrm("Дела");
  await expect(page.getByTestId("crm-stage-1")).toHaveCount(0);
  await page.getByTestId("crm-show-closed").check();
  await expect(page.getByTestId("crm-case")).toContainText("Дорого");
  await page.getByTestId("crm-case").getByRole("link", { name: NAME }).click();
  await page.getByTestId("crm-reopen").click();
  await expect(page.getByTestId("crm-next-stage")).toBeVisible();
});

test("the Journal shows CRM changes without the client's name or phone", async () => {
  await nav("Журнал").click();
  await expect(heading()).toHaveText("Журнал");
  await expect(page.getByText("CRM: этап дела").first()).toBeVisible();
  await expect(page.getByText("7 → 8. Решение получено · Виза выдана").first()).toBeVisible();
  await expect(page.getByText("CRM: курс введён вручную")).toBeVisible();
  await expect(page.getByText("CRM: значение не сохранено")).toBeVisible();
  await expect(page.getByText("CRM: оплата удалена")).toBeVisible();
  const text = await page.locator("main").innerText();
  expect(text).not.toContain(NAME);
  expect(text).not.toContain("000-00-11");
  expect(text).not.toContain("AB1234567");
});
