/**
 * CRM-1 (D-74): «Дела» by the 9 stages, «Клиенты», «Долги» and «Менеджеры». Owner only; made-up
 * data only until the checklist before real clients is done (CG-1 banner on every CRM screen).
 * CRM-2 (D-75): «Шаблоны документов», «Статусы лидов», «Отчёты»; in Personal only, «Вузы», «Деньги»
 * and the Excel export.
 */
import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import {
  BRANDS, CURRENCIES, DIRECTIONS, LANGUAGES, SOURCES, STAGES, crmApi, crmRefusal, formatDate, toMinor,
  useCases, useClient, useClients, useCrmMeta, useCrmMutation, useCrmScope, useDebts, usePhoneLookup,
  type Case, type CaseFilters, type Client, type Currency, type DebtItem,
} from "../../api/crm";
import { DocsBadge, TemplatesTab } from "./CrmDocs";
import { LeadChip, LeadStatusesTab, ReportsTab } from "./CrmLeads";
import { ExportDialog, MoneyTab, UniversitiesTab } from "./CrmMoney";
import { ApiError } from "../../api/client";
import { Modal } from "../../components/Modal";
import { useErrorText, useToast } from "../../components/Toasts";
import { Money } from "./Money";

const TABS = ["cases", "clients", "debts", "reports", "templates", "leads", "managers", "universities", "money"] as const;
const PERSONAL_TABS: readonly string[] = ["universities", "money"];
type Tab = (typeof TABS)[number];

export function CgBanner() {
  const { t } = useTranslation();
  return <p className="banner banner--warn" data-testid="crm-cg1">{t("crm.cg1")}</p>;
}

/** «похоже на номер паспорта» for a refused field, else the usual error text. */
export function useCrmError() {
  const { t } = useTranslation();
  const errorText = useErrorText();
  return (error: unknown) => {
    const refusal = crmRefusal(error);
    if (refusal) return t("crm.refused", { field: t(`crm.fields.${refusal.field}`, { defaultValue: refusal.field }), reason: t(`profile.reasons.${refusal.reason}`, { defaultValue: refusal.reason }) });
    const field = error instanceof ApiError && typeof error.details.field === "string" ? error.details.field : null;
    if (field && (error as ApiError).code.startsWith("crm_")) {
      return t("crm.fieldError", { error: errorText(error), field: t(`crm.fields.${field}`, { defaultValue: field }) });
    }
    if (error instanceof ApiError && error.code === "memory_locked") return t("crm.locked");
    return errorText(error);
  };
}

export function StageName({ stage }: { stage: number }) {
  const { t } = useTranslation();
  return <>{stage}. {t(`crm.stages.${stage}`)}</>;
}

export default function CrmPage() {
  const { t } = useTranslation();
  const [params, setParams] = useSearchParams();
  const scope = useCrmScope();
  const tabs = TABS.filter((name) => scope.personal || !PERSONAL_TABS.includes(name));
  const tab: Tab = (tabs as readonly string[]).includes(params.get("tab") ?? "") ? (params.get("tab") as Tab) : "cases";
  return (
    <div className="page crm" data-testid="crm-page">
      <h1 className="page__title">{t("crm.title")}</h1>
      <CgBanner />
      <div className="chips" role="tablist" aria-label={t("crm.title")}>
        {tabs.map((name) => (
          <button
            key={name} type="button" role="tab" aria-selected={tab === name} data-testid={`crm-tab-${name}`}
            className="chip" onClick={() => setParams({ tab: name })}
          >
            {t(`crm.tabs.${name}`)}
          </button>
        ))}
      </div>
      {tab === "cases" && <CasesTab />}
      {tab === "clients" && <ClientsTab />}
      {tab === "debts" && <DebtsTab />}
      {tab === "managers" && <ManagersTab />}
      {tab === "reports" && <ReportsTab />}
      {tab === "templates" && <TemplatesTab />}
      {tab === "leads" && <LeadStatusesTab />}
      {tab === "universities" && <UniversitiesTab />}
      {tab === "money" && <MoneyTab />}
    </div>
  );
}

// ------------------------------------------------------------------ cases

