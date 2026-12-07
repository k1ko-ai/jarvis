import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { useSearchParams } from "react-router-dom";
import { ApiError } from "../api/client";
import {
  downloadMemoryExport, searchesByMeaning, useMemoryActions, useMemoryItem, useMemoryList, useMemoryReview, type MemoryDraft,
} from "../api/memory";
import type { MemoryCategory, MemoryItem, MemoryKind, MemoryReviewItem, MemoryStatus } from "../api/types";
import { ConfirmDialog, Modal } from "../components/Modal";
import { useErrorText, useToast } from "../components/Toasts";
import { useFormatDate } from "../lib/format";
import { useWorkspace } from "../workspace/WorkspaceProvider";

type Tab = "active" | "review" | "outdated" | "deleted";
const TABS: Tab[] = ["active", "review", "outdated", "deleted"];
const TAB_STATUS: Record<Tab, MemoryStatus> = { active: "active", review: "pending_review", outdated: "outdated", deleted: "deleted" };
export const KINDS: MemoryKind[] = ["fact", "preference", "assumption", "instruction", "event", "decision"];
export const CATEGORIES: MemoryCategory[] = ["personal", "business", "project", "operational", "knowledge"];

/** ✅ fact · 💭 assumption · ⏳ outdated · ❓ for review (MEMORY_ARCHITECTURE §8). */
export function MemoryBadge({ item }: { item: Pick<MemoryItem, "kind" | "status"> }) {
  const { t } = useTranslation();
  const [icon, key] =
    item.status === "pending_review" ? ["❓", "review"]
    : item.status === "outdated" ? ["⏳", "outdated"]
    : item.status === "deleted" ? ["🗑", "deleted"]
    : item.kind === "assumption" ? ["💭", "assumption"]
    : ["✅", "fact"];
  return <span className={`tag memory-badge memory-badge--${key}`}><span aria-hidden="true">{icon} </span>{t(`memory.badges.${key}`)}</span>;
}

