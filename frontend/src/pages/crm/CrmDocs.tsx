/**
 * CRM-2: document checklists — the owner's templates by country, direction and visa type, and the case's
 * own copy (marks, «действует до», a note). No scans or photos (CG-1): only what is there and until when.
 */
import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import {
  DIRECTIONS, crmApi, formatDate, useCrmMutation, useTemplates,
  type Case, type CaseDoc, type DocTemplate, type TemplateItem,
} from "../../api/crm";
import { ConfirmDialog, Modal } from "../../components/Modal";
import { useToast } from "../../components/Toasts";
import { useCrmError } from "./CrmPage";

export function templateName(t: (key: string) => string, tpl: Pick<DocTemplate, "country" | "direction" | "visa_type">): string {
  return `${tpl.country} · ${t(`crm.directions.${tpl.direction}`)} · ${tpl.visa_type}`;
}

// ------------------------------------------------------------------ templates

export function TemplatesTab() {
  const { t } = useTranslation();
  const toast = useToast();
  const crmError = useCrmError();
  const [archived, setArchived] = useState(false);
  const [editing, setEditing] = useState<DocTemplate | "new" | null>(null);
  const [copying, setCopying] = useState<DocTemplate | null>(null);
  const [archiving, setArchiving] = useState<DocTemplate | null>(null);
  const templates = useTemplates(archived);
  const archive = useCrmMutation(({ id, value }: { id: string; value: boolean }) => crmApi.updateTemplate(id, { archived: value }));
  // one request at a time and a visible answer: on 26.12 taps made while the iPhone had no connection
  // all went at once, and the screen said nothing (see the CRM-2 report)
  const move = (tpl: DocTemplate, value: boolean) =>
    archive.mutate({ id: tpl.id, value }, {
      onSuccess: () => {
        setArchiving(null);
        toast.show(t(value ? "crm2.templateArchived" : "crm2.templateRestored", { name: templateName(t, tpl) }), "ok");
      },
      onError: (e) => toast.show(crmError(e), "error"),
    });
  const items = templates.data?.items ?? [];
  return (
    <section className="stack" data-testid="crm-templates">
      <div className="crm-filters">
        <label className="check"><input type="checkbox" checked={archived} onChange={(e) => setArchived(e.target.checked)} /> {t("crm.showArchived")}</label>
        <button type="button" className="btn btn--primary" onClick={() => setEditing("new")} data-testid="crm-template-add">{t("crm2.addTemplate")}</button>
      </div>
      <p className="small muted">{t("crm2.templatesNote")}</p>
      {templates.isLoading && <p className="muted">{t("app.loading")}</p>}
      {templates.isError && <p className="form-error" role="alert">{crmError(templates.error)}</p>}
      {templates.isSuccess && !items.length && <p className="muted">{t("crm2.noTemplates")}</p>}
      <ul className="mini-list">
        {items.map((tpl) => (
          <li key={tpl.id} className="crm-case" data-testid="crm-template">
            <span>
              <strong>{templateName(t, tpl)}</strong>
              <span className="mini-list__meta"> · {t("crm2.itemsCount", { count: tpl.items.length })}</span>
            </span>
            <span className="actions-row">
              <button type="button" className="btn btn--small" onClick={() => setEditing(tpl)} data-testid="crm-template-edit">{t("crm.edit")}</button>
              <button type="button" className="btn btn--small" onClick={() => setCopying(tpl)} data-testid="crm-template-copy">{t("crm2.copy")}</button>
              <button
                type="button" className="btn btn--small btn--ghost" data-testid="crm-template-archive" disabled={archive.isPending}
                onClick={() => (tpl.archived ? move(tpl, false) : setArchiving(tpl))}
              >
                {tpl.archived ? t("crm.restore") : t("crm.archive")}
              </button>
            </span>
          </li>
        ))}
      </ul>
      {editing && <TemplateDialog template={editing === "new" ? null : editing} onClose={() => setEditing(null)} />}
      {copying && <CopyDialog template={copying} onClose={() => setCopying(null)} />}
      {archiving && (
        <ConfirmDialog
          title={t("crm2.archiveTitle")} text={t("crm2.archiveText", { name: templateName(t, archiving) })}
          confirmLabel={t("crm.archive")} busy={archive.isPending}
          onConfirm={() => move(archiving, true)} onClose={() => setArchiving(null)}
        />
      )}
    </section>
  );
}

