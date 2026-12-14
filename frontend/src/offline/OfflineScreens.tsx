/**
 * The app while the laptop does not answer (Phase 3M part 2): the PIN opens the phone's
 * encrypted copy; chats, tasks and memory are read from it; new messages and tasks wait in the
 * outbox. Everything that needs the laptop (approvals, Emergency Stop, settings, PIN, devices,
 * memory edits) is shown disabled with «нужна связь с ноутбуком».
 */
import { useEffect, useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { useAuth } from "../auth/AuthProvider";
import { Frame, PinForm } from "../auth/AuthScreens";
import { ConfirmDialog } from "../components/Modal";
import { useErrorText } from "../components/Toasts";
import { useOffline } from "./OfflineProvider";
import type { OutboxItem } from "./outbox";
import { MAX_WRONG_PINS } from "./vault";

function useFormat() {
  const { i18n } = useTranslation();
  return (iso: string | null | undefined) => {
    if (!iso) return "—";
    try {
      return new Intl.DateTimeFormat(i18n.language === "en" ? "en-GB" : i18n.language === "uz" ? "uz-UZ" : "ru-RU", { dateStyle: "short", timeStyle: "short" }).format(new Date(iso));
    } catch {
      return iso;
    }
  };
}

/** «Ноутбук недоступен — …» with the time to the next attempt and «Повторить сейчас». */
export function OfflineBanner({ working }: { working: boolean }) {
  const { t } = useTranslation();
  const { nextRetryAt, retryNow } = useAuth();
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 1_000);
    return () => window.clearInterval(timer);
  }, []);
  const seconds = nextRetryAt ? Math.max(0, Math.ceil((nextRetryAt - now) / 1000)) : null;
  return (
    <div className="banner banner--warn" role="status" data-testid="offline-banner">
      <p>
        {working ? t("offline.banner") : t("offline.bannerOnline")}
        {seconds !== null && <span className="small muted"> · {t("offline.retryIn", { s: seconds })}</span>}
      </p>
      <button type="button" className="btn btn--small" onClick={retryNow}>{t("offline.retryNow")}</button>
    </div>
  );
}

export function OfflineUnlockScreen() {
  const { t } = useTranslation();
  const { unlockOffline } = useAuth();
  return (
    <Frame title={t("offline.unlockTitle")} text={t("offline.unlockText", { count: MAX_WRONG_PINS })}>
      <OfflineBanner working={false} />
      <PinForm submitLabel={t("auth.unlock")} onSubmit={unlockOffline} />
    </Frame>
  );
}

type Tab = "chat" | "tasks" | "memory" | "queue";

function StatusChip({ item }: { item: OutboxItem }) {
  const { t } = useTranslation();
  return (
    <span className={`badge${item.status === "failed" ? " badge--warn" : ""}`} data-status={item.status}>
      {t(`offline.status.${item.status}`)}
      {item.error ? ` (${item.error})` : ""}
    </span>
  );
}

