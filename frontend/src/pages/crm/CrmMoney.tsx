/**
 * CRM-2, owner only and only in Personal (decision 21): universities and their commissions, «Деньги»
 * (received money in USD at the CBU rate of each day, progress to the goal from received money only)
 * and the Excel export of the leads (the PIN once more; JARVIS keeps no copy of the file).
 */
import { Fragment, useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { useQuery } from "@tanstack/react-query";
import { ApiError } from "../../api/client";
import {
  BRANDS, COMMISSION_CURRENCIES, DIRECTIONS, crmApi, downloadExport, formatDate, formatMoney, formatPercent, saveFile, sumText,
  toBasisPoints, toMinor, useCrmMeta, useCrmMutation, useMoney, useUniversities,
  type Case, type Commission, type CommissionCurrency, type University,
} from "../../api/crm";
import { ConfirmDialog, Modal } from "../../components/Modal";
import { useToast } from "../../components/Toasts";
import { useCrmError } from "./CrmPage";
import { PeriodPicker } from "./CrmLeads";
import { Money } from "./Money";

const minorText = (minor: number | null | undefined, currency: string) =>
  minor === null || minor === undefined ? "" : String(minor / 10 ** (currency === "UZS" ? 0 : 2)).replace(".", ",");

// ------------------------------------------------------------------ universities

export function UniversitiesTab() {
  const { t } = useTranslation();
  const toast = useToast();
  const crmError = useCrmError();
  const [archived, setArchived] = useState(false);
  const [editing, setEditing] = useState<University | "new" | null>(null);
  const list = useUniversities(archived);
  const archive = useCrmMutation(({ id, value }: { id: string; value: boolean }) => crmApi.updateUniversity(id, { archived: value }));
  const items = list.data?.items ?? [];
  return (
    <section className="stack" data-testid="crm-universities">
      <p className="banner" data-testid="crm-owner-only">{t("crm2.ownerOnly")}</p>
      <div className="crm-filters">
        <label className="check"><input type="checkbox" checked={archived} onChange={(e) => setArchived(e.target.checked)} /> {t("crm.showArchived")}</label>
        <button type="button" className="btn btn--primary" onClick={() => setEditing("new")} data-testid="crm-university-add">{t("crm2.addUniversity")}</button>
      </div>
      {list.isLoading && <p className="muted">{t("app.loading")}</p>}
      {list.isError && <p className="form-error" role="alert">{crmError(list.error)}</p>}
      {list.isSuccess && !items.length && <p className="muted">{t("crm2.noUniversities")}</p>}
      <ul className="mini-list">
        {items.map((u) => (
          <li key={u.id} className="crm-case" data-testid="crm-university">
            <span>
              <strong>{u.name}</strong>
              <span className="mini-list__meta"> · {u.country} · {u.kind === "percent" ? formatPercent(u.percent_bp) : <Money minor={u.fixed_minor ?? 0} currency={u.currency ?? "USD"} />}</span>
            </span>
            <span className="actions-row">
              <button type="button" className="btn btn--small" onClick={() => setEditing(u)} data-testid="crm-university-edit">{t("crm.edit")}</button>
              <button type="button" className="btn btn--small btn--ghost" onClick={() => archive.mutate({ id: u.id, value: !u.archived }, { onError: (e) => toast.show(crmError(e), "error") })}>
                {u.archived ? t("crm.restore") : t("crm.archive")}
              </button>
            </span>
          </li>
        ))}
      </ul>
      {editing && <UniversityDialog university={editing === "new" ? null : editing} onClose={() => setEditing(null)} />}
    </section>
  );
}

function UniversityDialog({ university, onClose }: { university: University | null; onClose(): void }) {
  const { t } = useTranslation();
  const crmError = useCrmError();
  const [name, setName] = useState(university?.name ?? "");
  const [country, setCountry] = useState(university?.country ?? "");
  const [kind, setKind] = useState<"percent" | "fixed">(university?.kind ?? "percent");
  const [percent, setPercent] = useState(university?.percent_bp ? String(university.percent_bp / 100).replace(".", ",") : "");
  const [currency, setCurrency] = useState<CommissionCurrency>(university?.currency ?? "USD");
  const [amount, setAmount] = useState(minorText(university?.fixed_minor, university?.currency ?? "USD"));
  const [note, setNote] = useState(university?.note ?? "");
  const [error, setError] = useState<string | null>(null);
  const bp = toBasisPoints(percent);
  const fixed = toMinor(amount, currency);
  const ready = name.trim() && country.trim() && (kind === "percent" ? bp !== null : fixed !== null);
  const save = useCrmMutation((body: Record<string, unknown>) => (university ? crmApi.updateUniversity(university.id, body) : crmApi.addUniversity(body)));
  async function submit(e: FormEvent) {
    e.preventDefault();
    try {
      await save.mutateAsync({
        name, country, kind, note: note || null,
        ...(kind === "percent" ? { percent: percent.replace(",", ".") } : { fixed_minor: fixed, currency }),
      });
      onClose();
    } catch (err) {
      setError(crmError(err));
    }
  }
  return (
    <Modal title={university ? t("crm2.editUniversity") : t("crm2.addUniversity")} onClose={onClose}>
      <form className="stack" onSubmit={submit} data-testid="crm-university-form">
        <label className="field"><span>{t("crm2.universityName")}</span>
          <input maxLength={120} value={name} onChange={(e) => setName(e.target.value)} data-testid="crm-university-name" />
        </label>
        <label className="field"><span>{t("crm2.universityCountry")}</span>
          <input maxLength={80} value={country} onChange={(e) => setCountry(e.target.value)} data-testid="crm-university-country" />
        </label>
        <ShareFields kind={kind} setKind={setKind} percent={percent} setPercent={setPercent} amount={amount} setAmount={setAmount} currency={currency} setCurrency={setCurrency} testId="crm-university" />
        <label className="field"><span>{t("crm.fields.note")}</span>
          <textarea rows={2} maxLength={1000} value={note} onChange={(e) => setNote(e.target.value)} />
        </label>
        {error && <p className="form-error" role="alert" data-testid="crm-error">{error}</p>}
        <button type="submit" className="btn btn--primary" disabled={!ready || save.isPending} data-testid="crm-university-save">{t("app.save")}</button>
      </form>
    </Modal>
  );
}

/** «10», «12,5»: above 0 and at most 100; anything else is said under the field. */
function PercentField({ value, onChange, testId }: { value: string; onChange(v: string): void; testId: string }) {
  const { t } = useTranslation();
  const bad = value.trim() !== "" && toBasisPoints(value) === null;
  return (
    <label className="field"><span>{t("crm2.percent")}</span>
      <input
        inputMode="decimal" value={value} onChange={(e) => onChange(e.target.value)} data-testid={testId}
        className={bad ? "input--error" : undefined} aria-invalid={bad || undefined}
      />
      {bad && <span className="form-error small" role="alert" data-testid={`${testId}-error`}>{t("crm2.badPercent")}</span>}
    </label>
  );
}

function ShareFields(props: {
  kind: "percent" | "fixed"; setKind(k: "percent" | "fixed"): void; percent: string; setPercent(v: string): void;
  amount: string; setAmount(v: string): void; currency: CommissionCurrency; setCurrency(c: CommissionCurrency): void; testId: string;
}) {
  const { t } = useTranslation();
  return (
    <div className="row">
      <label className="field"><span>{t("crm2.shareKind")}</span>
        <select value={props.kind} onChange={(e) => props.setKind(e.target.value as "percent" | "fixed")} data-testid={`${props.testId}-kind`}>
          <option value="percent">{t("crm2.kinds.percent")}</option>
          <option value="fixed">{t("crm2.kinds.fixed")}</option>
        </select>
      </label>
      {props.kind === "percent" ? (
        <PercentField value={props.percent} onChange={props.setPercent} testId={`${props.testId}-percent`} />
      ) : (
        <>
          <label className="field"><span>{t("crm.fields.amount")}</span>
            <input inputMode="decimal" value={props.amount} onChange={(e) => props.setAmount(e.target.value)} data-testid={`${props.testId}-amount`} />
          </label>
          <label className="field"><span>{t("crm.fields.currency")}</span>
            <select value={props.currency} onChange={(e) => props.setCurrency(e.target.value as CommissionCurrency)} data-testid={`${props.testId}-currency`}>
              {COMMISSION_CURRENCIES.map((c) => <option key={c} value={c}>{c}</option>)}
            </select>
          </label>
        </>
      )}
    </div>
  );
}

// ------------------------------------------------------------------ the case's «Учёба»

export function StudyBlock({ item }: { item: Case }) {
  const { t } = useTranslation();
  const toast = useToast();
  const crmError = useCrmError();
  const [adding, setAdding] = useState(false);
  const [editing, setEditing] = useState<Commission | null>(null);
  const [receiving, setReceiving] = useState<Commission | null>(null);
  const [deleting, setDeleting] = useState<Commission | null>(null);
  const unreceive = useCrmMutation((id: string) => crmApi.unreceiveCommission(id));
  const remove = useCrmMutation((id: string) => crmApi.deleteCommission(id));
  const onError = (e: unknown) => toast.show(crmError(e), "error");
  const rows = item.commissions ?? [];
  const total = item.student_total;
  return (
    <section className="panel stack" data-testid="crm-study">
      <h2>{t("crm2.study")}</h2>
      <p className="small muted">{t("crm2.ownerOnly")}</p>
      <ul className="mini-list">
        {rows.map((c) => (
          <li key={c.id} className="crm-case" data-testid="crm-commission">
            <span>
              <strong><Money minor={c.amount_minor} currency={c.currency} /></strong> · {c.university_name ?? "—"}
              {c.kind === "percent" && <span className="small muted"> · {formatPercent(c.percent_bp)} {t("crm2.ofTuitionBefore")} <Money minor={c.tuition_minor ?? 0} currency={c.currency} /> {t("crm2.ofTuitionAfter")}</span>}
              {c.partner_minor > 0 && <span className="small muted"> · {c.partner_name || t("crm2.partner")}: <Money minor={c.partner_minor} currency={c.currency} /></span>}
            </span>
            <span className="mini-list__meta">
              {c.status === "received"
                ? <span data-testid="crm-commission-received">{t("crm.receivedOn", { date: formatDate(c.received_date) })}{c.net_usd_minor !== null && <> · {t("crm2.ourPart")}: <Money minor={c.net_usd_minor} currency="USD" /></>}</span>
                : <span className={c.overdue ? "warn" : undefined}>{t("crm2.expectedOn", { date: formatDate(c.due_date) })}{c.overdue ? ` · ${t("crm2.overdue")}` : ""}</span>}
            </span>
            <span className="actions-row">
              {c.status === "expected" ? (
                <>
                  <button type="button" className="btn btn--small" onClick={() => setReceiving(c)} data-testid="crm-commission-receive">{t("crm.markReceived")}</button>
                  <button type="button" className="btn btn--small btn--ghost" onClick={() => setEditing(c)}>{t("crm.edit")}</button>
                  <button type="button" className="btn btn--small btn--ghost-danger" onClick={() => setDeleting(c)}>{t("app.delete")}</button>
                </>
              ) : (
                <button type="button" className="link-btn" disabled={unreceive.isPending} onClick={() => unreceive.mutate(c.id, { onError })}>{t("crm.unreceive")}</button>
              )}
            </span>
          </li>
        ))}
      </ul>
      {total && (
        <dl className="kv" data-testid="crm-student-total">
          <dt>{t("crm2.studentPaid")}</dt><dd><Money minor={total.student_received_usd_minor} currency={"USD"} /></dd>
          <dt>{t("crm2.commissionNet")}</dt><dd><Money minor={total.commission_received_net_usd_minor} currency={"USD"} /></dd>
          <dt>{t("crm2.studentTotal")}</dt><dd><strong><Money minor={total.total_received_usd_minor} currency={"USD"} /></strong></dd>
          <dt>{t("crm.expected")}</dt><dd>{sumText(total.commission_expected_net)}</dd>
        </dl>
      )}
      {!item.closed && (
        <div className="actions-row">
          <button type="button" className="btn" onClick={() => setAdding(true)} data-testid="crm-commission-add">{t("crm2.addCommission")}</button>
        </div>
      )}
      {(adding || editing) && <CommissionDialog item={item} commission={editing} onClose={() => { setAdding(false); setEditing(null); }} />}
      {receiving && <CommissionReceiveDialog commission={receiving} onClose={() => setReceiving(null)} />}
      {deleting && (
        <ConfirmDialog
          title={t("crm2.deleteCommission")} text={t("crm2.deleteCommissionText", { amount: formatMoney(deleting.amount_minor, deleting.currency) })}
          confirmLabel={t("app.delete")} danger busy={remove.isPending}
          onClose={() => setDeleting(null)} onConfirm={() => remove.mutate(deleting.id, { onError, onSettled: () => setDeleting(null) })}
        />
      )}
    </section>
  );
}

function CommissionDialog({ item, commission, onClose }: { item: Case; commission: Commission | null; onClose(): void }) {
  const { t } = useTranslation();
  const meta = useCrmMeta();
  const crmError = useCrmError();
  const universities = useUniversities(false);
  const [universityId, setUniversityId] = useState(commission?.university_id ?? "");
  const [kind, setKind] = useState<"percent" | "fixed">(commission?.kind ?? "percent");
  const [percent, setPercent] = useState(commission?.percent_bp ? String(commission.percent_bp / 100).replace(".", ",") : "");
  const [currency, setCurrency] = useState<CommissionCurrency>(commission?.currency ?? "USD");
  const [tuition, setTuition] = useState(minorText(commission?.tuition_minor, commission?.currency ?? "USD"));
  const [amount, setAmount] = useState(minorText(commission?.amount_minor, commission?.currency ?? "USD"));
  const [due, setDue] = useState(commission?.due_date ?? meta.data?.today ?? "");
  const [partnerName, setPartnerName] = useState(commission?.partner_name ?? "");
  const [partnerKind, setPartnerKind] = useState<"" | "percent" | "fixed">(commission?.partner_kind ?? "");
  const [partnerValue, setPartnerValue] = useState(
    commission?.partner_value ? (commission.partner_kind === "percent" ? String(commission.partner_value / 100) : minorText(commission.partner_value, commission.currency)).replace(".", ",") : "",
  );
  const [error, setError] = useState<string | null>(null);
  const list = (universities.data?.items ?? []).filter((u) => !u.archived || u.id === universityId);

  function pickUniversity(id: string) {
    setUniversityId(id);
    const u = list.find((x) => x.id === id);
    if (!u || commission) return;
    setKind(u.kind);
    if (u.kind === "percent" && u.percent_bp) setPercent(String(u.percent_bp / 100).replace(".", ","));
    if (u.kind === "fixed" && u.currency) {
      setCurrency(u.currency);
      setAmount(minorText(u.fixed_minor, u.currency));
    }
  }

  const bp = toBasisPoints(percent);
  const tuitionMinor = toMinor(tuition, currency);
  const amountMinor = toMinor(amount, currency);
  const computed = kind === "percent" && bp !== null && tuitionMinor !== null ? Math.round((tuitionMinor * bp) / 10000) : null;
  const partnerOk = !partnerKind || (partnerKind === "percent" ? toBasisPoints(partnerValue) !== null : toMinor(partnerValue, currency) !== null);
  const ready = universityId && due && partnerOk && (kind === "percent" ? computed !== null && computed > 0 : amountMinor !== null);
  const save = useCrmMutation((body: Record<string, unknown>) => (commission ? crmApi.updateCommission(commission.id, body) : crmApi.addCommission(item.id, body)));

  const [noShareAsked, setNoShareAsked] = useState(false);
  const noShare = partnerName.trim() !== "" && !partnerKind;

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (noShare && !noShareAsked) {
      setNoShareAsked(true); // the question appears; the second «Сохранить» means «да, без доли партнёра»
      return;
    }
    try {
      await save.mutateAsync({
        university_id: universityId, kind, currency, due_date: due,
        ...(kind === "percent" ? { percent: percent.replace(",", "."), tuition_minor: tuitionMinor } : { amount_minor: amountMinor }),
        partner_name: partnerName || null, partner_kind: partnerKind || null,
        ...(partnerKind === "percent" ? { partner_percent: partnerValue.replace(",", ".") } : {}),
        ...(partnerKind === "fixed" ? { partner_minor: toMinor(partnerValue, currency) } : {}),
      });
      onClose();
    } catch (err) {
      setError(crmError(err));
    }
  }
  return (
    <Modal title={commission ? t("crm2.editCommission") : t("crm2.addCommission")} onClose={onClose}>
      <form className="stack" onSubmit={submit} data-testid="crm-commission-form">
        <label className="field"><span>{t("crm2.university")}</span>
          <select value={universityId} onChange={(e) => pickUniversity(e.target.value)} data-testid="crm-commission-university">
            <option value="">—</option>
            {list.map((u) => <option key={u.id} value={u.id}>{u.name} · {u.country}</option>)}
          </select>
        </label>
        {!list.length && <p className="small warn">{t("crm2.addUniversityFirst")}</p>}
        <ShareFields kind={kind} setKind={setKind} percent={percent} setPercent={setPercent} amount={amount} setAmount={setAmount} currency={currency} setCurrency={setCurrency} testId="crm-commission" />
        {kind === "percent" && (
          <div className="row">
            <label className="field"><span>{t("crm2.tuition")}</span>
              <input inputMode="decimal" value={tuition} onChange={(e) => setTuition(e.target.value)} data-testid="crm-commission-tuition" />
            </label>
            <label className="field"><span>{t("crm.fields.currency")}</span>
              <select value={currency} onChange={(e) => setCurrency(e.target.value as CommissionCurrency)} data-testid="crm-commission-tuition-currency">
                {COMMISSION_CURRENCIES.map((c) => <option key={c} value={c}>{c}</option>)}
              </select>
            </label>
          </div>
        )}
        {computed !== null && <p className="small" data-testid="crm-commission-computed">{t("crm2.commissionIs", { amount: formatMoney(computed, currency) })}</p>}
        <label className="field"><span>{t("crm2.payoutDate")}</span>
          <input type="date" value={due} onChange={(e) => setDue(e.target.value)} data-testid="crm-commission-due" />
        </label>
        <h3 className="eyebrow">{t("crm2.partner")}</h3>
        <div className="row">
          <label className="field"><span>{t("crm2.partnerName")}</span>
            <input maxLength={80} value={partnerName} onChange={(e) => { setPartnerName(e.target.value); setNoShareAsked(false); }} data-testid="crm-commission-partner" />
          </label>
          <label className="field"><span>{t("crm2.shareKind")}</span>
            <select value={partnerKind} onChange={(e) => { setPartnerKind(e.target.value as "" | "percent" | "fixed"); setNoShareAsked(false); }} data-testid="crm-commission-partner-kind">
              <option value="">{t("crm2.noPartner")}</option>
              <option value="percent">{t("crm2.kinds.percent")}</option>
              <option value="fixed">{t("crm2.kinds.fixed")}</option>
            </select>
          </label>
          {partnerKind === "percent" && <PercentField value={partnerValue} onChange={setPartnerValue} testId="crm-commission-partner-value" />}
          {partnerKind === "fixed" && (
            <label className="field"><span>{`${t("crm.fields.amount")}, ${currency}`}</span>
              <input inputMode="decimal" value={partnerValue} onChange={(e) => setPartnerValue(e.target.value)} data-testid="crm-commission-partner-value" />
            </label>
          )}
        </div>
        {noShare && noShareAsked && (
          <p className="small warn" role="alert" data-testid="crm-commission-no-share">{t("crm2.partnerNoShare", { name: partnerName.trim() })}</p>
        )}
        {error && <p className="form-error" role="alert" data-testid="crm-error">{error}</p>}
        <button type="submit" className="btn btn--primary" disabled={!ready || save.isPending} data-testid="crm-commission-save">
          {noShare && noShareAsked ? t("crm2.saveNoShare") : t("app.save")}
        </button>
      </form>
    </Modal>
  );
}