function TemplateDialog({ template, onClose }: { template: DocTemplate | null; onClose(): void }) {
  const { t } = useTranslation();
  const crmError = useCrmError();
  const [country, setCountry] = useState(template?.country ?? "");
  const [direction, setDirection] = useState<string>(template?.direction ?? "visa");
  const [visaType, setVisaType] = useState(template?.visa_type ?? "");
  const [items, setItems] = useState<TemplateItem[]>(template?.items ?? [{ title: "", required: true, has_expiry: false }]);
  const [error, setError] = useState<string | null>(null);
  const save = useCrmMutation((body: Record<string, unknown>) => (template ? crmApi.updateTemplate(template.id, body) : crmApi.createTemplate(body)));
  const set = (index: number, patch: Partial<TemplateItem>) => setItems((list) => list.map((item, i) => (i === index ? { ...item, ...patch } : item)));
  const move = (index: number, delta: number) =>
    setItems((list) => {
      const next = [...list];
      const [item] = next.splice(index, 1);
      next.splice(index + delta, 0, item);
      return next;
    });
  const filled = items.filter((i) => i.title.trim());
  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      await save.mutateAsync({ country, direction, visa_type: visaType, items: filled });
      onClose();
    } catch (err) {
      setError(crmError(err));
    }
  }
  return (
    <Modal title={template ? t("crm2.editTemplate") : t("crm2.addTemplate")} onClose={onClose}>
      <form className="stack" onSubmit={submit} data-testid="crm-template-form">
        <div className="row">
          <label className="field"><span>{t("crm.fields.visa_country")}</span>
            <input maxLength={80} value={country} onChange={(e) => setCountry(e.target.value)} data-testid="crm-template-country" />
          </label>
          <label className="field"><span>{t("crm.fields.direction")}</span>
            <select value={direction} onChange={(e) => setDirection(e.target.value)} data-testid="crm-template-direction">
              {DIRECTIONS.map((d) => <option key={d} value={d}>{t(`crm.directions.${d}`)}</option>)}
            </select>
          </label>
        </div>
        <label className="field"><span>{t("crm.fields.visa_type")}</span>
          <input maxLength={80} value={visaType} onChange={(e) => setVisaType(e.target.value)} placeholder={t("crm.visaTypeHint")} data-testid="crm-template-visa-type" />
        </label>
        <h3 className="eyebrow">{t("crm2.documents")}</h3>
        <ol className="doc-items">
          {items.map((item, index) => (
            <li key={item.id ?? `new-${index}`} className="doc-item" data-testid="crm-template-item">
              <input
                maxLength={120} value={item.title} onChange={(e) => set(index, { title: e.target.value })}
                placeholder={t("crm2.docTitle")} aria-label={t("crm2.docTitle")} data-testid="crm-template-item-title"
              />
              <label className="check"><input type="checkbox" checked={item.required} onChange={(e) => set(index, { required: e.target.checked })} /> {t("crm2.required")}</label>
              <label className="check"><input type="checkbox" checked={item.has_expiry} onChange={(e) => set(index, { has_expiry: e.target.checked })} data-testid="crm-template-item-expiry" /> {t("crm2.hasExpiry")}</label>
              <span className="actions-row">
                <button type="button" className="btn btn--small btn--ghost" aria-label={t("crm2.up")} disabled={index === 0} onClick={() => move(index, -1)}>↑</button>
                <button type="button" className="btn btn--small btn--ghost" aria-label={t("crm2.down")} disabled={index === items.length - 1} onClick={() => move(index, 1)}>↓</button>
                <button type="button" className="btn btn--small btn--ghost-danger" aria-label={t("app.delete")} onClick={() => setItems((list) => list.filter((_, i) => i !== index))}>×</button>
              </span>
            </li>
          ))}
        </ol>
        <div className="actions-row">
          <button type="button" className="btn btn--small" onClick={() => setItems((list) => [...list, { title: "", required: true, has_expiry: false }])} data-testid="crm-template-item-add">
            {t("crm2.addItem")}
          </button>
        </div>
        {template && <p className="small muted">{t("crm2.templateChangeNote")}</p>}
        {error && <p className="form-error" role="alert" data-testid="crm-error">{error}</p>}
        <button type="submit" className="btn btn--primary" disabled={!country.trim() || !visaType.trim() || !filled.length || save.isPending} data-testid="crm-template-save">
          {t("app.save")}
        </button>
      </form>
    </Modal>
  );
}

