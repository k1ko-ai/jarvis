/**
 * CRM-2: lead statuses — the outcome of the last call, apart from the 9 stages (owner's list, colours of
 * the owner's Google sheet) — and the report «Где теряем лиды» (counts only, no names or phones).
 */
import { useState, type FormEvent, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import {
  BRANDS, CLOSE_REASONS, LEAD_COLORS, LEAD_GROUPS, SOURCES, crmApi, formatDate, needsContractStage, useCrmMeta, useCrmMutation, useLeadReport,
  type Case, type LeadStatus,
} from "../../api/crm";
import { Modal } from "../../components/Modal";
import { useToast } from "../../components/Toasts";
import { useCrmError } from "./CrmPage";

export function LeadChip({ status }: { status: LeadStatus | undefined | null }) {
  const { t } = useTranslation();
  if (!status) return <span className="tag tag--quiet" data-testid="crm-lead-chip">{t("crm2.noLeadStatus")}</span>;
  return (
    <span className="tag lead-chip" style={{ background: status.fill, color: status.text, borderColor: status.fill }} title={status.hint} data-testid="crm-lead-chip">
      {status.name}
    </span>
  );
}

/** The case card's «Статус лида»: the chip, the call date and the form to set both. */
export function LeadStatusBlock({ item }: { item: Case }) {
  const { t } = useTranslation();
  const meta = useCrmMeta();
  const toast = useToast();
  const crmError = useCrmError();
  const statuses = meta.data?.lead_statuses ?? [];
  const current = statuses.find((s) => s.id === item.lead_status_id);
  const [statusId, setStatusId] = useState<string>(item.lead_status_id ? String(item.lead_status_id) : "");
  const [day, setDay] = useState(item.call_date ?? meta.data?.today ?? "");
  const save = useCrmMutation(() => crmApi.setLeadStatus(item.id, statusId ? Number(statusId) : null, day || (meta.data?.today ?? "")));
  const changed = statusId !== (item.lead_status_id ? String(item.lead_status_id) : "") || (day && day !== item.call_date);
  return (
    <section className="panel stack" data-testid="crm-lead-block">
      <h2>{t("crm2.leadStatus")}: <LeadChip status={current} />{item.call_date && <span className="small muted"> · {t("crm2.calledOn", { date: formatDate(item.call_date) })}</span>}</h2>
      <p className="small muted">{t("crm2.leadHint")}</p>
      {needsContractStage(item, current) && (
        <p className="banner banner--warn" role="status" data-testid="crm-contract-stage">{t("crm2.contractStage", { stage: item.stage })}</p>
      )}
      {!item.closed && (
        <form
          className="row"
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            save.mutate(undefined, { onError: (err) => toast.show(crmError(err), "error") });
          }}
        >
          <label className="field"><span>{t("crm2.leadStatus")}</span>
            <select value={statusId} onChange={(e) => setStatusId(e.target.value)} data-testid="crm-lead-select">
              <option value="">{t("crm2.noLeadStatus")}</option>
              {statuses.filter((s) => !s.archived || s.id === item.lead_status_id).map((s) => (
                <option key={s.id} value={s.id}>{s.name} — {s.hint}</option>
              ))}
            </select>
          </label>
          <label className="field"><span>{t("crm2.callDate")}</span>
            <input type="date" value={day} max={meta.data?.today} onChange={(e) => setDay(e.target.value)} data-testid="crm-call-date" />
          </label>
          <button type="submit" className="btn" disabled={!changed || save.isPending} data-testid="crm-lead-save">{t("app.save")}</button>
        </form>
      )}
    </section>
  );
}

// ------------------------------------------------------------------ the owner's list

