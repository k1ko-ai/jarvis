/**
 * CRM-1 (D-74): one case — client, stage 1–9 with history, closing with a reason, payments in USD/UZS.
 * A UZS payment is received at the CBU rate of its day; when that rate cannot be got the owner types it
 * (never an older rate silently).
 */
import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { useQuery } from "@tanstack/react-query";
import { Link, useParams } from "react-router-dom";
import { ApiError } from "../../api/client";
import {
  BRANDS, CLOSE_REASONS, CURRENCIES, DIRECTIONS, STAGES, crmApi, formatDate, formatDateTime, formatMoney, inPriceCurrency,
  sumText, toMinor,
  useCase, useCrmMeta, useCrmMutation, type Case, type CaseEvent, type Currency, type LeadStatus, type Payment, type PaymentKind,
} from "../../api/crm";
import { ConfirmDialog, Modal } from "../../components/Modal";
import { useToast } from "../../components/Toasts";
import { CgBanner, StageName, useCrmError } from "./CrmPage";
import { CaseDocs } from "./CrmDocs";
import { LeadStatusBlock } from "./CrmLeads";
import { StudyBlock } from "./CrmMoney";
import { Money } from "./Money";

export default function CrmCasePage() {
  const { t } = useTranslation();
  const { id } = useParams();
  const found = useCase(id);
  const crmError = useCrmError();
  const item = found.data;
  return (
    <div className="page crm" data-testid="crm-case-page">
      <p className="small"><Link className="link" to="/crm">← {t("crm.tabs.cases")}</Link></p>
      <CgBanner />
      {found.isLoading && <p className="muted">{t("app.loading")}</p>}
      {found.isError && <p className="form-error" role="alert">{crmError(found.error)}</p>}
      {item && <CaseCard item={item} />}
    </div>
  );
}