function CopyDialog({ template, onClose }: { template: DocTemplate; onClose(): void }) {
  const { t } = useTranslation();
  const crmError = useCrmError();
  const [country, setCountry] = useState(template.country);
  const [visaType, setVisaType] = useState(template.visa_type);
  const [error, setError] = useState<string | null>(null);
  const copy = useCrmMutation(() => crmApi.copyTemplate(template.id, { country, visa_type: visaType }));
  return (
    <Modal title={t("crm2.copyTitle", { name: templateName(t, template) })} onClose={onClose}>
      <form
        className="stack" data-testid="crm-template-copy-form"
        onSubmit={(e) => {
          e.preventDefault();
          copy.mutate(undefined, { onSuccess: onClose, onError: (err) => setError(crmError(err)) });
        }}
      >
        <label className="field"><span>{t("crm.fields.visa_country")}</span>
          <input maxLength={80} value={country} onChange={(e) => setCountry(e.target.value)} data-testid="crm-template-copy-country" />
        </label>
        <label className="field"><span>{t("crm.fields.visa_type")}</span>
          <input maxLength={80} value={visaType} onChange={(e) => setVisaType(e.target.value)} />
        </label>
        {error && <p className="form-error" role="alert" data-testid="crm-error">{error}</p>}
        <button type="submit" className="btn btn--primary" disabled={!country.trim() || !visaType.trim() || copy.isPending} data-testid="crm-template-copy-save">{t("crm2.copy")}</button>
      </form>
    </Modal>
  );
}

// ------------------------------------------------------------------ the case checklist

export function DocsBadge({ item }: { item: Case }) {
  const { t } = useTranslation();
  const s = item.docs_summary;
  if (!s) return null;
  return (
    <span className={`tag ${s.expired ? "tag--danger" : "tag--quiet"}`} data-testid="crm-docs-badge">
      {t("crm2.docsShort", { done: s.done, required: s.required })}{s.expired ? ` · ${t("crm2.expiredCount", { count: s.expired })}` : ""}
    </span>
  );
}

export function CaseDocs({ item }: { item: Case }) {
  const { t } = useTranslation();
  const toast = useToast();
  const crmError = useCrmError();
  const templates = useTemplates(false);
  const [chosen, setChosen] = useState("");
  const [title, setTitle] = useState("");
  const onError = (e: unknown) => toast.show(crmError(e), "error");
  const apply = useCrmMutation((templateId: string) => crmApi.applyTemplate(item.id, templateId));
  const add = useCrmMutation(() => crmApi.addDoc(item.id, { title }));
  const docs = item.docs ?? [];
  const summary = item.docs_summary;
  const list = templates.data?.items ?? [];
  const suggested = list.find((tpl) => tpl.id === item.doc_suggestion);
  const own = list.find((tpl) => tpl.id === item.doc_template_id);
  const missing = summary ? summary.required - summary.done : 0;
  return (
    <section className="panel stack" data-testid="crm-docs">
      <h2>
        {t("crm2.documents")}
        {summary && <span className="small muted" data-testid="crm-docs-summary"> · {t("crm2.docsOf", { done: summary.done, required: summary.required })}</span>}
      </h2>
      {item.stage >= 5 && summary && missing > 0 && !item.closed && (
        <p className="banner banner--warn" role="status" data-testid="crm-docs-reminder">{t("crm2.stage5Reminder", { count: missing })}</p>
      )}
      {!docs.length && (
        <>
          {suggested && (
            <div className="banner banner--ok" data-testid="crm-docs-suggestion">
              {t("crm2.suggested", { name: templateName(t, suggested) })}{" "}
              <button type="button" className="btn btn--small" disabled={apply.isPending} onClick={() => apply.mutate(suggested.id, { onError })} data-testid="crm-docs-apply-suggested">
                {t("crm2.apply")}
              </button>
            </div>
          )}
          {!suggested && <p className="small muted">{list.length ? t("crm2.pickTemplate") : t("crm2.noTemplatesYet")}</p>}
          {!!list.length && (
            <div className="row">
              <select value={chosen} onChange={(e) => setChosen(e.target.value)} aria-label={t("crm2.template")} data-testid="crm-docs-template">
                <option value="">{t("crm2.template")}</option>
                {list.map((tpl) => <option key={tpl.id} value={tpl.id}>{templateName(t, tpl)}</option>)}
              </select>
              <button type="button" className="btn" disabled={!chosen || apply.isPending} onClick={() => apply.mutate(chosen, { onError })} data-testid="crm-docs-apply">{t("crm2.apply")}</button>
            </div>
          )}
        </>
      )}
      {!!docs.length && (
        <ul className="mini-list doc-list">
          {docs.map((doc) => <DocRow key={doc.id} doc={doc} closed={item.closed} />)}
        </ul>
      )}
      {!!docs.length && !item.closed && (
        <div className="actions-row">
          {own && (
            <button type="button" className="btn btn--small" disabled={apply.isPending} onClick={() => apply.mutate(own.id, { onError })} data-testid="crm-docs-refresh">
              {t("crm2.addNewItems")}
            </button>
          )}
          <form
            className="row"
            onSubmit={(e) => {
              e.preventDefault();
              add.mutate(undefined, { onSuccess: () => setTitle(""), onError });
            }}
          >
            <input maxLength={120} value={title} onChange={(e) => setTitle(e.target.value)} placeholder={t("crm2.ownDoc")} aria-label={t("crm2.ownDoc")} data-testid="crm-doc-own" />
            <button type="submit" className="btn btn--small" disabled={!title.trim() || add.isPending} data-testid="crm-doc-own-add">{t("crm2.add")}</button>
          </form>
        </div>
      )}
    </section>
  );
}

