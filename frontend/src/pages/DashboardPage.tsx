import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { useHealth, useProjects, useRecentAudit, useSettings, useSystemStatus, useTasks } from "../api/hooks";
import type { Task } from "../api/types";
import { useProvidersStatus } from "../api/ai";
import { useLearningStatus } from "../api/learning";
import { searchesByMeaning, useMemorySummary } from "../api/memory";
import { formatUptime, useFormatDate } from "../lib/format";
import { BudgetMeter } from "../components/BudgetMeter";
import { auditLabel } from "./ActivityPage";

function greetingKey(timeZone: string | undefined): string {
  let hour = new Date().getHours();
  try {
    hour = Number(new Intl.DateTimeFormat("en-GB", { hour: "numeric", hourCycle: "h23", timeZone }).format(new Date()));
  } catch {
    /* fall back to browser time */
  }
  if (hour < 5) return "dash.night";
  if (hour < 12) return "dash.morning";
  if (hour < 18) return "dash.afternoon";
  return "dash.evening";
}

function Card({ title, to, children, count }: { title: string; to?: string; count?: number; children: ReactNode }) {
  const { t } = useTranslation();
  return (
    <section className="panel card">
      <header className="card__head">
        <h2>{title}{count !== undefined && <span className="count">{count}</span>}</h2>
        {to && <Link to={to} className="link">{t("dash.seeAll")} →</Link>}
      </header>
      {children}
    </section>
  );
}

function TaskMiniList({ tasks, loading }: { tasks: Task[] | undefined; loading: boolean }) {
  const { t } = useTranslation();
  const formatDate = useFormatDate();
  if (loading) return <p className="muted">{t("app.loading")}</p>;
  if (!tasks?.length) return <p className="muted">{t("dash.empty")}</p>;
  return (
    <ul className="mini-list">
      {tasks.slice(0, 5).map((task) => (
        <li key={task.id}>
          <span className={`prio prio--${task.priority}`} title={t(`tasks.priorities.${task.priority}`)} />
          <span className="mini-list__title">{task.title}</span>
          <span className="mini-list__meta mono">{task.deadline ? formatDate(task.deadline) : t(`tasks.statuses.${task.status}`)}</span>
        </li>
      ))}
    </ul>
  );
}