function CaseCard({ item }: { item: Case }) {
  const { t } = useTranslation();
  const [dialog, setDialog] = useState<null | "edit" | "stage" | "close" | "payment">(null);
  const [target, setTarget] = useState(8);
  const [receiving, setReceiving] = useState<Payment | null>(null);
  const [editing, setEditing] = useState<Payment | null>(null);
  const [deleting, setDeleting] = useState<Payment | null>(null);
  const toast = useToast();
  const crmError = useCrmError();
  const reopen = useCrmMutation(() => crmApi.reopen(item.id));
  const stage = useCrmMutation((next: number) => crmApi.setStage(item.id, next));
  const unreceive = useCrmMutation((paymentId: string) => crmApi.unreceive(paymentId));
  const remove = useCrmMutation((paymentId: string) => crmApi.deletePayment(paymentId));
  const client = item.client;
  const onError = (e: unknown) => toast.show(crmError(e), "error");

  function goTo(next: number) {
    if (next >= 8 && !item.outcome) {
      setTarget(next);
      setDialog("stage");
    }
    else stage.mutate(next, { onError });
  }

  return (
    <>
      <h1 className="page__title">
        {item.client_name}
        {item.closed && <span className="tag tag--quiet" data-testid="crm-case-closed">{t("crm.closed")}</span>}
      </h1>
      <section className="panel">
        <dl className="kv">
          <dt>{t("crm.fields.phone")}</dt>
          <dd><a className="link" href={`tel:${item.client_phone.replace(/[^\d+]/g, "")}`}>{item.client_phone}</a> · <Link className="link" to={`/crm/clients/${item.client_id}`}>{t("crm.openClient")}</Link></dd>
          {client && <><dt>{t("crm.fields.language")}</dt><dd>{client.language.toUpperCase()} · {t(`crm.sources.${client.source}`)}</dd></>}
          <dt>{t("crm.fields.brand")}</dt><dd>{t(`crm.brands.${item.brand}`)} · {t(`crm.directions.${item.direction}`)}</dd>
          <dt>{t("crm.fields.visa_country")}</dt><dd>{item.visa_country} · {item.visa_type}</dd>
          <dt>{t("crm.fields.manager_id")}</dt><dd>{item.manager_name ?? t("crm.noManager")}</dd>
          <dt>{t("crm.fields.note")}</dt><dd>{item.note || "—"}</dd>
        </dl>
        <div className="actions-row">
          <button type="button" className="btn" onClick={() => setDialog("edit")} data-testid="crm-case-edit">{t("crm.edit")}</button>
        </div>
      </section>

      <section className="panel stack" data-testid="crm-case-stage">
        <h2>{t("crm.fields.stage")}: <StageName stage={item.stage} />{item.outcome && ` · ${t(`crm.outcomes.${item.outcome}`)}`}</h2>
        {item.closed ? (
          <>
            <p className="banner banner--warn" data-testid="crm-close-info">
              {t("crm.closedAt", { stage: item.closed_stage })} · {t(`crm.reasons.${item.close_reason}`)}
              {item.close_comment ? ` · ${item.close_comment}` : ""}
            </p>
            <div className="actions-row">
              <button type="button" className="btn" disabled={reopen.isPending} onClick={() => reopen.mutate(undefined, { onError })} data-testid="crm-reopen">{t("crm.reopen")}</button>
            </div>
          </>
        ) : (
          <>
            <div className="actions-row">
              {item.stage < 9 && (
                <button type="button" className="btn btn--primary" disabled={stage.isPending} onClick={() => goTo(item.stage + 1)} data-testid="crm-next-stage">
                  {t("crm.nextStage", { stage: t(`crm.stages.${item.stage + 1}`) })}
                </button>
              )}
              <button type="button" className="btn btn--ghost" onClick={() => setDialog("close")} data-testid="crm-close">{t("crm.close")}</button>
            </div>
            <ol className="crm-stages">
              {STAGES.map((s) => (
                <li key={s}>
                  <button
                    type="button" className="chip" aria-selected={s === item.stage} aria-current={s === item.stage ? "step" : undefined}
                    disabled={stage.isPending || s === item.stage} onClick={() => goTo(s)} data-testid={`crm-set-stage-${s}`}
                  >
                    {s}. {t(`crm.stages.${s}`)}
                  </button>
                </li>
              ))}
            </ol>
          </>
        )}
      </section>

      <LeadStatusBlock key={`${item.lead_status_id}-${item.call_date}`} item={item} />

      <CaseDocs item={item} />

      <section className="panel stack" data-testid="crm-payments">
        <h2>{t("crm.payments")}</h2>
        <Totals item={item} />
        <ul className="mini-list">
          {(item.payments ?? []).map((p) => (
            <li key={p.id} className="crm-case" data-testid="crm-payment">
              <span>
                <strong><Money minor={p.amount_minor} currency={p.currency} /></strong> · {p.label}
                {p.kind === "consular_fee" && <span className="tag tag--quiet">{t("crm.kinds.consular_fee")}</span>}
              </span>
              <span className="mini-list__meta">
                {p.status === "received"
                  ? <span data-testid="crm-payment-received">{t("crm.receivedOn", { date: formatDate(p.received_date) })}{p.usd_rate && ` · ${rateText(t, p)}`}</span>
                  : t("crm.expectedBy", { date: formatDate(p.due_date) })}
              </span>
              <span className="actions-row">
                {p.status === "expected" ? (
                  <>
                    <button type="button" className="btn btn--small" onClick={() => setReceiving(p)} data-testid="crm-receive">{t("crm.markReceived")}</button>
                    <button type="button" className="btn btn--small btn--ghost" onClick={() => setEditing(p)} data-testid="crm-payment-edit">{t("crm.edit")}</button>
                    <button type="button" className="btn btn--small btn--ghost-danger" onClick={() => setDeleting(p)} data-testid="crm-payment-delete">{t("app.delete")}</button>
                  </>
                ) : (
                  <button type="button" className="link-btn" disabled={unreceive.isPending} onClick={() => unreceive.mutate(p.id, { onError })} data-testid="crm-unreceive">{t("crm.unreceive")}</button>
                )}
              </span>
            </li>
          ))}
        </ul>
        <div className="actions-row">
          <button type="button" className="btn" onClick={() => setDialog("payment")} data-testid="crm-add-payment">{t("crm.addPayment")}</button>
        </div>
      </section>

      {item.secret && item.direction === "study" && <StudyBlock item={item} />}

      <section className="panel">
        <h2>{t("crm.history")}</h2>
        <ul className="mini-list" data-testid="crm-history">
          {(item.events ?? []).slice().reverse().map((e, index) => <EventRow key={index} event={e} />)}
        </ul>
      </section>

      {dialog === "edit" && <EditCaseDialog item={item} onClose={() => setDialog(null)} />}
      {dialog === "stage" && <OutcomeDialog item={item} initial={target} onClose={() => setDialog(null)} />}
      {dialog === "close" && <CloseDialog item={item} onClose={() => setDialog(null)} />}
      {dialog === "payment" && <PaymentDialog item={item} onClose={() => setDialog(null)} />}
      {editing && <PaymentDialog item={item} payment={editing} onClose={() => setEditing(null)} />}
      {receiving && <ReceiveDialog item={item} payment={receiving} onClose={() => setReceiving(null)} />}
      {deleting && (
        <ConfirmDialog
          title={t("crm.deletePaymentTitle")}
          text={t("crm.deletePaymentText", { amount: formatMoney(deleting.amount_minor, deleting.currency), label: deleting.label })}
          confirmLabel={t("app.delete")} danger busy={remove.isPending}
          onClose={() => setDeleting(null)}
          onConfirm={() => remove.mutate(deleting.id, { onError, onSettled: () => setDeleting(null) })}
        />
      )}
    </>
  );
}

