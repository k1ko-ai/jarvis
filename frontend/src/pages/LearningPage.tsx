/**
 * Settings → Обучение (L-1, D-54, D-62): cards «Принять / Отклонить / Почему?», «Откатить» for accepted
 * rules, «Разобрать сейчас», the nightly hour and the learning limit. Nothing changes before «Принять».
 */
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useSearchParams } from "react-router-dom";
import {
  useDecide, useLearningStatus, useProposals, useRunNow, useSaveLearningSettings,
  type LearningRun, type LearningStatus, type Proposal,
} from "../api/learning";
import { BudgetMeter } from "../components/BudgetMeter";
import { MoneyInput } from "../components/MoneyInput";
import { useToast } from "../components/Toasts";
import { useFormatDate } from "../lib/format";

const TABS = ["pending", "decided"] as const;
type Tab = (typeof TABS)[number];
const HOURS = Array.from({ length: 24 }, (_, hour) => hour);

export default function LearningPage() {
  const { t } = useTranslation();
  const [params, setParams] = useSearchParams();
  const tab: Tab = params.get("tab") === "decided" ? "decided" : "pending";
  const status = useLearningStatus();
  const proposals = useProposals(tab);
  const items = proposals.data?.items ?? [];

  return (
    <div className="page" data-testid="learning-page">
      <p className="small"><Link className="link" to="/settings">← {t("settings.title")}</Link></p>
      <h1 className="page__title">{t("learning.title")}</h1>
      <p className="small muted">{t("learning.short")} {t("learning.personalOnly")}</p>
      {status.data && <RunPanel status={status.data} />}
      <section className="panel" aria-labelledby="learning-cards">
        <h2 id="learning-cards" className="sr-only">{t("learning.title")}</h2>
        <div className="chips" role="tablist" aria-label={t("learning.title")}>
          {TABS.map((v) => (
            <button key={v} type="button" role="tab" aria-selected={tab === v} className="chip"
              onClick={() => setParams(v === "pending" ? {} : { tab: v })}>
              {t(`learning.tabs.${v}`)}{v === "pending" && status.data?.pending ? ` · ${status.data.pending}` : ""}
            </button>
          ))}
        </div>
        {proposals.isLoading && <p className="muted">{t("app.loading")}</p>}
        {proposals.isError && <p className="form-error">{t("app.error")}</p>}
        {!proposals.isLoading && !proposals.isError && !items.length && (
          <p className="muted" data-testid="learning-empty">{tab === "pending" ? t("learning.empty") : t("learning.emptyDecided")}</p>
        )}
        <ul className="stack learning-list">
          {items.map((item) => <ProposalCard key={item.id} item={item} />)}
        </ul>
      </section>
    </div>
  );
}

function runText(run: LearningRun, t: (key: string, values?: Record<string, unknown>) => string): string {
  if (run.status === "failed") return t("learning.runResult.failed", { code: run.error_code ?? "—" });
  return t(`learning.runResult.${run.status}`, { count: run.proposals });
}

