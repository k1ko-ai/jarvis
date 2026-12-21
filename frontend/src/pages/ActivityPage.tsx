import { useInfiniteQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { api } from "../api/client";
import type { AuditEntry, Page } from "../api/types";
import i18n from "../i18n";
import { useFormatDate, usd } from "../lib/format";

export function auditLabel(action: string): string {
  return i18n.t(`audit.${action.replace(/\./g, "_")}`, { defaultValue: action });
}

interface Dropped { reason: string; subject?: string; word?: string }

/** A learning run in the Journal (D-64): its result, how many signals, the limit when it refused,
 *  and every card the checks dropped with the reason (which check, and the word it found); no rule text. */
export function learningRun(data: Record<string, unknown>): string {
  const parts = [i18n.t(`learning.runResult.${String(data.status)}`, { count: Number(data.proposals ?? 0), code: data.error_code ?? "—" })];
  if (data.status === "ok") parts.push(i18n.t("learning.runSignals", { count: Number(data.signals ?? 0) }));
  if (typeof data.limit_usd === "number") {
    parts.push(i18n.t("learning.runLimit", { limit: usd(data.limit_usd), spent: usd(Number(data.spent_usd ?? 0)) }));
  }
  const dropped = Array.isArray(data.dropped) ? (data.dropped as Dropped[]) : [];
  if (dropped.length) {
    const why = dropped.map((d) =>
      i18n.t(`learning.dropped.${d.reason}`, {
        subject: d.subject ? i18n.t(`learning.forbiddenSubject.${d.subject}`, { defaultValue: d.subject }) : "",
        word: d.word ?? "",
        defaultValue: d.reason,
      }),
    );
    parts.push(`${i18n.t("learning.droppedTitle")}: ${why.join("; ")}`);
  }
  return parts.join(" · ");
}

/** A key change in the Journal (D-65): whose key and where it was changed; never the value. */
export function secretChange(target: string | null | undefined, data: Record<string, unknown>): string {
  const name = target ?? "";
  const provider = /^provider\.(.+)\.api_key$/.exec(name);
  const voice = /^voice\.(azure|elevenlabs)\.api_key$/.exec(name);
  const what = provider
    ? i18n.t("secretLog.provider", { id: provider[1] })
    : voice
      ? i18n.t(`secretLog.${voice[1]}`)
      : name === "memory.key"
        ? i18n.t("secretLog.memory")
        : name;
  const source = typeof data.source === "string" ? data.source : data.device_id ? "settings" : null;
  return source ? `${what} · ${i18n.t(`secretLog.source.${source}`, { defaultValue: source })}` : what;
}

function summary(entry: AuditEntry): string {
  const data = entry.data ?? {};
  if (entry.action === "secret.set" || entry.action === "secret.delete") return secretChange(entry.target, data);
  if (entry.action === "backup.restore" && data.memory_key === "restored") {
    return `${entry.target ?? ""} · ${i18n.t("secretLog.memoryRestored")}`;
  }
  if (entry.action === "task.status") return `${i18n.t(`tasks.statuses.${data.from}`)} → ${i18n.t(`tasks.statuses.${data.to}`)}`;
  if (entry.action === "settings.update" && Array.isArray(data.keys)) return data.keys.join(", ");
  // L-1: which rule, from how many signals (the rule's title comes from its card)
  if (entry.action.startsWith("learning.") && entry.action !== "learning.run") {
    const signals = Array.isArray(data.signals) ? data.signals.length : 0;
    return `${typeof data.title === "string" ? data.title : entry.target ?? ""} · ${i18n.t("learning.fromSignals", { count: signals })}`;
  }
  if (entry.action === "learning.run" && typeof data.status === "string") return learningRun(data);
  if (typeof data.name === "string") return data.name;
  if (typeof data.device_name === "string") return data.device_name;
  if (typeof data.to === "string") return data.to;
  return entry.target ?? "";
}

export default function ActivityPage() {
  const { t } = useTranslation();
  const formatDate = useFormatDate();
  const query = useInfiniteQuery({
    queryKey: ["audit", "feed"],
    initialPageParam: 0,
    queryFn: ({ pageParam }) => api<Page<AuditEntry>>(`/audit?limit=50${pageParam ? `&before=${pageParam}` : ""}`),
    getNextPageParam: (last) => last.next_cursor ?? undefined,
  });
  const entries = query.data?.pages.flatMap((page) => page.items) ?? [];

  return (
    <div className="page">
      <h1 className="page__title">{t("activity.title")}</h1>
      <section className="panel">
        {query.isLoading && <p className="muted">{t("app.loading")}</p>}
        {query.isError && (
          <p className="form-error">{t("app.error")} <button type="button" className="btn btn--small" onClick={() => void query.refetch()}>{t("app.retry")}</button></p>
        )}
        {!query.isLoading && !entries.length && !query.isError && <p className="muted">{t("activity.empty")}</p>}
        <ol className="feed">
          {entries.map((entry) => (
            <li key={entry.id} className={entry.decision === "deny" ? "feed__item feed__item--deny" : "feed__item"}>
              <span className="feed__time mono">{formatDate(entry.ts)}</span>
              <span className="feed__action">
                {auditLabel(entry.action)}
                {entry.decision === "deny" && <span className="tag tag--danger">{t("audit.denied")}</span>}
              </span>
              <span className="feed__detail">{summary(entry)}</span>
            </li>
          ))}
        </ol>
        {query.hasNextPage && (
          <button type="button" className="btn" disabled={query.isFetchingNextPage} onClick={() => void query.fetchNextPage()}>{t("app.loadMore")}</button>
        )}
      </section>
    </div>
  );
}