/** F-51 as for payments: «Получаю курс ЦБ на …» while it loads, and the owner may type a value at once. */
function CommissionReceiveDialog({ commission, onClose }: { commission: Commission; onClose(): void }) {
  const { t } = useTranslation();
  const meta = useCrmMeta();
  const crmError = useCrmError();
  const [day, setDay] = useState(meta.data?.today ?? "");
  const [amount, setAmount] = useState(minorText(commission.amount_minor, commission.currency));
  const [manual, setManual] = useState(false);
  const [value, setValue] = useState("");
  const [error, setError] = useState<string | null>(null);
  const currency = commission.currency;
  const needsRate = currency !== "USD";
  const usd = useQuery({ queryKey: ["crm", "rate", day, "USD"], queryFn: () => crmApi.rate(day), enabled: needsRate && !!day, retry: false });
  const own = useQuery({ queryKey: ["crm", "rate", day, currency], queryFn: () => crmApi.rate(day, currency), enabled: needsRate && currency !== "UZS" && !!day, retry: false });
  const loading = usd.isFetching || own.isFetching;
  const unavailable = [usd.error, own.error].some((e) => e instanceof ApiError && e.code === "crm_rate_unavailable");
  const typed = needsRate && (manual || unavailable);
  const received = toMinor(amount, currency);
  const manualMinor = currency === "UZS" ? null : toMinor(value, "USD");
  const save = useCrmMutation(() =>
    crmApi.receiveCommission(commission.id, {
      received_date: day, received_minor: received,
      ...(typed && currency === "UZS" ? { rate: value } : {}),
      ...(typed && currency !== "UZS" ? { usd_minor: manualMinor } : {}),
    }));
  const blocked = !day || !received || save.isPending || (typed && !(currency === "UZS" ? value.trim() : manualMinor));
  return (
    <Modal title={t("crm.receiveTitle", { amount: formatMoney(commission.amount_minor, currency) })} onClose={onClose}>
      <form
        className="stack" data-testid="crm-commission-receive-form"
        onSubmit={(e) => {
          e.preventDefault();
          if (!blocked) save.mutate(undefined, { onSuccess: onClose, onError: (err) => setError(crmError(err)) });
        }}
      >
        <div className="row">
          <label className="field"><span>{t("crm.fields.received_date")}</span>
            <input type="date" value={day} max={meta.data?.today} onChange={(e) => setDay(e.target.value)} data-testid="crm-commission-receive-date" />
          </label>
          <label className="field"><span>{t("crm2.actualAmount", { currency })}</span>
            <input inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} data-testid="crm-commission-receive-amount" />
          </label>
        </div>
        {needsRate && (
          <>
            {loading && <p className="muted small" data-testid="crm-rate-loading">{t("crm2.rateLoadingFor", { date: formatDate(day) })}</p>}
            {!typed && usd.data && (currency === "UZS" || own.data) && (
              <p className="banner banner--ok" data-testid="crm-commission-rate">
                {t("crm2.ratesOfDay", { date: formatDate(day), usd: Number(usd.data.rate).toLocaleString("ru-RU", { maximumFractionDigits: 2 }) })}
                {own.data && ` · 1 ${currency} = ${Number(own.data.rate).toLocaleString("ru-RU", { maximumFractionDigits: 2 })} UZS`}
              </p>
            )}
            {unavailable && <p className="banner banner--warn" role="alert">{t("crm.rateUnavailable", { date: formatDate(day) })}</p>}
            {!unavailable && (
              <label className="check"><input type="checkbox" checked={manual} onChange={(e) => setManual(e.target.checked)} data-testid="crm-commission-manual" /> {t("crm.rateOverride")}</label>
            )}
            {typed && (
              <label className="field"><span>{currency === "UZS" ? t("crm.rateInputFor", { date: formatDate(day) }) : t("crm2.usdValue")}</span>
                <input inputMode="decimal" autoComplete="off" value={value} onChange={(e) => setValue(e.target.value)} data-testid="crm-commission-manual-value" />
              </label>
            )}
          </>
        )}
        {error && <p className="form-error" role="alert" data-testid="crm-error">{error}</p>}
        <button type="submit" className="btn btn--primary" disabled={!!blocked} data-testid="crm-commission-receive-save">{t("crm.markReceived")}</button>
      </form>
    </Modal>
  );
}