export function LeadStatusesTab() {
  const { t } = useTranslation();
  const meta = useCrmMeta();
  const toast = useToast();
  const crmError = useCrmError();
  const [editing, setEditing] = useState<LeadStatus | "new" | null>(null);
  const update = useCrmMutation(({ id, body }: { id: number; body: Record<string, unknown> }) => crmApi.updateLeadStatus(id, body));
  const onError = (e: unknown) => toast.show(crmError(e), "error");
  const items = meta.data?.lead_statuses ?? [];
  const active = items.filter((s) => !s.archived);
  function move(status: LeadStatus, delta: number) {
    const index = active.findIndex((s) => s.id === status.id);
    const other = active[index + delta];
    if (!other) return;
    update.mutate({ id: status.id, body: { position: other.position } }, { onError });
    update.mutate({ id: other.id, body: { position: status.position } }, { onError });
  }
  return (
    <section className="panel stack" data-testid="crm-lead-statuses">
      <p className="small muted">{t("crm2.statusesNote")}</p>
      <ul className="mini-list">
        {items.map((s, index) => (
          <li key={s.id} className="crm-case" data-testid="crm-lead-status-row">
            <span><LeadChip status={s} /> <span className="small muted">{s.hint} · {t(`crm2.groups.${s.group}`)}</span>{s.archived && <span className="tag tag--quiet">{t("crm.archived")}</span>}</span>
            <span className="actions-row">
              {!s.archived && (
                <>
                  <button type="button" className="btn btn--small btn--ghost" aria-label={t("crm2.up")} disabled={index === 0 || update.isPending} onClick={() => move(s, -1)}>↑</button>
                  <button type="button" className="btn btn--small btn--ghost" aria-label={t("crm2.down")} disabled={index === active.length - 1 || update.isPending} onClick={() => move(s, 1)}>↓</button>
                </>
              )}
              <button type="button" className="btn btn--small" onClick={() => setEditing(s)} data-testid="crm-lead-status-edit">{t("crm.edit")}</button>
              <button type="button" className="btn btn--small btn--ghost" onClick={() => update.mutate({ id: s.id, body: { archived: !s.archived } }, { onError })} data-testid="crm-lead-status-archive">
                {s.archived ? t("crm.restore") : t("crm.archive")}
              </button>
            </span>
          </li>
        ))}
      </ul>
      <div className="actions-row">
        <button type="button" className="btn" onClick={() => setEditing("new")} data-testid="crm-lead-status-add">{t("crm2.addStatus")}</button>
      </div>
      {editing && <StatusDialog status={editing === "new" ? null : editing} onClose={() => setEditing(null)} />}
    </section>
  );
}

function StatusDialog({ status, onClose }: { status: LeadStatus | null; onClose(): void }) {
  const { t } = useTranslation();
  const meta = useCrmMeta();
  const crmError = useCrmError();
  const [name, setName] = useState(status?.name ?? "");
  const [hint, setHint] = useState(status?.hint ?? "");
  const [color, setColor] = useState(status?.color ?? "light_gray");
  const [group, setGroup] = useState(status?.group ?? "thinking");
  const [error, setError] = useState<string | null>(null);
  const save = useCrmMutation((body: Record<string, unknown>) => (status ? crmApi.updateLeadStatus(status.id, body) : crmApi.addLeadStatus(body)));
  const swatch = meta.data?.lead_colors[color];
  async function submit(e: FormEvent) {
    e.preventDefault();
    try {
      await save.mutateAsync({ name, hint, color, group });
      onClose();
    } catch (err) {
      setError(crmError(err));
    }
  }
  return (
    <Modal title={status ? t("crm2.editStatus") : t("crm2.addStatus")} onClose={onClose}>
      <form className="stack" onSubmit={submit} data-testid="crm-lead-status-form">
        <label className="field"><span>{t("crm2.statusName")}</span>
          <input maxLength={60} value={name} onChange={(e) => setName(e.target.value)} data-testid="crm-lead-status-name" />
        </label>
        <label className="field"><span>{t("crm2.statusHint")}</span>
          <input maxLength={120} value={hint} onChange={(e) => setHint(e.target.value)} data-testid="crm-lead-status-hint" />
        </label>
        <div className="row">
          <label className="field"><span>{t("crm2.color")}</span>
            <select value={color} onChange={(e) => setColor(e.target.value)} data-testid="crm-lead-status-color">
              {LEAD_COLORS.map((c) => <option key={c} value={c}>{t(`crm2.colors.${c}`)}</option>)}
            </select>
          </label>
          <label className="field"><span>{t("crm2.group")}</span>
            <select value={group} onChange={(e) => setGroup(e.target.value)} data-testid="crm-lead-status-group">
              {LEAD_GROUPS.map((g) => <option key={g} value={g}>{t(`crm2.groups.${g}`)}</option>)}
            </select>
          </label>
        </div>
        {swatch && <p><span className="tag lead-chip" style={{ background: swatch.fill, color: swatch.text, borderColor: swatch.fill }}>{name || t("crm2.statusName")}</span></p>}
        {error && <p className="form-error" role="alert" data-testid="crm-error">{error}</p>}
        <button type="submit" className="btn btn--primary" disabled={!name.trim() || save.isPending} data-testid="crm-lead-status-save">{t("app.save")}</button>
      </form>
    </Modal>
  );
}

// ------------------------------------------------------------------ «Где теряем лиды»