type T = ReturnType<typeof useTranslation>["t"];

function rateText(t: T, p: Payment): string {
  const rate = Number(p.usd_rate).toLocaleString("ru-RU", { maximumFractionDigits: 2 });
  return p.rate_source === "manual"
    ? t("crm.rateManual", { rate })
    : t("crm.rateCbu", { rate, date: formatDate(p.rate_date) });
}

function Totals({ item }: { item: Case }) {
  const { t } = useTranslation();
  const totals = item.totals;
  return (
    <dl className="kv" data-testid="crm-totals">
      <dt>{t("crm.fields.price_minor")}</dt>
      <dd>{totals.price_minor !== null && totals.price_currency ? <Money minor={totals.price_minor} currency={totals.price_currency} /> : t("crm.noPrice")}</dd>
      <dt>{t("crm.received")}</dt>
      <dd data-testid="crm-total-received">
        {sumText(totals.received)}
        {totals.price_currency === "USD" && totals.received.UZS ? ` ≈ ${formatMoney(totals.received_usd_minor, "USD")}` : ""}
      </dd>
      <dt>{t("crm.expected")}</dt><dd data-testid="crm-total-expected">{sumText(totals.expected)}</dd>
      {totals.balance_minor !== null && totals.price_currency && (
        <>
          <dt>{totals.balance_minor < 0 ? t("crm.overpaid") : t("crm.balance")}</dt>
          <dd data-testid="crm-balance">
            <strong>{totals.balance_minor < 0 ? t("crm.overpaidSum", { amount: formatMoney(-totals.balance_minor, totals.price_currency) }) : <Money minor={totals.balance_minor} currency={totals.price_currency} />}</strong>
            {totals.balance_mixed && <span className="small muted"> · {t("crm.balanceMixed")}</span>}
          </dd>
        </>
      )}
      <dt>{t("crm.kinds.consular_fee")}</dt>
      <dd data-testid="crm-total-consular">{t("crm.consularLine", { received: sumText(totals.consular_received), expected: sumText(totals.consular_expected) })}</dd>
    </dl>
  );
}