// ------------------------------------------------------------------ «Деньги»

export function MoneyTab() {
  const { t } = useTranslation();
  const today = new Date();
  const [year, setYear] = useState(today.getFullYear());
  const [month, setMonth] = useState<number | null>(today.getMonth() + 1);
  const [goalOpen, setGoalOpen] = useState(false);
  const money = useMoney(year, month);
  const crmError = useCrmError();
  const data = money.data;
  const goal = data?.goal;
  const share = goal ? Math.min(100, (goal.received_usd_minor / goal.goal_minor) * 100) : 0;
  const maxMonth = Math.max(1, ...(data?.by_month ?? []).map((m) => m.usd_minor));
  return (
    <section className="stack" data-testid="crm-money">
      <p className="banner" data-testid="crm-owner-only">{t("crm2.ownerOnly")}</p>
      <PeriodPicker year={year} month={month} onChange={(y, m) => { setYear(y); setMonth(m); }} testId="crm-money-period" />
      {money.isLoading && <p className="muted">{t("app.loading")}</p>}
      {money.isError && <p className="form-error" role="alert">{crmError(money.error)}</p>}
      {data && goal && (
        <>
          <section className="panel stack" data-testid="crm-goal">
            <h2>{t("crm2.goal", { amount: formatMoney(goal.goal_minor, "USD") })}</h2>
            <div className="progress" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(share)}><span style={{ width: `${share}%` }} /></div>
            <p data-testid="crm-goal-progress">
              {t("crm2.goalProgress", { amount: formatMoney(goal.received_usd_minor, "USD"), percent: share.toLocaleString("ru-RU", { maximumFractionDigits: 2 }), date: formatDate(goal.goal_start) })}
            </p>
            <p className="small muted">{t("crm2.goalNote")}</p>
            <div className="actions-row"><button type="button" className="btn btn--small" onClick={() => setGoalOpen(true)} data-testid="crm-goal-edit">{t("crm2.goalEdit")}</button></div>
          </section>
          <section className="panel" data-testid="crm-money-period-total">
            <h2>{month ? t("crm2.receivedIn", { period: `${t(`crm2.months.${month}`)} ${year}` }) : t("crm2.receivedIn", { period: year })}</h2>
            <p className="money-big" data-testid="crm-money-total"><Money minor={data.received_usd_minor} currency={"USD"} /></p>
            <dl className="kv">
              <dt>{t("crm2.services")}</dt><dd data-testid="crm-money-services"><Money minor={data.services_usd_minor} currency={"USD"} /></dd>
              <dt>{t("crm2.commissionNet")}</dt><dd data-testid="crm-money-commissions"><Money minor={data.commissions_net_usd_minor} currency={"USD"} /></dd>
              {BRANDS.map((b) => <Fragment key={b}><dt>{t(`crm.brands.${b}`)}</dt><dd><Money minor={data.by_brand[b] ?? 0} currency={"USD"} /></dd></Fragment>)}
              {DIRECTIONS.map((d) => <Fragment key={d}><dt>{t(`crm.directions.${d}`)}</dt><dd><Money minor={data.by_direction[d] ?? 0} currency={"USD"} /></dd></Fragment>)}
            </dl>
            {data.missing_usd > 0 && <p className="small warn">{t("crm2.missingUsd", { count: data.missing_usd })}</p>}
            <p className="small muted">{t("crm2.moneyNote")}</p>
          </section>
          <section className="panel" data-testid="crm-money-months">
            <h2>{t("crm2.byMonth", { year })}</h2>
            <ul className="mini-list report-list">
              {data.by_month.map((m) => (
                <li key={m.month} className="report-row">
                  <span className="report-row__label">{t(`crm2.months.${m.month}`)}</span>
                  <span className="report-row__bar" aria-hidden="true"><span style={{ width: `${(m.usd_minor / maxMonth) * 100}%` }} /></span>
                  <span className="report-row__count"><Money minor={m.usd_minor} currency={"USD"} /></span>
                </li>
              ))}
            </ul>
          </section>
          <section className="panel" data-testid="crm-money-expected">
            <h2>{t("crm2.expectedApart")}</h2>
            <dl className="kv">
              <dt>{t("crm2.services")}</dt><dd>{sumText(data.expected_services)}</dd>
            </dl>
            <ul className="mini-list">
              {data.expected_commissions.map((c) => (
                <li key={c.id} className="crm-case">
                  <span><Money minor={c.amount_minor} currency={c.currency} /> · {c.university_name ?? "—"}</span>
                  <span className={`mini-list__meta${c.overdue ? " warn" : ""}`}>{t("crm2.expectedOn", { date: formatDate(c.due_date) })}{c.overdue ? ` · ${t("crm2.overdue")}` : ""}</span>
                </li>
              ))}
            </ul>
          </section>
        </>
      )}
      {goalOpen && goal && <GoalDialog goal={goal} onClose={() => setGoalOpen(false)} />}
    </section>
  );
}