function RunPanel({ status }: { status: LearningStatus }) {
  const { t } = useTranslation();
  const formatDate = useFormatDate();
  const toast = useToast();
  const run = useRunNow();
  const save = useSaveLearningSettings();
  const [draft, setDraft] = useState<{ enabled: boolean; hour: number; limit: number } | null>(null);
  const [badLimit, setBadLimit] = useState(false);
  const form = draft ?? { enabled: status.enabled, hour: status.hour, limit: status.limit.limit_usd };
  const limit = status.limit;
  const ratio = limit.limit_usd > 0 ? limit.spent_usd / limit.limit_usd : null;
  const meter = {
    scope: "learning",
    limit_usd: limit.limit_usd,
    spent_usd: limit.spent_usd,
    ratio: limit.limit_usd > 0 ? ratio : limit.limit_usd === 0 ? Infinity : null,
    state: limit.state === "exceeded" ? "exceeded" : ratio !== null && ratio >= 0.8 ? "warning" : "ok",
  } as const;

  const runNow = () =>
    run.mutate(undefined, {
      onSuccess: (data) => toast.show(runText(data.run, t), data.run.status === "ok" || data.run.status === "no_signals" ? "ok" : "error"),
      onError: toast.error,
    });
  const submit = () =>
    save.mutate(
      { enabled: form.enabled, hour: form.hour, monthly_limit_usd: form.limit },
      { onSuccess: () => { setDraft(null); toast.show(t("app.saved"), "ok"); }, onError: toast.error },
    );

  return (
    <section className="panel" aria-labelledby="learning-run">
      <div className="page__head">
        <h2 id="learning-run">{t("learning.settings")}</h2>
        <button type="button" className="btn btn--primary" disabled={run.isPending} onClick={runNow}>
          {run.isPending ? t("learning.running") : t("learning.runNow")}
        </button>
      </div>
      {limit.state === "exceeded" && <p className="danger" data-testid="learning-limit-reached">{t("learning.limitReached")}</p>}
      <dl className="kv">
        <dt>{t("learning.spent")}</dt>
        <dd><BudgetMeter budget={meter} /></dd>
        <dt>{t("learning.lastRun")}</dt>
        <dd data-testid="learning-last-run">
          {status.last_run ? `${formatDate(status.last_run.started_at)} · ${runText(status.last_run, t)}` : t("learning.never")}
        </dd>
      </dl>
      <form className="stack" onSubmit={(e) => { e.preventDefault(); if (!badLimit) submit(); }}>
        <label className="check">
          <input type="checkbox" checked={form.enabled} onChange={(e) => setDraft({ ...form, enabled: e.target.checked })} />
          <span>{t("learning.enabled")}</span>
        </label>
        <div className="row">
          <label className="field"><span>{t("learning.hour")}</span>
            <select value={form.hour} onChange={(e) => setDraft({ ...form, hour: Number(e.target.value) })}>
              {HOURS.map((h) => <option key={h} value={h}>{`${String(h).padStart(2, "0")}:00`}</option>)}
            </select>
          </label>
          <label className="field"><span>{t("learning.limit")}</span>
            <MoneyInput value={form.limit} max={100} testId="learning-limit" onChange={(v) => setDraft({ ...form, limit: v })} onInvalid={setBadLimit} />
          </label>
        </div>
        <div><button type="submit" className="btn" disabled={save.isPending || badLimit}>{t("app.save")}</button></div>
      </form>
    </section>
  );
}

function ProposalCard({ item }: { item: Proposal }) {
  const { t } = useTranslation();
  const formatDate = useFormatDate();
  const toast = useToast();
  const decide = useDecide();
  const [why, setWhy] = useState(false);
  const act = (action: "accept" | "reject" | "rollback") =>
    decide.mutate({ id: item.id, action }, { onSuccess: () => toast.show(t(`learning.done.${action}`), "ok"), onError: toast.error });

  return (
    <li className="panel learning-card" data-testid="learning-card">
      <div className="page__head">
        <h3>{item.title}</h3>
        <span className={item.status === "pending" || item.status === "accepted" ? "tag" : "tag tag--quiet"}>{t(`learning.statuses.${item.status}`)}</span>
      </div>
      <p>{item.rule}</p>
      <dl className="kv small">
        {item.before && (<><dt>{t("learning.before")}</dt><dd>{item.before}</dd></>)}
        {item.after && (<><dt>{t("learning.after")}</dt><dd>{item.after}</dd></>)}
        {item.reason && (<><dt>{t("learning.reason")}</dt><dd>{item.reason}</dd></>)}
        <dt>{t("learning.risk")}</dt><dd>{t(`learning.risks.${item.risk}`)}</dd>
        <dt>{item.decided_at ? t("learning.decidedAt") : t("learning.expires")}</dt>
        <dd className="mono">{formatDate(item.decided_at ?? item.expires_at)}</dd>
      </dl>
      {why && (
        <ul className="mini-list" data-testid="learning-evidence">
          {item.evidence.map((e) => (
            <li key={e.id}>
              <span className="mini-list__title">{t(`learning.signals.${e.kind}`)}</span>
              <span className="mini-list__meta mono">{formatDate(e.created_at)}</span>
              <Link className="link" to={`/chat?c=${e.conversation_id}`}>{t("learning.openChat")} →</Link>
            </li>
          ))}
        </ul>
      )}
      <div className="row">
        {item.status === "pending" && (
          <>
            <button type="button" className="btn btn--primary" disabled={decide.isPending} onClick={() => act("accept")}>{t("learning.accept")}</button>
            <button type="button" className="btn" disabled={decide.isPending} onClick={() => act("reject")}>{t("learning.reject")}</button>
          </>
        )}
        {item.status === "accepted" && (
          <button type="button" className="btn" disabled={decide.isPending} onClick={() => act("rollback")}>{t("learning.rollback")}</button>
        )}
        <button type="button" className="btn btn--ghost" aria-expanded={why} onClick={() => setWhy(!why)}>
          {why ? t("learning.hideWhy") : t("learning.why")}
        </button>
      </div>
    </li>
  );
}