function leadNote(t: T, data: Record<string, unknown>, statuses: LeadStatus[]): string {
  const name = (id: unknown) => statuses.find((s) => s.id === id)?.name ?? t("crm2.noLeadStatus");
  const day = typeof data.call_date === "string" ? ` · ${t("crm2.calledOn", { date: formatDate(data.call_date) })}` : "";
  return `${name(data.from)} → ${name(data.to)}${day}`;
}

function EventRow({ event }: { event: CaseEvent }) {
  const { t } = useTranslation();
  const statuses = useCrmMeta().data?.lead_statuses ?? [];
  const data = event.data ?? {};
  let text = t(`crm.events.${event.kind}`, { defaultValue: event.kind });
  if (event.kind === "stage") text = `${event.from_stage} → ${event.to_stage}. ${t(`crm.stages.${event.to_stage}`)}`;
  if (event.kind === "stage" && typeof data.outcome === "string") text += ` · ${t(`crm.outcomes.${data.outcome}`)}`;
  if (event.kind === "closed" && typeof data.reason === "string") text += ` · ${t(`crm.reasons.${data.reason}`)}`;
  if (event.kind === "payment" && typeof data.kind === "string") text += ` · ${t(`crm.kinds.${data.kind}`)}`;
  if (event.kind.startsWith("payment_")) text += ` · ${paymentNote(t, data)}`;
  if (event.kind === "lead_status") text += ` · ${leadNote(t, data, statuses)}`;
  if (event.kind === "docs_applied" && typeof data.added === "number") text += ` · ${t("crm2.added", { count: data.added })}`;
  if (event.kind === "doc_updated" && typeof data.status === "string") text += ` · ${t(`crm2.docStatuses.${data.status}`)}`;
  return (
    <li>
      <span>{text}</span>
      <span className="mini-list__meta">{formatDateTime(event.ts)} · {t(`crm.actors.${event.actor}`, { defaultValue: event.actor })}</span>
    </li>
  );
}

/** «Оплата услуг 12 000 000 USD → 12 000 000 UZS» from a history line (kind, amounts, never a name). */
export function paymentNote(t: T, data: Record<string, unknown>): string {
  const money = (d: Record<string, unknown>) =>
    typeof d.amount_minor === "number" && typeof d.currency === "string" ? formatMoney(d.amount_minor, d.currency) : "";
  const kind = typeof data.kind === "string" ? t(`crm.kinds.${data.kind}`) : "";
  const before = data.before && typeof data.before === "object" ? (data.before as Record<string, unknown>) : null;
  const dueChanged = before && before.due_date !== data.due_date ? ` · ${formatDate(String(before.due_date))} → ${formatDate(String(data.due_date))}` : "";
  return before ? `${kind} ${money(before)} → ${money(data)}${dueChanged}` : `${kind} ${money(data)}`;
}

// ------------------------------------------------------------------ dialogs

function useSubmit<A>(run: (args: A) => Promise<unknown>, onClose: () => void) {
  const crmError = useCrmError();
  const [error, setError] = useState<string | null>(null);
  async function submit(args: A) {
    setError(null);
    try {
      await run(args);
      onClose();
    } catch (e) {
      setError(crmError(e));
    }
  }
  return { error, submit };
}

