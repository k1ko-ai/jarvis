import { useInfiniteQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { api } from "../api/client";
import type { AuditEntry, Page } from "../api/types";
import i18n from "../i18n";
import { useFormatDate } from "../lib/format";

export function auditLabel(action: string): string {
  return i18n.t(`audit.${action.replace(/\./g, "_")}`, { defaultValue: action });
}

function summary(entry: AuditEntry): string {
  const data = entry.data ?? {};
  if (entry.action === "task.status") return `${i18n.t(`tasks.statuses.${data.from}`)} → ${i18n.t(`tasks.statuses.${data.to}`)}`;
  if (entry.action === "settings.update" && Array.isArray(data.keys)) return data.keys.join(", ");
  // L-1: which rule, from how many signals (the rule's title comes from its card)
  if (entry.action.startsWith("learning.") && entry.action !== "learning.run") {
    const signals = Array.isArray(data.signals) ? data.signals.length : 0;
    return `${typeof data.title === "string" ? data.title : entry.target ?? ""} · ${i18n.t("learning.fromSignals", { count: signals })}`;
  }
  if (entry.action === "learning.run" && typeof data.status === "string") {
    return i18n.t(`learning.runResult.${data.status}`, { count: Number(data.proposals ?? 0), code: data.error_code ?? "—" });
  }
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