export default function DashboardPage() {
  const { t } = useTranslation();
  const settings = useSettings();
  const health = useHealth();
  const system = useSystemStatus();
  const today = useTasks({ view: "today" });
  const overdue = useTasks({ view: "overdue" });
  const upcoming = useTasks({ view: "upcoming" });
  const projects = useProjects();
  const audit = useRecentAudit(5);
  const formatDate = useFormatDate();
  const active = projects.data?.items.filter((p) => p.status === "active") ?? [];
  const name = settings.data?.display_name;

  return (
    <div className="page">
      <h1 className="page__title">{t(greetingKey(settings.data?.timezone))}{name ? `, ${name}` : ""}</h1>
      <LearningBanner />
      <div className="grid">
        <Card title={t("dash.system")}>
          <dl className="kv">
            <dt>API</dt>
            <dd>{health.isError ? t("status.offline") : !health.data ? "—" : health.data.status === "ok" ? t("status.ok") : t("status.degraded")}</dd>
            <dt>{t("stop.button")}</dt>
            <dd className={system.data?.kill_switch.active ? "danger" : undefined}>{system.data?.kill_switch.active ? t("status.stopped") : "—"}</dd>
            <dt>{t("dash.version")}</dt>
            <dd className="mono">{health.data?.version ?? "—"}</dd>
            <dt>{t("dash.uptime")}</dt>
            <dd className="mono">{health.data ? formatUptime(health.data.uptime_s) : "—"}</dd>
          </dl>
        </Card>
        <ProvidersCard />
        <MemoryCard />
        <Card title={t("dash.today")} to="/tasks?view=today" count={today.data?.items.length}>
          <TaskMiniList tasks={today.data?.items} loading={today.isLoading} />
        </Card>
        <Card title={t("dash.overdue")} to="/tasks?view=overdue" count={overdue.data?.items.length}>
          <TaskMiniList tasks={overdue.data?.items} loading={overdue.isLoading} />
        </Card>
        <Card title={t("dash.upcoming")} to="/tasks?view=upcoming" count={upcoming.data?.items.length}>
          <TaskMiniList tasks={upcoming.data?.items} loading={upcoming.isLoading} />
        </Card>
        <Card title={t("dash.activeProjects")} to="/projects" count={active.length}>
          {active.length ? (
            <ul className="mini-list">
              {active.slice(0, 5).map((p) => (
                <li key={p.id}>
                  <Link className="mini-list__title link" to={`/tasks?project=${p.id}`}>{p.name}</Link>
                  <span className="mini-list__meta">{p.open_tasks} {t("projects.openTasks")}</span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="muted">{projects.isLoading ? t("app.loading") : t("dash.empty")}</p>
          )}
        </Card>
        <Card title={t("dash.recent")} to="/activity">
          {audit.data?.items.length ? (
            <ul className="mini-list">
              {audit.data.items.map((entry) => (
                <li key={entry.id}>
                  <span className="mini-list__title">{auditLabel(entry.action)}</span>
                  {entry.decision === "deny" && <span className="tag tag--danger">{t("audit.denied")}</span>}
                  <span className="mini-list__meta mono">{formatDate(entry.ts)}</span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="muted">{t("dash.empty")}</p>
          )}
        </Card>
      </div>
    </div>
  );
}

/** L-1 (D-54): new learning cards are also announced here. */
function LearningBanner() {
  const { t } = useTranslation();
  const status = useLearningStatus();
  const pending = status.data?.pending ?? 0;
  if (!pending) return null;
  return (
    <section className="panel page__head" data-testid="learning-banner">
      <span>{t("learning.banner", { count: pending })}</span>
      <Link className="btn btn--small" to="/settings/learning">{t("learning.bannerLink")} →</Link>
    </section>
  );
}

function MemoryCard() {
  const { t } = useTranslation();
  const formatDate = useFormatDate();
  const summary = useMemorySummary();
  const data = summary.data;
  return (
    <Card title={t("memory.widget")} to="/memory">
      {!data ? (
        <p className="muted">{summary.isError ? t("app.error") : t("app.loading")}</p>
      ) : !data.available ? (
        <p className="danger">{t("memory.locked")}</p>
      ) : (
        <dl className="kv">
          <dt>{t("memory.tabs.active")}</dt>
          <dd className="mono">{data.counts.active}</dd>
          <dt>{t("memory.tabs.review")}</dt>
          <dd className="mono">
            {data.counts.pending_review ? <Link className="link" to="/memory?tab=review">{data.counts.pending_review}</Link> : 0}
          </dd>
          <dt>{t("memory.lastWritten")}</dt>
          <dd className="mono">{data.last_written_at ? formatDate(data.last_written_at) : "—"}</dd>
          <dt>{t("memory.searchMode")}</dt>
          <dd>{searchesByMeaning(data) ? t("memory.meaning") : t("memory.wordsOnly")}</dd>
        </dl>
      )}
    </Card>
  );
}

function ProvidersCard() {
  const { t } = useTranslation();
  const status = useProvidersStatus();
  const data = status.data;
  const main = data?.roles.find((r) => r.role === "main");
  const global = data?.budgets.find((b) => b.scope === "global");
  return (
    <Card title={t("ai.widget")} to="/settings/ai">
      {!data ? (
        <p className="muted">{status.isError ? t("app.error") : t("app.loading")}</p>
      ) : data.providers.length === 0 ? (
        <p className="muted">{t("chat.noModel")} <Link className="link" to="/settings/ai">{t("chat.setupModel")} →</Link></p>
      ) : (
        <>
          <ul className="mini-list">
            {data.providers.map((p) => {
              const state = !p.key_set || !p.enabled ? "unknown" : p.status === "ok" ? "ok" : p.status === "error" ? "error" : "unknown";
              return (
                <li key={p.id}>
                  <span className={`status status--${state === "ok" ? "ok" : state === "error" ? "offline" : "degraded"}`}><span className="status__dot" /></span>
                  <span className="mini-list__title">{p.display_name}</span>
                  <span className="mini-list__meta">{p.key_set ? t(`ai.status.${state}`) : t("ai.keyMissing")}</span>
                </li>
              );
            })}
          </ul>
          <dl className="kv">
            <dt>{t("ai.roleNames.main")}</dt>
            <dd className="mono">{main?.model ? `${main.provider_id} · ${main.model}` : t("ai.unassigned")}</dd>
          </dl>
        </>
      )}
      {global && <BudgetMeter budget={global} />}
    </Card>
  );
}