function DocRow({ doc, closed }: { doc: CaseDoc; closed: boolean }) {
  const { t } = useTranslation();
  const toast = useToast();
  const crmError = useCrmError();
  const [note, setNote] = useState(doc.note ?? "");
  const [noteError, setNoteError] = useState<string | null>(null);
  const update = useCrmMutation((body: Record<string, unknown>) => crmApi.updateDoc(doc.id, body));
  const onError = (e: unknown) => toast.show(crmError(e), "error");
  const state =
    doc.state === "expired" ? <span className="tag tag--danger" data-testid="crm-doc-expired">{t("crm2.expired", { date: formatDate(doc.valid_until) })}</span>
    : doc.state === "expiring" ? <span className="tag warn" data-testid="crm-doc-expiring">{t("crm2.expiresIn", { count: doc.days_left ?? 0 })}</span>
    : null;
  return (
    <li className="doc-row" data-testid="crm-doc">
      <span className="doc-row__title">
        {doc.title}{!doc.required && <span className="small muted"> · {t("crm2.optional")}</span>} {state}
      </span>
      <span className="doc-row__controls">
        <select
          value={doc.status} disabled={closed || update.isPending} aria-label={t("crm2.docStatus")} data-testid="crm-doc-status"
          onChange={(e) => update.mutate({ status: e.target.value }, { onError })}
        >
          {(["missing", "present", "not_needed"] as const).map((s) => <option key={s} value={s}>{t(`crm2.docStatuses.${s}`)}</option>)}
        </select>
        {doc.has_expiry && (
          <label className="small">{t("crm2.validUntil")}{" "}
            <input
              type="date" value={doc.valid_until ?? ""} disabled={closed || update.isPending} data-testid="crm-doc-valid"
              onChange={(e) => update.mutate({ valid_until: e.target.value || null }, { onError })}
            />
          </label>
        )}
        <span className="doc-row__note">
          <input
            maxLength={1000} value={note} disabled={closed} placeholder={t("crm2.docNote")} aria-label={t("crm2.docNote")} data-testid="crm-doc-note"
            className={noteError ? "input--error" : undefined} aria-invalid={noteError ? true : undefined}
            onChange={(e) => setNote(e.target.value)}
            onBlur={() => {
              if (note === (doc.note ?? "")) return;
              update.mutate({ note: note || null }, {
                onSuccess: () => setNoteError(null),
                // the refused text stays so it can be fixed, but red and marked «не сохранено»
                onError: (e) => { setNoteError(crmError(e)); onError(e); },
              });
            }}
          />
          {noteError && <span className="form-error small" role="alert" data-testid="crm-doc-note-error">{t("crm2.noteNotSaved")}</span>}
        </span>
      </span>
    </li>
  );
}