function CasesTab() {
  const { t } = useTranslation();
  const meta = useCrmMeta();
  const [filters, setFilters] = useState<CaseFilters>({});
  const [adding, setAdding] = useState(false);
  const [exporting, setExporting] = useState(false);
  const scope = useCrmScope();
  const cases = useCases(filters);
  const crmError = useCrmError();
  const set = (patch: CaseFilters) => setFilters((f) => ({ ...f, ...patch }));
  const items = cases.data?.items ?? [];
  return (
    <section className="stack">
      <div className="crm-filters">
        <select aria-label={t("crm.fields.brand")} value={filters.brand ?? ""} onChange={(e) => set({ brand: e.target.value })} data-testid="crm-filter-brand">
          <option value="">{t("crm.allBrands")}</option>
          {BRANDS.map((b) => <option key={b} value={b}>{t(`crm.brands.${b}`)}</option>)}
        </select>
        <select aria-label={t("crm.fields.manager_id")} value={filters.manager_id ?? ""} onChange={(e) => set({ manager_id: e.target.value })} data-testid="crm-filter-manager">
          <option value="">{t("crm.allManagers")}</option>
          {meta.data?.managers.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
        </select>
        <select aria-label={t("crm.fields.stage")} value={filters.stage ?? ""} onChange={(e) => set({ stage: e.target.value })} data-testid="crm-filter-stage">
          <option value="">{t("crm.allStages")}</option>
          {STAGES.map((s) => <option key={s} value={s}>{s}. {t(`crm.stages.${s}`)}</option>)}
        </select>
        <select aria-label={t("crm2.leadStatus")} value={filters.lead_status_id ?? ""} onChange={(e) => set({ lead_status_id: e.target.value })} data-testid="crm-filter-lead">
          <option value="">{t("crm2.allStatuses")}</option>
          {meta.data?.lead_statuses.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
        </select>
        <input type="search" placeholder={t("crm.search")} value={filters.q ?? ""} onChange={(e) => set({ q: e.target.value })} data-testid="crm-search" />
        <label className="check"><input type="checkbox" checked={!!filters.closed} onChange={(e) => set({ closed: e.target.checked })} data-testid="crm-show-closed" /> {t("crm.showClosed")}</label>
        <button type="button" className="btn btn--primary" onClick={() => setAdding(true)} data-testid="crm-new-case">{t("crm.addCase")}</button>
        {scope.personal && <button type="button" className="btn" onClick={() => setExporting(true)} data-testid="crm-export">{t("crm2.export")}</button>}
      </div>
      {cases.isLoading && <p className="muted">{t("app.loading")}</p>}
      {cases.isError && <p className="form-error" role="alert">{crmError(cases.error)}</p>}
      {cases.isSuccess && !items.length && <p className="muted">{t("crm.noCases")}</p>}
      {filters.closed ? (
        <ul className="mini-list">{items.map((c) => <CaseRow key={c.id} item={c} />)}</ul>
      ) : (
        <div className="crm-board">
          {STAGES.filter((s) => items.some((c) => c.stage === s)).map((stage) => (
            <section key={stage} className="crm-column" data-testid={`crm-stage-${stage}`}>
              <h2 className="eyebrow"><StageName stage={stage} /> · {items.filter((c) => c.stage === stage).length}</h2>
              <ul className="mini-list">{items.filter((c) => c.stage === stage).map((c) => <CaseRow key={c.id} item={c} />)}</ul>
            </section>
          ))}
        </div>
      )}
      {adding && <NewCaseDialog onClose={() => setAdding(false)} />}
      {exporting && <ExportDialog onClose={() => setExporting(false)} />}
    </section>
  );
}

function CaseRow({ item }: { item: Case }) {
  const { t } = useTranslation();
  const meta = useCrmMeta();
  const status = meta.data?.lead_statuses.find((s) => s.id === item.lead_status_id);
  return (
    <li className="crm-case" data-testid="crm-case">
      <Link className="link" to={`/crm/cases/${item.id}`}>{item.client_name}</Link>
      <span className="crm-case__tags">{status && <LeadChip status={status} />}<DocsBadge item={item} /></span>
      <span className="mini-list__meta">
        {t(`crm.brands.${item.brand}`)} · {item.visa_country} · {item.visa_type}
        {item.manager_name ? ` · ${item.manager_name}` : ""}
        {item.closed && ` · ${t("crm.closedAt", { stage: item.closed_stage })} · ${t(`crm.reasons.${item.close_reason}`)}`}
      </span>
    </li>
  );
}

interface ClientDraft { name: string; phone: string; country: string; language: string; source: string; note: string }
const EMPTY_CLIENT: ClientDraft = { name: "", phone: "", country: "Узбекистан", language: "ru", source: "telegram", note: "" };

function ClientFields({ draft, set, withPhone = true }: { draft: ClientDraft; set(p: Partial<ClientDraft>): void; withPhone?: boolean }) {
  const { t } = useTranslation();
  return (
    <>
      {withPhone && (
        <label className="field"><span>{t("crm.fields.phone")}</span>
          <input inputMode="tel" autoComplete="off" value={draft.phone} onChange={(e) => set({ phone: e.target.value })} placeholder="+998 00 000-00-01" data-testid="crm-phone" />
        </label>
      )}
      <label className="field"><span>{t("crm.fields.name")}</span>
        <input maxLength={120} value={draft.name} onChange={(e) => set({ name: e.target.value })} data-testid="crm-name" />
      </label>
      <div className="row">
        <label className="field"><span>{t("crm.fields.country")}</span>
          <input maxLength={80} value={draft.country} onChange={(e) => set({ country: e.target.value })} data-testid="crm-country" />
        </label>
        <label className="field"><span>{t("crm.fields.language")}</span>
          <select value={draft.language} onChange={(e) => set({ language: e.target.value })} data-testid="crm-language">
            {LANGUAGES.map((l) => <option key={l} value={l}>{l.toUpperCase()}</option>)}
          </select>
        </label>
        <label className="field"><span>{t("crm.fields.source")}</span>
          <select value={draft.source} onChange={(e) => set({ source: e.target.value })} data-testid="crm-source">
            {SOURCES.map((s) => <option key={s} value={s}>{t(`crm.sources.${s}`)}</option>)}
          </select>
        </label>
      </div>
      <label className="field"><span>{t("crm.fields.note")}</span>
        <textarea rows={2} maxLength={1000} value={draft.note} onChange={(e) => set({ note: e.target.value })} data-testid="crm-client-note" />
      </label>
    </>
  );
}

export function NewCaseDialog({ onClose, client }: { onClose(): void; client?: Client }) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const crmError = useCrmError();
  const meta = useCrmMeta();
  const [draft, setDraft] = useState<ClientDraft>(EMPTY_CLIENT);
  const [chosen, setChosen] = useState<Client | null>(client ?? null);
  const [brand, setBrand] = useState("dreams");
  const [direction, setDirection] = useState("visa");
  const [visaCountry, setVisaCountry] = useState("");
  const [visaType, setVisaType] = useState("");
  const [managerId, setManagerId] = useState("");
  const [price, setPrice] = useState("");
  const [currency, setCurrency] = useState<Currency>("USD");
  const [error, setError] = useState<string | null>(null);
  const lookup = usePhoneLookup(chosen ? "" : draft.phone);
  const match = chosen ? null : lookup.data?.match ?? null;
  const create = useCrmMutation(crmApi.createCase);
  const priceMinor = price.trim() ? toMinor(price, currency) : null;
  const badPrice = price.trim() !== "" && priceMinor === null;

  async function submit(event: FormEvent) {
    event.preventDefault();
    setError(null);
    const body: Record<string, unknown> = {
      brand, direction, visa_country: visaCountry, visa_type: visaType, manager_id: managerId || null,
      ...(priceMinor ? { price_minor: priceMinor, price_currency: currency } : {}),
    };
    if (chosen) body.client_id = chosen.id;
    else body.client = { ...draft, note: draft.note || null };
    try {
      const created = await create.mutateAsync(body);
      onClose();
      navigate(`/crm/cases/${created.id}`);
    } catch (e) {
      setError(crmError(e));
    }
  }

  return (
    <Modal title={t("crm.newCase")} onClose={onClose}>
      <form className="stack" onSubmit={submit} data-testid="crm-new-case-form">
        {chosen ? (
          <p className="banner banner--ok" data-testid="crm-chosen-client">
            {t("crm.forClient", { name: chosen.name, phone: chosen.phone })}
            {!client && <button type="button" className="link-btn" onClick={() => setChosen(null)}>{t("crm.otherClient")}</button>}
          </p>
        ) : (
          <>
            <ClientFields draft={draft} set={(p) => setDraft((d) => ({ ...d, ...p }))} />
            {match && (
              <div className="banner banner--warn" role="alert" data-testid="crm-duplicate">
                {t("crm.duplicate", { name: match.name, count: match.cases ?? 0 })}{" "}
                <button type="button" className="btn btn--small" onClick={() => setChosen(match)} data-testid="crm-use-existing">{t("crm.useExisting")}</button>{" "}
                <Link className="link" to={`/crm/clients/${match.id}`} onClick={onClose}>{t("crm.open")}</Link>
              </div>
            )}
          </>
        )}
        <div className="row">
          <label className="field"><span>{t("crm.fields.brand")}</span>
            <select value={brand} onChange={(e) => setBrand(e.target.value)} data-testid="crm-brand">
              {BRANDS.map((b) => <option key={b} value={b}>{t(`crm.brands.${b}`)}</option>)}
            </select>
          </label>
          <label className="field"><span>{t("crm.fields.direction")}</span>
            <select value={direction} onChange={(e) => setDirection(e.target.value)} data-testid="crm-direction">
              {DIRECTIONS.map((d) => <option key={d} value={d}>{t(`crm.directions.${d}`)}</option>)}
            </select>
          </label>
        </div>
        <div className="row">
          <label className="field"><span>{t("crm.fields.visa_country")}</span>
            <input maxLength={80} value={visaCountry} onChange={(e) => setVisaCountry(e.target.value)} data-testid="crm-visa-country" />
          </label>
          <label className="field"><span>{t("crm.fields.visa_type")}</span>
            <input maxLength={80} value={visaType} onChange={(e) => setVisaType(e.target.value)} placeholder={t("crm.visaTypeHint")} data-testid="crm-visa-type" />
          </label>
        </div>
        <label className="field"><span>{t("crm.fields.manager_id")}</span>
          <select value={managerId} onChange={(e) => setManagerId(e.target.value)} data-testid="crm-manager">
            <option value="">{t("crm.noManager")}</option>
            {meta.data?.managers.filter((m) => m.active).map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
          </select>
        </label>
        <div className="row">
          <label className="field"><span>{t("crm.fields.price_minor")}</span>
            <input inputMode="decimal" autoComplete="off" value={price} onChange={(e) => setPrice(e.target.value)} aria-invalid={badPrice} data-testid="crm-price" />
          </label>
          <label className="field"><span>{t("crm.fields.currency")}</span>
            <select value={currency} onChange={(e) => setCurrency(e.target.value as Currency)} data-testid="crm-price-currency">
              {CURRENCIES.map((c) => <option key={c} value={c}>{c}</option>)}
            </select>
          </label>
        </div>
        {badPrice && <p className="small warn" role="alert">{t("crm.badAmount")}</p>}
        {error && <p className="form-error" role="alert" data-testid="crm-error">{error}</p>}
        <button
          type="submit" className="btn btn--primary" data-testid="crm-create"
          disabled={create.isPending || badPrice || !visaCountry.trim() || !visaType.trim() || (!chosen && (!!match || !draft.name.trim() || !draft.phone.trim()))}
        >
          {t("app.create")}
        </button>
      </form>
    </Modal>
  );
}

// ------------------------------------------------------------------ clients

function ClientsTab() {
  const { t } = useTranslation();
  const [q, setQ] = useState("");
  const [archived, setArchived] = useState(false);
  const clients = useClients(q, archived);
  const crmError = useCrmError();
  const items = clients.data?.items ?? [];
  return (
    <section className="stack">
      <div className="crm-filters">
        <input type="search" placeholder={t("crm.search")} value={q} onChange={(e) => setQ(e.target.value)} data-testid="crm-client-search" />
        <label className="check"><input type="checkbox" checked={archived} onChange={(e) => setArchived(e.target.checked)} /> {t("crm.showArchived")}</label>
      </div>
      {clients.isLoading && <p className="muted">{t("app.loading")}</p>}
      {clients.isError && <p className="form-error" role="alert">{crmError(clients.error)}</p>}
      {clients.isSuccess && !items.length && <p className="muted">{t("crm.noClients")}</p>}
      <ul className="mini-list">
        {items.map((c) => (
          <li key={c.id} className="crm-case" data-testid="crm-client">
            <Link className="link" to={`/crm/clients/${c.id}`}>{c.name}</Link>
            <span className="mini-list__meta">{c.phone} · {c.country} · {t("crm.casesCount", { count: c.cases ?? 0 })}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}

export function CrmClientPage() {
  const { t } = useTranslation();
  const { id } = useParams();
  const toast = useToast();
  const crmError = useCrmError();
  const client = useClient(id);
  const [editing, setEditing] = useState(false);
  const [adding, setAdding] = useState(false);
  const archive = useCrmMutation(({ archived }: { archived: boolean }) => crmApi.archive(id ?? "", archived));
  const data = client.data;
  return (
    <div className="page crm" data-testid="crm-client-page">
      <p className="small"><Link className="link" to="/crm?tab=clients">← {t("crm.tabs.clients")}</Link></p>
      <CgBanner />
      {client.isLoading && <p className="muted">{t("app.loading")}</p>}
      {client.isError && <p className="form-error" role="alert">{crmError(client.error)}</p>}
      {data && (
        <>
          <h1 className="page__title">{data.name}{data.archived && <span className="tag tag--quiet">{t("crm.archived")}</span>}</h1>
          <section className="panel">
            <dl className="kv">
              <dt>{t("crm.fields.phone")}</dt><dd><a className="link" href={`tel:${data.phone.replace(/[^\d+]/g, "")}`}>{data.phone}</a></dd>
              <dt>{t("crm.fields.country")}</dt><dd>{data.country}</dd>
              <dt>{t("crm.fields.language")}</dt><dd>{data.language.toUpperCase()}</dd>
              <dt>{t("crm.fields.source")}</dt><dd>{t(`crm.sources.${data.source}`)}</dd>
              <dt>{t("crm.fields.note")}</dt><dd>{data.note ?? "—"}</dd>
            </dl>
            <div className="actions-row">
              <button type="button" className="btn" onClick={() => setEditing(true)} data-testid="crm-client-edit">{t("crm.edit")}</button>
              <button type="button" className="btn" onClick={() => setAdding(true)} data-testid="crm-client-new-case">{t("crm.newCase")}</button>
              <button
                type="button" className="btn btn--ghost" data-testid="crm-client-archive"
                onClick={() => archive.mutate({ archived: !data.archived }, { onError: (e) => toast.show(crmError(e), "error") })}
              >
                {data.archived ? t("crm.restore") : t("crm.archive")}
              </button>
            </div>
          </section>
          <section className="panel">
            <h2>{t("crm.tabs.cases")}</h2>
            <ul className="mini-list">{data.case_items.map((c) => <CaseRow key={c.id} item={c} />)}</ul>
          </section>
          {editing && <EditClientDialog client={data} onClose={() => setEditing(false)} />}
          {adding && <NewCaseDialog client={data} onClose={() => setAdding(false)} />}
        </>
      )}
    </div>
  );
}

function EditClientDialog({ client, onClose }: { client: Client; onClose(): void }) {
  const { t } = useTranslation();
  const crmError = useCrmError();
  const [draft, setDraft] = useState<ClientDraft>({ ...client, note: client.note ?? "" });
  const [error, setError] = useState<string | null>(null);
  const save = useCrmMutation((body: Record<string, unknown>) => crmApi.updateClient(client.id, body));
  async function submit(event: FormEvent) {
    event.preventDefault();
    try {
      await save.mutateAsync({ ...draft, note: draft.note || null });
      onClose();
    } catch (e) {
      setError(crmError(e));
    }
  }
  return (
    <Modal title={t("crm.editClient")} onClose={onClose}>
      <form className="stack" onSubmit={submit}>
        <ClientFields draft={draft} set={(p) => setDraft((d) => ({ ...d, ...p }))} />
        {error && <p className="form-error" role="alert" data-testid="crm-error">{error}</p>}
        <button type="submit" className="btn btn--primary" disabled={save.isPending} data-testid="crm-client-save">{t("app.save")}</button>
      </form>
    </Modal>
  );
}

// ------------------------------------------------------------------ debts

function DebtsTab() {
  const { t } = useTranslation();
  const debts = useDebts();
  const crmError = useCrmError();
  const data = debts.data;
  return (
    <section className="stack">
      {debts.isLoading && <p className="muted">{t("app.loading")}</p>}
      {debts.isError && <p className="form-error" role="alert">{crmError(debts.error)}</p>}
      {data && (
        <>
          <DebtBlock title={t("crm.debts.overdue")} items={data.overdue} testId="crm-debts-overdue" overdue />
          <DebtBlock title={t("crm.debts.upcoming")} items={data.upcoming} testId="crm-debts-upcoming" />
          <DebtBlock title={t("crm.debts.consular")} items={data.consular} testId="crm-debts-consular" />
        </>
      )}
    </section>
  );
}

function DebtBlock({ title, items, testId, overdue }: { title: string; items: DebtItem[]; testId: string; overdue?: boolean }) {
  const { t } = useTranslation();
  return (
    <section className="panel" data-testid={testId}>
      <h2>{title} · {items.length}</h2>
      {!items.length && <p className="muted small">{t("crm.debts.none")}</p>}
      <ul className="mini-list">
        {items.map((d) => (
          <li key={d.id} className="crm-case" data-testid="crm-debt">
            <Link className="link" to={`/crm/cases/${d.case_id}`}>{d.client_name}</Link>
            <span className="mini-list__meta">
              {d.label} · <strong><Money minor={d.amount_minor} currency={d.currency} /></strong> · {t(`crm.brands.${d.brand}`)} · {d.visa_country}
              {" · "}{overdue || d.days_overdue > 0
                ? <span className={overdue ? undefined : "warn"} data-testid={overdue ? undefined : "crm-consular-overdue"}>{t("crm.debts.since", { date: formatDate(d.due_date), days: d.days_overdue })}</span>
                : t("crm.debts.due", { date: formatDate(d.due_date) })}
            </span>
          </li>
        ))}
      </ul>
    </section>
  );
}

// ------------------------------------------------------------------ managers

function ManagersTab() {
  const { t } = useTranslation();
  const toast = useToast();
  const crmError = useCrmError();
  const meta = useCrmMeta();
  const [name, setName] = useState("");
  const add = useCrmMutation(crmApi.addManager);
  const update = useCrmMutation(({ id, active }: { id: string; active: boolean }) => crmApi.updateManager(id, { active }));
  return (
    <section className="panel stack">
      <p className="small muted">{t("crm.managersNote")}</p>
      <ul className="mini-list">
        {meta.data?.managers.map((m) => (
          <li key={m.id} className="crm-case" data-testid="crm-manager-row">
            <span>{m.name}{!m.active && <span className="tag tag--quiet">{t("crm.inactive")}</span>}</span>
            <button type="button" className="btn btn--small" onClick={() => update.mutate({ id: m.id, active: !m.active }, { onError: (e) => toast.show(crmError(e), "error") })}>
              {m.active ? t("crm.deactivate") : t("crm.activate")}
            </button>
          </li>
        ))}
      </ul>
      <form
        className="row"
        onSubmit={(e) => {
          e.preventDefault();
          add.mutate(name, { onSuccess: () => setName(""), onError: (err) => toast.show(crmError(err), "error") });
        }}
      >
        <input maxLength={80} value={name} onChange={(e) => setName(e.target.value)} placeholder={t("crm.managerName")} data-testid="crm-manager-name" />
        <button type="submit" className="btn" disabled={!name.trim() || add.isPending} data-testid="crm-manager-add">{t("crm.addManager")}</button>
      </form>
    </section>
  );
}