function GoalDialog({ goal, onClose }: { goal: { goal_minor: number; goal_start: string }; onClose(): void }) {
  const { t } = useTranslation();
  const crmError = useCrmError();
  const [amount, setAmount] = useState(minorText(goal.goal_minor, "USD"));
  const [start, setStart] = useState(goal.goal_start);
  const [error, setError] = useState<string | null>(null);
  const minor = toMinor(amount, "USD");
  const save = useCrmMutation(() => crmApi.moneySettings({ goal_minor: minor, goal_start: start }));
  return (
    <Modal title={t("crm2.goalEdit")} onClose={onClose}>
      <form
        className="stack" data-testid="crm-goal-form"
        onSubmit={(e) => { e.preventDefault(); save.mutate(undefined, { onSuccess: onClose, onError: (err) => setError(crmError(err)) }); }}
      >
        <label className="field"><span>{t("crm2.goalAmount")}</span>
          <input inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} data-testid="crm-goal-amount" />
        </label>
        <label className="field"><span>{t("crm2.goalStart")}</span>
          <input type="date" value={start} onChange={(e) => setStart(e.target.value)} data-testid="crm-goal-start" />
        </label>
        {error && <p className="form-error" role="alert">{error}</p>}
        <button type="submit" className="btn btn--primary" disabled={!minor || !start || save.isPending} data-testid="crm-goal-save">{t("app.save")}</button>
      </form>
    </Modal>
  );
}