export default function MemoryPage() {
  const { t } = useTranslation();
  const toast = useToast();
  const { current } = useWorkspace();
  const [params, setParams] = useSearchParams();
  const tab = (TABS.includes(params.get("tab") as Tab) ? params.get("tab") : "active") as Tab;
  const kind = (params.get("kind") as MemoryKind | null) ?? undefined;
  const category = (params.get("category") as MemoryCategory | null) ?? undefined;
  const [query, setQuery] = useState("");
  const [q, setQ] = useState("");
  const list = useMemoryList({ q: q || undefined, status: TAB_STATUS[tab], kind, category });
  const review = useMemoryReview(tab === "review");
  const actions = useMemoryActions();
  const [editing, setEditing] = useState<MemoryItem | "new" | null>(null);
  const [deleting, setDeleting] = useState<{ item: MemoryItem; hard: boolean } | null>(null);
  const locked = list.error instanceof ApiError && list.error.code === "memory_locked";
  const status = list.data?.status;

  function setParam(key: string, value: string | undefined) {
    const updated = new URLSearchParams(params);
    if (value) updated.set(key, value);
    else updated.delete(key);
    setParams(updated, { replace: true });
  }

  const onStatus = (item: MemoryItem, next: "active" | "outdated") =>
    actions.status.mutate({ id: item.id, status: next }, {
      onSuccess: () => toast.show(t(next === "outdated" ? "memory.outdatedDone" : item.status === "pending_review" ? "memory.confirmed" : "memory.restored"), "ok"),
      onError: toast.error,
    });

  const exportAs = (format: "json" | "md") =>
    downloadMemoryExport(current?.id, format).then(() => toast.show(t("memory.exported"), "ok"), toast.error);

  const items: (MemoryItem | MemoryReviewItem)[] = tab === "review" ? review.data?.items ?? [] : list.data?.items ?? [];
  const shown = tab === "review" && (q || kind || category) ? (list.data?.items ?? []) : items;
  const loading = tab === "review" ? review.isLoading : list.isLoading;

  return (
    <div className="page">
      <div className="page__head">
        <h1 className="page__title">{t("memory.title")}</h1>
        <button type="button" className="btn btn--primary" disabled={locked} onClick={() => setEditing("new")}>+ {t("memory.add")}</button>
      </div>

      {locked ? (
        <div className="panel" role="alert">
          <p><strong>{t("memory.locked")}</strong></p>
          <p className="muted">{t("memory.lockedHint")}</p>
        </div>
      ) : (
        <>
          <div className="chips" role="tablist" aria-label={t("memory.title")}>
            {TABS.map((v) => (
              <button key={v} type="button" role="tab" aria-selected={tab === v} className="chip" onClick={() => setParam("tab", v === "active" ? undefined : v)}>
                {t(`memory.tabs.${v}`)}
              </button>
            ))}
          </div>
          <form className="memory-toolbar" role="search" onSubmit={(e: FormEvent) => { e.preventDefault(); setQ(query.trim()); }}>
            <input type="search" aria-label={t("memory.search")} placeholder={t("memory.search")} value={query}
              onChange={(e) => { setQuery(e.target.value); if (!e.target.value) setQ(""); }} />
            <label className="field memory-toolbar__select"><span>{t("memory.kind")}</span>
              <select value={kind ?? ""} onChange={(e) => setParam("kind", e.target.value || undefined)}>
                <option value="">{t("memory.allKinds")}</option>
                {KINDS.map((k) => <option key={k} value={k}>{t(`memory.kinds.${k}`)}</option>)}
              </select>
            </label>
            <label className="field memory-toolbar__select"><span>{t("memory.category")}</span>
              <select value={category ?? ""} onChange={(e) => setParam("category", e.target.value || undefined)}>
                <option value="">{t("memory.allCategories")}</option>
                {CATEGORIES.map((c) => <option key={c} value={c}>{t(`memory.categories.${c}`)}</option>)}
              </select>
            </label>
            <button type="submit" className="btn">{t("memory.search")}</button>
          </form>
          {status && (
            <p className="muted memory-status">
              🔒 {t("memory.encrypted")} · {t("memory.searchMode")}: {searchesByMeaning(status) ? t("memory.meaning") : t("memory.wordsOnly")}
              {searchesByMeaning(status) && <> · {t("memory.uzNote")}</>}
            </p>
          )}
          {tab === "review" && <p className="muted">{t("memory.reviewHint")}</p>}

          {loading && <p className="muted">{t("app.loading")}</p>}
          {list.isError && !locked && <p className="form-error">{t("app.error")} <button type="button" className="btn btn--small" onClick={() => void list.refetch()}>{t("app.retry")}</button></p>}
          {!loading && !shown.length && (
            <p className="panel muted center-text">
              {tab === "review" ? t("memory.reviewEmpty") : q || kind || category || tab !== "active" ? t("memory.emptyFiltered") : t("memory.empty")}
            </p>
          )}

          <ul className="task-list">
            {shown.map((item) => (
              <MemoryRow
                key={item.id}
                item={item}
                onEdit={() => setEditing(item)}
                onStatus={(next) => onStatus(item, next)}
                onDelete={(hard) => setDeleting({ item, hard })}
              />
            ))}
          </ul>

          <div className="memory-export">
            <button type="button" className="btn btn--small" onClick={() => void exportAs("json")}>{t("memory.exportJson")}</button>
            <button type="button" className="btn btn--small" onClick={() => void exportAs("md")}>{t("memory.exportMd")}</button>
          </div>
        </>
      )}

      {editing && (
        <MemoryForm
          item={editing === "new" ? undefined : editing}
          onClose={() => setEditing(null)}
          onSubmit={async (draft) => {
            if (editing === "new") {
              const result = await actions.add.mutateAsync(draft);
              toast.show(t(result.action === "duplicate" ? "memory.duplicate" : result.action === "pending_review" ? "memory.pending" : "memory.created"), "ok");
            } else {
              await actions.edit.mutateAsync({ id: editing.id, draft });
              toast.show(t("memory.updated"), "ok");
            }
            setEditing(null);
          }}
        />
      )}
      {deleting && (
        <ConfirmDialog
          title={t(deleting.hard ? "memory.deleteForeverConfirm" : "memory.deleteConfirm")}
          text={deleting.item.content}
          confirmLabel={t(deleting.hard ? "memory.deleteForever" : "app.delete")}
          danger
          busy={actions.remove.isPending}
          onClose={() => setDeleting(null)}
          onConfirm={() =>
            actions.remove.mutate({ id: deleting.item.id, hard: deleting.hard }, {
              onSuccess: () => { toast.show(t(deleting.hard ? "memory.deletedForever" : "memory.deleted"), "ok"); setDeleting(null); },
              onError: toast.error,
            })
          }
        />
      )}
    </div>
  );
}

