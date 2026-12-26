import { formatDate as crmDate, formatMoney } from "../api/crm";
import { useInfiniteQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { api } from "../api/client";
import { useDevices } from "../api/hooks";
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

/** A profile change in the Journal (L-2): which profile, version, where, which fields or why refused;
 *  never the profile's text. */
export function profileChange(action: string, data: Record<string, unknown>): string {
  const profile = typeof data.profile === "string" ? i18n.t(`profile.tabs.${data.profile}`) : "";
  const fieldName = (key: unknown) => (typeof key === "string" ? i18n.t(`profile.fields.${key}.label`, { defaultValue: key }) : "");
  if (action === "profile.rejected") {
    return i18n.t("profile.log.rejected", {
      reason: i18n.t(`profile.reasons.${String(data.reason)}`, { defaultValue: String(data.reason) }),
      field: fieldName(data.field),
    });
  }
  if (action === "profile.draft_discarded") return i18n.t("profile.log.discarded");
  const parts = [profile, i18n.t("profile.version", { version: data.version })];
  if (action === "profile.rolled_back") {
    return `${profile} · ${i18n.t("profile.log.rolledBack", { to: data.to_version, version: data.version })}`;
  }
  parts.push(i18n.t(`profile.log.source.${String(data.source)}`, { defaultValue: String(data.source) }));
  const fields = Array.isArray(data.fields) ? data.fields.map(fieldName) : [];
  if (action === "profile.updated" && fields.length) parts.push(i18n.t("profile.log.fields", { fields: fields.join(", ") }));
  return parts.join(" · ");
}

/** CRM-1: the stage move, the reason or the refused field — never a name or a phone (the Journal has none). */
export function crmChange(action: string, data: Record<string, unknown>): string {
  if (action === "crm.case.stage") {
    const outcome = typeof data.outcome === "string" ? ` · ${i18n.t(`crm.outcomes.${data.outcome}`)}` : "";
    return `${String(data.from)} → ${String(data.to)}. ${i18n.t(`crm.stages.${String(data.to)}`)}${outcome}`;
  }
  if (action === "crm.case.closed") return `${i18n.t(`crm.reasons.${String(data.reason)}`)} · ${i18n.t("crm.closedAt", { stage: data.stage })}`;
  if (action === "crm.rejected") {
    return `${i18n.t(`crm.fields.${String(data.field)}`, { defaultValue: String(data.field) })} — ${i18n.t(`profile.reasons.${String(data.reason)}`, { defaultValue: String(data.reason) })}`;
  }
  // CRM-2: counts, dates and statuses only (the Journal has no names, phones, universities or sums)
  if (action === "crm.case.lead_status" && typeof data.call_date === "string") return i18n.t("crm2.calledOn", { date: crmDate(data.call_date) });
  if (action.startsWith("crm.template.") && typeof data.template === "string") {
    const [country, direction, visa] = data.template.split(" · ");
    return [country, i18n.t(`crm.directions.${direction}`, { defaultValue: direction }), visa].filter(Boolean).join(" · ");
  }
  if (action === "crm.case.docs" && typeof data.added === "number") return i18n.t("crm2.added", { count: data.added });
  if (action === "crm.case.doc" && typeof data.status === "string") return i18n.t(`crm2.docStatuses.${data.status}`);
  if (action === "crm.export" && typeof data.rows === "number") {
    return `${i18n.t("crm2.rows", { count: data.rows })} · ${String(data.start)}${data.end !== data.start ? ` — ${String(data.end)}` : ""}`;
  }
  const money = (d: Record<string, unknown>) =>
    typeof d.amount_minor === "number" && typeof d.currency === "string" ? ` ${formatMoney(d.amount_minor, d.currency)}` : "";
  if (typeof data.kind === "string") {
    const kind = i18n.t(`crm.kinds.${data.kind}`, { defaultValue: data.kind });
    const before = data.before && typeof data.before === "object" ? (data.before as Record<string, unknown>) : null;
    return before ? `${kind}${money(before)} →${money(data)}` : `${kind}${money(data)}`;
  }
  return "";
}

/** F-52: sign-ins and device lines show the device's name («iPhone»), never its internal id. */
export function deviceLine(entry: AuditEntry, names: ReadonlyMap<string, string>): string | null {
  const data = entry.data ?? {};
  const isDevice = entry.action.startsWith("auth.") || entry.action.startsWith("device.");
  const id =
    typeof data.device_id === "string" ? data.device_id
    : typeof data.by_device === "string" ? data.by_device
    : isDevice ? entry.target : null;
  if (!id) return null;
  const name = names.get(id) ?? i18n.t("activity.otherDevice");
  const reason = data.reason === "wrong_pin" ? ` · ${i18n.t("activity.wrongPin")}` : "";
  return `${name}${reason}`;
}

function summary(entry: AuditEntry, names: ReadonlyMap<string, string>): string {
  const data = entry.data ?? {};
  if (entry.action === "device.rename" && typeof data.to === "string") return data.to;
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
  if (entry.action.startsWith("profile.")) return profileChange(entry.action, data);
  if (entry.action.startsWith("crm.")) return crmChange(entry.action, data) || (deviceLine(entry, names) ?? "");
  if (typeof data.name === "string") return data.name;
  if (typeof data.device_name === "string") return data.device_name;
  const device = deviceLine(entry, names);
  if (device) return device;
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
  const devices = useDevices();
  const names = new Map((devices.data?.items ?? []).map((d) => [d.id, d.name] as const));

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
              <span className="feed__detail">{summary(entry, names)}</span>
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