function OutcomeDialog({ item, initial, onClose }: { item: Case; initial: number; onClose(): void }) {
  const { t } = useTranslation();
  const [stage, setStage] = useState(initial);
  const [outcome, setOutcome] = useState<string>(item.outcome ?? "");
  const save = useCrmMutation(() => crmApi.setStage(item.id, stage, outcome));
  const { error, submit } = useSubmit(() => save.mutateAsync(undefined), onClose);
  return (
    <Modal title={t("crm.outcomeTitle")} onClose={onClose}>
      <form className="stack" onSubmit={(e) => { e.preventDefault(); void submit(undefined); }} data-testid="crm-outcome-form">
        <label className="field"><span>{t("crm.fields.stage")}</span>
          <select value={stage} onChange={(e) => setStage(Number(e.target.value))} data-testid="crm-outcome-stage">
            {[8, 9].map((s) => <option key={s} value={s}>{s}. {t(`crm.stages.${s}`)}</option>)}
          </select>
        </label>
        <label className="field"><span>{t("crm.fields.outcome")}</span>
          <select value={outcome} onChange={(e) => setOutcome(e.target.value)} data-testid="crm-outcome">
            <option value="">—</option>
            {(["visa", "refusal"] as const).map((o) => <option key={o} value={o}>{t(`crm.outcomes.${o}`)}</option>)}
          </select>
        </label>
        {error && <p className="form-error" role="alert" data-testid="crm-error">{error}</p>}
        <button type="submit" className="btn btn--primary" disabled={!outcome || save.isPending} data-testid="crm-outcome-save">{t("app.save")}</button>
      </form>
    </Modal>
  );
}

function CloseDialog({ item, onClose }: { item: Case; onClose(): void }) {
  const { t } = useTranslation();
  const [reason, setReason] = useState("");
  const [comment, setComment] = useState("");
  const save = useCrmMutation(() => crmApi.close(item.id, reason, comment.trim()));
  const { error, submit } = useSubmit(() => save.mutateAsync(undefined), onClose);
  const needComment = reason === "other" && !comment.trim();
  return (
    <Modal title={t("crm.closeTitle")} onClose={onClose}>
      <form className="stack" onSubmit={(e) => { e.preventDefault(); void submit(undefined); }} data-testid="crm-close-form">
        <p className="small muted">{t("crm.closeHint")}</p>
        <label className="field"><span>{t("crm.fields.close_reason")}</span>
          <select value={reason} onChange={(e) => setReason(e.target.value)} data-testid="crm-reason">
            <option value="">—</option>
            {CLOSE_REASONS.map((r) => <option key={r} value={r}>{t(`crm.reasons.${r}`)}</option>)}
          </select>
        </label>
        <label className="field"><span>{reason === "other" ? t("crm.commentRequired") : t("crm.fields.close_comment")}</span>
          <textarea rows={2} maxLength={300} value={comment} onChange={(e) => setComment(e.target.value)} data-testid="crm-close-comment" />
        </label>
        {error && <p className="form-error" role="alert" data-testid="crm-error">{error}</p>}
        <button type="submit" className="btn btn--primary" disabled={!reason || needComment || save.isPending} data-testid="crm-close-save">{t("crm.close")}</button>
      </form>
    </Modal>
  );
}