// ------------------------------------------------------------------ the Excel export

export function ExportDialog({ onClose }: { onClose(): void }) {
  const { t } = useTranslation();
  const meta = useCrmMeta();
  const crmError = useCrmError();
  const month = (meta.data?.today ?? new Date().toISOString()).slice(0, 7);
  const [start, setStart] = useState(month);
  const [end, setEnd] = useState(month);
  const [brand, setBrand] = useState("");
  const [managerId, setManagerId] = useState("");
  const [statusId, setStatusId] = useState("");
  const [closed, setClosed] = useState(false);
  const [pin, setPin] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const file = await downloadExport({
        pin, start, end, brand: brand || null, manager_id: managerId || null, lead_status_id: statusId ? Number(statusId) : null, closed,
      });
      saveFile(file.blob, file.name);
      onClose();
    } catch (err) {
      setError(crmError(err));
      setPin("");
    } finally {
      setBusy(false);
    }
  }
  return (
    <Modal title={t("crm2.exportTitle")} onClose={onClose}>
      <form className="stack" onSubmit={submit} data-testid="crm-export-form">
        <p className="small muted">{t("crm2.exportNote")}</p>
        <div className="row">
          <label className="field"><span>{t("crm2.from")}</span>
            <input type="month" value={start} onChange={(e) => setStart(e.target.value)} data-testid="crm-export-start" />
          </label>
          <label className="field"><span>{t("crm2.to")}</span>
            <input type="month" value={end} onChange={(e) => setEnd(e.target.value)} data-testid="crm-export-end" />
          </label>
        </div>
        <div className="row">
          <select aria-label={t("crm.fields.brand")} value={brand} onChange={(e) => setBrand(e.target.value)}>
            <option value="">{t("crm.allBrands")}</option>
            {BRANDS.map((b) => <option key={b} value={b}>{t(`crm.brands.${b}`)}</option>)}
          </select>
          <select aria-label={t("crm.fields.manager_id")} value={managerId} onChange={(e) => setManagerId(e.target.value)}>
            <option value="">{t("crm.allManagers")}</option>
            {meta.data?.managers.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
          </select>
          <select aria-label={t("crm2.leadStatus")} value={statusId} onChange={(e) => setStatusId(e.target.value)} data-testid="crm-export-status">
            <option value="">{t("crm2.allStatuses")}</option>
            {meta.data?.lead_statuses.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
          </select>
        </div>
        <label className="check"><input type="checkbox" checked={closed} onChange={(e) => setClosed(e.target.checked)} /> {t("crm2.withClosed")}</label>
        <label className="field"><span>{t("crm2.pinAgain")}</span>
          <input type="password" inputMode="numeric" autoComplete="off" maxLength={12} value={pin} onChange={(e) => setPin(e.target.value)} data-testid="crm-export-pin" />
        </label>
        {error && <p className="form-error" role="alert" data-testid="crm-error">{error}</p>}
        <button type="submit" className="btn btn--primary" disabled={busy || pin.length < 4 || !start || !end} data-testid="crm-export-save">{busy ? t("app.loading") : t("crm2.download")}</button>
      </form>
    </Modal>
  );
}