export function PeriodPicker({ year, month, onChange, testId }: { year: number; month: number | null; onChange(y: number, m: number | null): void; testId: string }) {
  const { t } = useTranslation();
  const now = new Date().getFullYear();
  const years = Array.from({ length: Math.max(1, now - 2025 + 2) }, (_, i) => 2025 + i);
  return (
    <div className="crm-filters" data-testid={testId}>
      <select aria-label={t("crm2.year")} value={year} onChange={(e) => onChange(Number(e.target.value), month)} data-testid={`${testId}-year`}>
        {years.map((y) => <option key={y} value={y}>{y}</option>)}
      </select>
      <select aria-label={t("crm2.month")} value={month ?? ""} onChange={(e) => onChange(year, e.target.value ? Number(e.target.value) : null)} data-testid={`${testId}-month`}>
        <option value="">{t("crm2.wholeYear")}</option>
        {Array.from({ length: 12 }, (_, i) => i + 1).map((m) => <option key={m} value={m}>{t(`crm2.months.${m}`)}</option>)}
      </select>
    </div>
  );
}

function Counts({ title, rows, total, testId }: { title: string; rows: { key: string; label: ReactNode; count: number }[]; total: number; testId: string }) {
  const { t } = useTranslation();
  const max = Math.max(1, ...rows.map((r) => r.count));
  return (
    <section className="panel" data-testid={testId}>
      <h2>{title}</h2>
      {!rows.length && <p className="muted small">{t("crm.debts.none")}</p>}
      <ul className="mini-list report-list">
        {rows.map((r) => (
          <li key={r.key} className="report-row">
            <span className="report-row__label">{r.label}</span>
            <span className="report-row__bar" aria-hidden="true"><span style={{ width: `${(r.count / max) * 100}%` }} /></span>
            <span className="report-row__count">{r.count}{total ? ` · ${Math.round((r.count / total) * 100)}%` : ""}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}

export function ReportsTab() {
  const { t } = useTranslation();
  const today = new Date();
  const [year, setYear] = useState(today.getFullYear());
  const [month, setMonth] = useState<number | null>(today.getMonth() + 1);
  const report = useLeadReport(year, month);
  const crmError = useCrmError();
  const data = report.data;
  const sorted = (bucket: Record<string, number>) => Object.entries(bucket).sort((a, b) => b[1] - a[1]);
  const statuses = new Map((data?.statuses ?? []).map((s) => [String(s.id), s]));
  const managers = new Map((data?.managers ?? []).map((m) => [m.id, m.name]));
  const closedTotal = data ? Object.values(data.closed_by_reason).reduce((a, b) => a + b, 0) : 0;
  return (
    <section className="stack" data-testid="crm-report">
      <PeriodPicker year={year} month={month} onChange={(y, m) => { setYear(y); setMonth(m); }} testId="crm-report-period" />
      {report.isLoading && <p className="muted">{t("app.loading")}</p>}
      {report.isError && <p className="form-error" role="alert">{crmError(report.error)}</p>}
      {data && (
        <>
          <p className="banner" data-testid="crm-report-total">{t("crm2.leadsTotal", { count: data.total })}</p>
          <Counts
            title={t("crm2.byStatus")} total={data.total} testId="crm-report-status"
            rows={sorted(data.by_status).map(([k, v]) => ({ key: k, count: v, label: k === "none" ? <LeadChip status={null} /> : <LeadChip status={statuses.get(k)} /> }))}
          />
          <Counts
            title={t("crm2.byGroup")} total={data.total} testId="crm-report-group"
            rows={sorted(data.by_group).map(([k, v]) => ({ key: k, count: v, label: k === "none" ? t("crm2.noLeadStatus") : t(`crm2.groups.${k}`) }))}
          />
          <Counts
            title={t("crm2.byBrand")} total={data.total} testId="crm-report-brand"
            rows={sorted(data.by_brand).filter(([k]) => (BRANDS as string[]).includes(k)).map(([k, v]) => ({ key: k, count: v, label: t(`crm.brands.${k}`) }))}
          />
          <Counts
            title={t("crm2.bySource")} total={data.total} testId="crm-report-source"
            rows={sorted(data.by_source).map(([k, v]) => ({ key: k, count: v, label: (SOURCES as readonly string[]).includes(k) ? t(`crm.sources.${k}`) : "—" }))}
          />
          <Counts
            title={t("crm2.byManager")} total={data.total} testId="crm-report-manager"
            rows={sorted(data.by_manager).map(([k, v]) => ({ key: k, count: v, label: k === "none" ? t("crm.noManager") : managers.get(k) ?? "—" }))}
          />
          <Counts
            title={t("crm2.closedByReason")} total={closedTotal} testId="crm-report-closed"
            rows={sorted(data.closed_by_reason).map(([k, v]) => ({ key: k, count: v, label: (CLOSE_REASONS as readonly string[]).includes(k) ? t(`crm.reasons.${k}`) : k }))}
          />
          <Counts
            title={t("crm2.closedByStage")} total={closedTotal} testId="crm-report-closed-stage"
            rows={sorted(data.closed_by_stage).map(([k, v]) => ({ key: k, count: v, label: `${k}. ${t(`crm.stages.${k}`)}` }))}
          />
        </>
      )}
    </section>
  );
}