function EditCaseDialog({ item, onClose }: { item: Case; onClose(): void }) {
  const { t } = useTranslation();
  const meta = useCrmMeta();
  const exp = (c: Currency | null) => (c === "USD" ? 2 : 0);
  const [brand, setBrand] = useState<string>(item.brand);
  const [direction, setDirection] = useState<string>(item.direction);
  const [visaCountry, setVisaCountry] = useState(item.visa_country);
  const [visaType, setVisaType] = useState(item.visa_type);
  const [managerId, setManagerId] = useState(item.manager_id ?? "");
  const [currency, setCurrency] = useState<Currency>(item.totals.price_currency ?? "USD");
  const [price, setPrice] = useState(
    item.totals.price_minor !== null ? String(item.totals.price_minor / 10 ** exp(item.totals.price_currency)).replace(".", ",") : "",
  );
  const [note, setNote] = useState(item.note ?? "");
  const priceMinor = price.trim() ? toMinor(price, currency) : null;
  const badPrice = price.trim() !== "" && priceMinor === null;
  const save = useCrmMutation((body: Record<string, unknown>) => crmApi.updateCase(item.id, body));
  const { error, submit } = useSubmit((body: Record<string, unknown>) => save.mutateAsync(body), onClose);

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    void submit({
      brand, direction, visa_country: visaCountry, visa_type: visaType, manager_id: managerId || null, note: note || null,
      price_minor: priceMinor, price_currency: priceMinor ? currency : null,
    });
  }

  return (
    <Modal title={t("crm.editCase")} onClose={onClose}>
      <form className="stack" onSubmit={onSubmit} data-testid="crm-edit-case-form">
        <div className="row">
          <label className="field"><span>{t("crm.fields.brand")}</span>
            <select value={brand} onChange={(e) => setBrand(e.target.value)}>
              {BRANDS.map((b) => <option key={b} value={b}>{t(`crm.brands.${b}`)}</option>)}
            </select>
          </label>
          <label className="field"><span>{t("crm.fields.direction")}</span>
            <select value={direction} onChange={(e) => setDirection(e.target.value)}>
              {DIRECTIONS.map((d) => <option key={d} value={d}>{t(`crm.directions.${d}`)}</option>)}
            </select>
          </label>
        </div>
        <div className="row">
          <label className="field"><span>{t("crm.fields.visa_country")}</span>
            <input maxLength={80} value={visaCountry} onChange={(e) => setVisaCountry(e.target.value)} />
          </label>
          <label className="field"><span>{t("crm.fields.visa_type")}</span>
            <input maxLength={80} value={visaType} onChange={(e) => setVisaType(e.target.value)} />
          </label>
        </div>
        <label className="field"><span>{t("crm.fields.manager_id")}</span>
          <select value={managerId} onChange={(e) => setManagerId(e.target.value)} data-testid="crm-edit-manager">
            <option value="">{t("crm.noManager")}</option>
            {meta.data?.managers.filter((m) => m.active || m.id === item.manager_id).map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
          </select>
        </label>
        <div className="row">
          <label className="field"><span>{t("crm.fields.price_minor")}</span>
            <input inputMode="decimal" autoComplete="off" value={price} onChange={(e) => setPrice(e.target.value)} aria-invalid={badPrice} data-testid="crm-edit-price" />
          </label>
          <label className="field"><span>{t("crm.fields.currency")}</span>
            <select value={currency} onChange={(e) => setCurrency(e.target.value as Currency)}>
              {CURRENCIES.map((c) => <option key={c} value={c}>{c}</option>)}
            </select>
          </label>
        </div>
        {badPrice && <p className="small warn" role="alert">{t("crm.badAmount")}</p>}
        <label className="field"><span>{t("crm.fields.note")}</span>
          <textarea rows={3} maxLength={1000} value={note} onChange={(e) => setNote(e.target.value)} data-testid="crm-case-note" />
        </label>
        {error && <p className="form-error" role="alert" data-testid="crm-error">{error}</p>}
        <button type="submit" className="btn btn--primary" disabled={badPrice || !visaCountry.trim() || !visaType.trim() || save.isPending} data-testid="crm-case-save">{t("app.save")}</button>
      </form>
    </Modal>
  );
}