export function OfflineApp() {
  const { t } = useTranslation();
  const { lock, signOutAndWipe } = useAuth();
  const { snapshot, outbox, queue } = useOffline();
  const errorText = useErrorText();
  const fmt = useFormat();
  const [tab, setTab] = useState<Tab>("chat");
  const [workspaceId, setWorkspaceId] = useState<string | null>(null);
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [draft, setDraft] = useState("");
  const [taskTitle, setTaskTitle] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [confirmWipe, setConfirmWipe] = useState(false);

  const workspaces = snapshot?.workspaces ?? [];
  const workspace = workspaces.find((w) => w.id === workspaceId) ?? workspaces.find((w) => w.kind === "personal") ?? workspaces[0];
  const conversation = workspace?.conversations.find((c) => c.id === conversationId) ?? null;
  const needsLaptop = t("offline.needsLaptop");

  async function add(event: FormEvent, item: Parameters<typeof queue>[0], reset: () => void) {
    event.preventDefault();
    setError(null);
    try {
      await queue(item);
      reset();
    } catch (e) {
      setError(errorText(e));
    }
  }

  const tabs: Tab[] = ["chat", "tasks", "memory", "queue"];
  return (
    <div className="shell shell--offline">
      <header className="topbar">
        <div className="topbar__brand">
          <span className="brand">JARVIS</span>
          <span className="status status--offline" role="status"><span className="status__dot" aria-hidden="true" /><span className="status__label">{t("status.offline")}</span></span>
        </div>
        {workspaces.length > 1 && (
          <label className="field field--inline">
            <span className="sr-only">{t("ws.label")}</span>
            <select value={workspace?.id ?? ""} onChange={(e) => { setWorkspaceId(e.target.value); setConversationId(null); }}>
              {workspaces.map((w) => <option key={w.id} value={w.id}>{w.name}</option>)}
            </select>
          </label>
        )}
        <div className="topbar__actions">
          <button type="button" className="icon-btn" aria-label={t("auth.lockNow")} title={t("auth.lockNow")} onClick={() => void lock()}>🔒︎</button>
          <button type="button" className="btn btn--danger btn--small" disabled title={needsLaptop}>{t("stop.button")} · {needsLaptop}</button>
        </div>
      </header>
      <main className="content content--offline">
        <OfflineBanner working />
        <p className="small muted">{t("offline.savedAt", { time: fmt(snapshot?.generated_at) })}</p>
        <div className="chips" role="tablist">
          {tabs.map((key) => (
            <button key={key} type="button" role="tab" className="chip" aria-selected={tab === key} onClick={() => setTab(key)}>
              {t(`offline.${key}`)}
              {key === "queue" && outbox.some((i) => i.status === "queued") ? ` · ${outbox.filter((i) => i.status === "queued").length}` : ""}
            </button>
          ))}
        </div>
        {error && <p className="form-error" role="alert">{error}</p>}

        {tab === "chat" && !conversation && (
          <section className="panel">
            {workspace?.conversations.length ? (
              <ul className="mini-list">
                {workspace.conversations.map((c) => (
                  <li key={c.id}>
                    <button type="button" className="link-btn" onClick={() => setConversationId(c.id)}>{c.title || t("chat.untitled")}</button>
                    <span className="small muted"> {fmt(c.updated_at)}</span>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="muted">{t("offline.noConversations")}</p>
            )}
            <p className="small muted">{t("offline.newChatNeedsLaptop")}</p>
          </section>
        )}

        {tab === "chat" && conversation && workspace && (
          <section className="panel" aria-label={conversation.title || t("chat.untitled")}>
            <div className="page__head">
              <h2>{conversation.title || t("chat.untitled")}</h2>
              <button type="button" className="btn btn--small" onClick={() => setConversationId(null)}>{t("offline.back")}</button>
            </div>
            <ol className="offline-messages">
              {conversation.messages.map((m) => (
                <li key={m.id} className={`offline-msg offline-msg--${m.role}`}>{m.content}</li>
              ))}
              {outbox
                .filter((i) => i.kind === "chat_message" && i.conversation_id === conversation.id && !conversation.messages.some((m) => m.client_msg_id === i.id))
                .map((i) => (
                  <li key={i.id} className="offline-msg offline-msg--user offline-msg--queued">
                    {i.kind === "chat_message" ? i.content : ""} <StatusChip item={i} />
                  </li>
                ))}
            </ol>
            <form className="stack" onSubmit={(e) => void add(e, { kind: "chat_message", conversation_id: conversation.id, content: draft, workspace_id: workspace.id }, () => setDraft(""))}>
              <label className="field"><span>{t("offline.message")}</span>
                <textarea rows={3} value={draft} onChange={(e) => setDraft(e.target.value)} placeholder={t("offline.messagePlaceholder")} />
              </label>
              <div className="row">
                <button type="submit" className="btn btn--primary" disabled={!draft.trim()}>{t("offline.toQueue")}</button>
                {/* Phase 3V: no voice offline — recognition needs the laptop */}
                <button type="button" className="icon-btn" disabled title={`${t("voice.record")} · ${needsLaptop}`} aria-label={`${t("voice.record")} · ${needsLaptop}`} data-testid="mic-button-offline">🎙︎</button>
              </div>
            </form>
          </section>
        )}

        {tab === "tasks" && workspace && (
          <section className="panel">
            <form className="row" onSubmit={(e) => void add(e, { kind: "task", title: taskTitle, workspace_id: workspace.id }, () => setTaskTitle(""))}>
              <label className="field"><span>{t("offline.newTask")}</span>
                <input type="text" value={taskTitle} maxLength={300} onChange={(e) => setTaskTitle(e.target.value)} />
              </label>
              <div><button type="submit" className="btn btn--primary" disabled={!taskTitle.trim()}>{t("offline.toQueue")}</button></div>
            </form>
            <ul className="mini-list">
              {outbox
                .filter((i) => i.kind === "task" && i.workspace_id === workspace.id && !workspace.tasks.some((task) => task.client_task_id === i.id))
                .map((i) => <li key={i.id}>{i.kind === "task" ? i.title : ""} <StatusChip item={i} /></li>)}
              {workspace.tasks.map((task) => (
                <li key={task.id}>{task.title} <span className="small muted">· {t(`tasks.statuses.${task.status}`, { defaultValue: task.status })}</span></li>
              ))}
            </ul>
            {!workspace.tasks.length && <p className="muted">{t("offline.empty")}</p>}
            <p className="small muted">{t("offline.tasksReadOnly")}</p>
          </section>
        )}

        {tab === "memory" && workspace && (
          <section className="panel">
            <p className="small muted">{t("offline.memoryReadOnly")}</p>
            {workspace.memory === null ? (
              <p className="muted">{t("offline.memoryLocked")}</p>
            ) : workspace.memory.length ? (
              <ul className="mini-list">{workspace.memory.map((m) => <li key={m.id}>{m.content}</li>)}</ul>
            ) : (
              <p className="muted">{t("offline.empty")}</p>
            )}
          </section>
        )}

        {tab === "queue" && (
          <section className="panel">
            {outbox.length ? (
              <ul className="mini-list">
                {outbox.map((i) => (
                  <li key={i.id}>
                    {i.kind === "task" ? `${t("offline.newTask")}: ${i.title}` : i.content} <StatusChip item={i} />
                  </li>
                ))}
              </ul>
            ) : (
              <p className="muted">{t("offline.queueEmpty")}</p>
            )}
          </section>
        )}

        <section className="panel">
          <p className="small muted">{t("offline.whatNeedsLaptop")}</p>
          <div className="row">
            <button type="button" className="btn" disabled title={needsLaptop}>{t("nav.settings")} · {needsLaptop}</button>
            <button type="button" className="btn btn--danger" onClick={() => setConfirmWipe(true)}>{t("offline.signOutWipe")}</button>
          </div>
        </section>
      </main>
      {confirmWipe && (
        <ConfirmDialog
          title={t("offline.signOutWipe")}
          text={t("offline.signOutWipeConfirm")}
          confirmLabel={t("offline.signOutWipe")}
          danger
          onConfirm={() => void signOutAndWipe()}
          onClose={() => setConfirmWipe(false)}
        />
      )}
    </div>
  );
}