function MemoryRow({ item, onEdit, onStatus, onDelete }: {
  item: MemoryItem | MemoryReviewItem; onEdit(): void; onStatus(next: "active" | "outdated"): void; onDelete(hard: boolean): void;
}) {
  const { t } = useTranslation();
  const formatDate = useFormatDate();
  const conflict = "conflicts_with" in item ? item.conflicts_with : null;
  const live = item.status !== "deleted";
  return (
    <li className={`panel task memory-item memory-item--${item.status}`}>
      <div className="task__text">
        <p className="task__title">{item.content}</p>
        <p className="task__meta">
          <MemoryBadge item={item} />
          <span className="tag tag--quiet">{t(`memory.kinds.${item.kind}`)}</span>
          <span className="tag tag--quiet">{t(`memory.categories.${item.category}`)}</span>
          <span className="muted">{t(`memory.sources.${item.source_type}`)}</span>
          <span className="mono muted">{formatDate(item.created_at)}</span>
          {live && <span className="muted">{t("memory.confidence")} {item.confidence.toFixed(1)}</span>}
        </p>
        {conflict && <p className="task__desc muted">{t("memory.conflictsWith")}: «{conflict.content}»</p>}
      </div>
      <div className="task__actions">
        {item.status === "pending_review" && (
          <button type="button" className="btn btn--small btn--primary" onClick={() => onStatus("active")}>{t("memory.confirm")}</button>
        )}
        {item.status === "outdated" && (
          <button type="button" className="btn btn--small" onClick={() => onStatus("active")}>{t("memory.restore")}</button>
        )}
        {(item.status === "active" || item.status === "pending_review") && (
          <button type="button" className="btn btn--small" onClick={() => onStatus("outdated")}>⏳ {t("memory.markOutdated")}</button>
        )}
        {live && <button type="button" className="btn btn--small" onClick={onEdit}>{t("app.edit")}</button>}
        {live ? (
          <button type="button" className="btn btn--small btn--ghost-danger" onClick={() => onDelete(false)}>{t("app.delete")}</button>
        ) : (
          <button type="button" className="btn btn--small btn--ghost-danger" onClick={() => onDelete(true)}>{t("memory.deleteForever")}</button>
        )}
      </div>
    </li>
  );
}

function MemoryForm({ item, onClose, onSubmit }: { item?: MemoryItem; onClose(): void; onSubmit(draft: MemoryDraft): Promise<void> }) {
  const { t } = useTranslation();
  const errorText = useErrorText();
  const formatDate = useFormatDate();
  const detail = useMemoryItem(item?.id ?? null);
  const [content, setContent] = useState(item?.content ?? "");
  const [kind, setKind] = useState<MemoryKind>(item?.kind ?? "fact");
  const [category, setCategory] = useState<MemoryCategory>(item?.category ?? "personal");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const versions = detail.data?.versions ?? [];

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await onSubmit({ content: content.trim(), kind, category });
    } catch (cause) {
      setError(errorText(cause));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal title={item ? t("memory.edit") : t("memory.add")} onClose={onClose}>
      <form className="stack" onSubmit={submit}>
        <label className="field"><span>{t("memory.content")}</span>
          <textarea rows={3} maxLength={2000} value={content} onChange={(e) => setContent(e.target.value)} required />
        </label>
        <div className="row">
          <label className="field"><span>{t("memory.kind")}</span>
            <select value={kind} onChange={(e) => setKind(e.target.value as MemoryKind)}>
              {KINDS.map((k) => <option key={k} value={k}>{t(`memory.kinds.${k}`)}</option>)}
            </select>
          </label>
          <label className="field"><span>{t("memory.category")}</span>
            <select value={category} onChange={(e) => setCategory(e.target.value as MemoryCategory)}>
              {CATEGORIES.map((c) => <option key={c} value={c}>{t(`memory.categories.${c}`)}</option>)}
            </select>
          </label>
        </div>
        {error && <p className="form-error" role="alert">{error}</p>}
        <button type="submit" className="btn btn--primary" disabled={busy || content.trim().length < 3}>{item ? t("app.save") : t("app.create")}</button>
      </form>
      {versions.length > 1 && (
        <section className="memory-history" aria-label={t("memory.history")}>
          <h3>{t("memory.versions")}</h3>
          <ol>
            {versions.map((v) => (
              <li key={v.id} className={v.id === item?.id ? "memory-history__current" : undefined}>
                <span className="mono muted">{formatDate(v.created_at)}</span> {v.content}
                {v.id === item?.id && <span className="tag tag--quiet"> {t("memory.current")}</span>}
              </li>
            ))}
          </ol>
        </section>
      )}
    </Modal>
  );
}