function PaymentDialog({ item, payment, onClose }: { item: Case; payment?: Payment; onClose(): void }) {
  const { t } = useTranslation();
  const meta = useCrmMeta();
  const exp = (c: Currency) => (c === "USD" ? 2 : 0);
  const [kind, setKind] = useState<PaymentKind>(payment?.kind ?? "service");
  const [label, setLabel] = useState(payment?.label ?? "");
  const [amount, setAmount] = useState(payment ? String(payment.amount_minor / 10 ** exp(payment.currency)).replace(".", ",") : "");
  const [currency, setCurrency] = useState<Currency>(payment?.currency ?? item.totals.price_currency ?? "USD");
  const [due, setDue] = useState(payment?.due_date ?? meta.data?.today ?? "");
  const [sure, setSure] = useState(false);
  const amountMinor = amount.trim() ? toMinor(amount, currency) : null;
  const badAmount = amount.trim() !== "" && amountMinor === null;
  const price = item.totals.price_minor;
  const priceCurrency = item.totals.price_currency;
  const value = amountMinor ? inPriceCurrency(amountMinor, currency, priceCurrency) : null;
  // Owner 2026-12-24: 12 000 000 USD against a price of 1 500 USD is asked about before it is saved.
  const tooBig = price !== null && value !== null && value > price;
  const save = useCrmMutation((body: Record<string, unknown>) =>
    payment ? crmApi.updatePayment(payment.id, body) : crmApi.addPayment(item.id, body));
  const { error, submit } = useSubmit((body: Record<string, unknown>) => save.mutateAsync(body), onClose);
  const asking = tooBig && !sure;
  return (
    <Modal title={payment ? t("crm.editPayment") : t("crm.addPayment")} onClose={onClose}>
      <form
        className="stack" data-testid="crm-payment-form"
        onSubmit={(e) => {
          e.preventDefault();
          if (asking) return;
          void submit({ kind, label: label.trim() || t(`crm.kinds.${kind}`), amount_minor: amountMinor, currency, due_date: due || meta.data?.today });
        }}
      >
        <label className="field"><span>{t("crm.fields.kind")}</span>
          <select value={kind} onChange={(e) => setKind(e.target.value as PaymentKind)} data-testid="crm-payment-kind">
            {(["service", "consular_fee"] as const).map((k) => <option key={k} value={k}>{t(`crm.kinds.${k}`)}</option>)}
          </select>
        </label>
        <label className="field"><span>{t("crm.fields.label")}</span>
          <input maxLength={80} value={label} onChange={(e) => setLabel(e.target.value)} placeholder={t("crm.labelHint")} data-testid="crm-payment-label" />
        </label>
        <div className="row">
          <label className="field"><span>{t("crm.fields.amount")}</span>
            <input inputMode="decimal" autoComplete="off" value={amount} onChange={(e) => { setAmount(e.target.value); setSure(false); }} aria-invalid={badAmount} data-testid="crm-payment-amount" />
          </label>
          <label className="field"><span>{t("crm.fields.currency")}</span>
            <select value={currency} onChange={(e) => { setCurrency(e.target.value as Currency); setSure(false); }} data-testid="crm-payment-currency">
              {CURRENCIES.map((c) => <option key={c} value={c}>{c}</option>)}
            </select>
          </label>
        </div>
        {badAmount && <p className="small warn" role="alert">{t("crm.badAmount")}</p>}
        <label className="field"><span>{t("crm.fields.due_date")}</span>
          <input type="date" value={due} onChange={(e) => setDue(e.target.value)} data-testid="crm-payment-due" />
        </label>
        {tooBig && price !== null && priceCurrency && (
          <div className="banner banner--warn" role="alert" data-testid="crm-big-amount">
            {t("crm.bigAmount", { amount: formatMoney(amountMinor ?? 0, currency), price: formatMoney(price, priceCurrency) })}
            {!sure && <> <button type="button" className="btn btn--small" onClick={() => setSure(true)} data-testid="crm-big-amount-yes">{t("crm.yesRight")}</button></>}
          </div>
        )}
        {error && <p className="form-error" role="alert" data-testid="crm-error">{error}</p>}
        <button type="submit" className="btn btn--primary" disabled={!amountMinor || asking || save.isPending} data-testid="crm-payment-save">{t("app.save")}</button>
      </form>
    </Modal>
  );
}

function ReceiveDialog({ item, payment, onClose }: { item: Case; payment: Payment; onClose(): void }) {
  const { t } = useTranslation();
  const meta = useCrmMeta();
  const [day, setDay] = useState(meta.data?.today ?? "");
  const [manual, setManual] = useState(false);
  const [rate, setRate] = useState("");
  const [sure, setSure] = useState(false);
  const uzs = payment.currency === "UZS";
  const cbu = useQuery({
    queryKey: ["crm", "rate", day],
    queryFn: () => crmApi.rate(day),
    enabled: uzs && !!day,
    retry: false,
  });
  const unavailable = cbu.error instanceof ApiError && cbu.error.code === "crm_rate_unavailable";
  const future = cbu.error instanceof ApiError && cbu.error.code === "crm_date_in_future";
  const typed = manual || unavailable;
  const usedRate = uzs ? (typed ? rate : cbu.data?.rate) : null;
  // Owner 2026-12-24: receiving more than is left on the case is asked about (it makes an overpayment).
  const balance = item.totals.balance_minor;
  const priceCurrency = item.totals.price_currency;
  const value = payment.kind === "service" ? inPriceCurrency(payment.amount_minor, payment.currency, priceCurrency, usedRate) : null;
  const over = balance !== null && priceCurrency !== null && value !== null && value > balance;
  const asking = over && !sure;
  const save = useCrmMutation(() => crmApi.receive(payment.id, day, uzs && typed ? rate : undefined));
  const { error, submit } = useSubmit(() => save.mutateAsync(undefined), onClose);
  const blocked = !day || save.isPending || asking || (uzs && (typed ? !rate.trim() : !cbu.data));
  return (
    <Modal title={t("crm.receiveTitle", { amount: formatMoney(payment.amount_minor, payment.currency) })} onClose={onClose}>
      <form className="stack" onSubmit={(e) => { e.preventDefault(); if (!blocked) void submit(undefined); }} data-testid="crm-receive-form">
        <label className="field"><span>{t("crm.fields.received_date")}</span>
          <input type="date" value={day} max={meta.data?.today} onChange={(e) => { setDay(e.target.value); setSure(false); }} data-testid="crm-receive-date" />
        </label>
        {uzs && (
          <>
            {cbu.isFetching && <p className="muted small" data-testid="crm-rate-loading">{t("crm2.rateLoadingFor", { date: formatDate(day) })}</p>}
            {cbu.data && !manual && (
              <p className="banner banner--ok" data-testid="crm-rate-cbu">
                {t("crm.rateOfDay", { date: formatDate(cbu.data.date), rate: Number(cbu.data.rate).toLocaleString("ru-RU", { maximumFractionDigits: 2 }), set: formatDate(cbu.data.set_date) })}
              </p>
            )}
            {unavailable && <p className="banner banner--warn" role="alert" data-testid="crm-rate-unavailable">{t("crm.rateUnavailable", { date: formatDate(day) })}</p>}
            {future && <p className="form-error" role="alert">{t("errors.crm_date_in_future")}</p>}
            {!unavailable && (cbu.data || cbu.isFetching) && (
              // F-51: the owner may type the rate at once, without waiting for the CBU answer
              <label className="check"><input type="checkbox" checked={manual} onChange={(e) => { setManual(e.target.checked); setSure(false); }} data-testid="crm-rate-manual-toggle" /> {t("crm.rateOverride")}</label>
            )}
            {typed && (
              // empty on purpose (owner 2026-12-24): nothing in it may pass for the rate of the day
              <label className="field"><span>{t("crm.rateInputFor", { date: formatDate(day) })}</span>
                <input inputMode="decimal" autoComplete="off" value={rate} onChange={(e) => { setRate(e.target.value); setSure(false); }} data-testid="crm-rate-input" />
              </label>
            )}
          </>
        )}
        {over && balance !== null && priceCurrency && value !== null && (
          <div className="banner banner--warn" role="alert" data-testid="crm-overpay">
            {t("crm.overpayAsk", { left: formatMoney(Math.max(0, balance), priceCurrency), over: formatMoney(value - Math.max(0, balance), priceCurrency) })}
            {!sure && <> <button type="button" className="btn btn--small" onClick={() => setSure(true)} data-testid="crm-overpay-yes">{t("crm.yesRight")}</button></>}
          </div>
        )}
        {error && <p className="form-error" role="alert" data-testid="crm-error">{error}</p>}
        <button type="submit" className="btn btn--primary" disabled={blocked} data-testid="crm-receive-save">{t("crm.markReceived")}</button>
      </form>
    </Modal>
  );
}
