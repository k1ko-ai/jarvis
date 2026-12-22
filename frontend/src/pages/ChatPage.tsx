import { useQueryClient } from "@tanstack/react-query";
import { useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import { useTranslation } from "react-i18next";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import {
  answerFallback, cancelRun, createConversation, deleteConversation, newClientMsgId, renameConversation, retryMessage,
  sendFeedback, sendMessage, uploadFile, useConversations, useMessages,
} from "../api/ai";
import { ApiError } from "../api/client";
import { isProfileCommand } from "../api/profile";
import type { Attachment, ChatMessage, FallbackRequest, FeedbackKind } from "../api/types";
import { Markdown } from "../chat/Markdown";
import { MemoryCandidatesCard } from "../chat/MemoryCandidates";
import { type LiveRun, useChatLive } from "../chat/useChatLive";
import { ConfirmDialog, Modal } from "../components/Modal";
import { useErrorText, useToast } from "../components/Toasts";
import { useFormatDate } from "../lib/format";
import { useWorkspace } from "../workspace/WorkspaceProvider";
import { addToDictionary, LOW_CONFIDENCE, useVoiceSettings, type DictionaryPair, type Transcript, type VoiceLanguage } from "../api/voice";
import { fixedWords } from "../voice/learn";
import { MicButton } from "../voice/MicButton";
import { SpeakButton } from "../voice/SpeakButton";
import { TalkButton } from "../voice/TalkButton";
import { useLaptopUnreachable, useVoiceBlock } from "../voice/useVoice";

export default function ChatPage() {
  const { t } = useTranslation();
  const { current } = useWorkspace();
  const [params, setParams] = useSearchParams();
  const selected = params.get("c");
  const conversations = useConversations();
  const queryClient = useQueryClient();
  const toast = useToast();
  const [busy, setBusy] = useState(false);

  const select = (id: string | null) => setParams(id && current ? { c: id, w: current.id } : {}, { replace: false });
  const startNew = async () => {
    setBusy(true);
    try {
      const created = await createConversation(current?.id);
      await queryClient.invalidateQueries({ queryKey: ["conversations"] });
      select(created.id);
    } catch (error) {
      toast.error(error);
    } finally {
      setBusy(false);
    }
  };
  const items = conversations.data?.items ?? [];
  // A conversation belongs to one workspace: after a switch the open one closes by itself, so a message is
  // never sent to a conversation of another workspace («Не найдено», owner's L-2 check). A link without
  // the workspace opens only a conversation from the current workspace's list.
  const owner = params.get("w");
  const open = selected && (owner ? owner === current?.id : conversations.isSuccess && items.some((c) => c.id === selected)) ? selected : null;

  return (
    <div className={`page chat-page${open ? " chat-page--open" : ""}`}>
      <aside className="panel chat-list" aria-label={t("chat.conversations")}>
        <div className="chat-list__head">
          <h1 className="page__title">{t("chat.title")}</h1>
          <button type="button" className="btn btn--primary" disabled={busy || !current} onClick={() => void startNew()}>+ {t("chat.new")}</button>
        </div>
        {items.length === 0 ? (
          <p className="muted">{conversations.isLoading ? t("app.loading") : t("chat.empty")}</p>
        ) : (
          <ul className="chat-list__items">
            {items.map((c) => (
              <li key={c.id}>
                <button
                  type="button"
                  className={`chat-list__item${c.id === open ? " is-active" : ""}`}
                  aria-current={c.id === open ? "true" : undefined}
                  onClick={() => select(c.id)}
                >
                  {c.title || t("chat.untitled")}
                </button>
              </li>
            ))}
          </ul>
        )}
      </aside>
      {open ? (
        <Thread
          key={`${current?.id}:${open}`}
          conversationId={open}
          title={items.find((c) => c.id === open)?.title ?? null}
          onBack={() => select(null)}
          onDeleted={() => select(null)}
        />
      ) : (
        <section className="panel chat-thread chat-thread--empty">
          <p className="muted">{t("chat.pick")}</p>
          <button type="button" className="btn btn--primary" disabled={busy || !current} onClick={() => void startNew()}>+ {t("chat.new")}</button>
        </section>
      )}
    </div>
  );
}

interface ThreadProps { conversationId: string; title: string | null; onBack(): void; onDeleted(): void }

function Thread({ conversationId, title, onBack, onDeleted }: ThreadProps) {
  const { t } = useTranslation();
  const { current } = useWorkspace();
  const messages = useMessages(conversationId);
  const live = useChatLive(conversationId);
  const queryClient = useQueryClient();
  const toast = useToast();
  const errorText = useErrorText();
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [renaming, setRenaming] = useState<string | null>(null);
  const [sendError, setSendError] = useState<ApiError | null>(null);

  const items = messages.data?.items ?? [];
  const running = items.find((m) => m.role === "assistant" && m.status === "streaming");
  const last = items[items.length - 1];
  const refresh = () => Promise.all([
    queryClient.invalidateQueries({ queryKey: ["messages"] }),
    queryClient.invalidateQueries({ queryKey: ["conversations"] }),
  ]);

  const remove = async () => {
    try {
      await deleteConversation(current?.id, conversationId);
      await queryClient.invalidateQueries({ queryKey: ["conversations"] });
      onDeleted();
    } catch (error) {
      toast.error(error);
    }
  };
  const saveTitle = async () => {
    if (renaming === null) return;
    try {
      await renameConversation(current?.id, conversationId, renaming.trim());
      setRenaming(null);
      await refresh();
    } catch (error) {
      toast.error(error);
    }
  };

  return (
    <section className="panel chat-thread" aria-label={title ?? t("chat.untitled")}>
      <header className="chat-thread__head">
        <button type="button" className="icon-btn chat-thread__back" aria-label={t("chat.back")} onClick={onBack}>←</button>
        {renaming === null ? (
          <h2 className="chat-thread__title">{title || t("chat.untitled")}</h2>
        ) : (
          <form className="chat-thread__rename" onSubmit={(e) => { e.preventDefault(); void saveTitle(); }}>
            <input aria-label={t("chat.rename")} value={renaming} maxLength={200} onChange={(e) => setRenaming(e.target.value)} autoFocus />
            <button type="submit" className="btn">{t("app.save")}</button>
            <button type="button" className="btn btn--ghost" onClick={() => setRenaming(null)}>{t("app.cancel")}</button>
          </form>
        )}
        {renaming === null && (
          <div className="chat-thread__actions">
            <button type="button" className="icon-btn" aria-label={t("chat.rename")} title={t("chat.rename")} onClick={() => setRenaming(title ?? "")}>✎</button>
            <button type="button" className="icon-btn" aria-label={t("app.delete")} title={t("app.delete")} onClick={() => setConfirmDelete(true)}>🗑︎</button>
          </div>
        )}
      </header>

      <ol className="chat-messages" aria-live="polite">
        {items.map((message) => (
          <MessageItem
            key={message.id}
            message={message}
            live={message.run_id ? live.runs[message.run_id] : undefined}
            isLast={message.id === last?.id}
            onRetry={async () => {
              try {
                await retryMessage(current?.id, message.id);
                await refresh();
              } catch (error) {
                toast.error(error);
              }
            }}
          />
        ))}
      </ol>

      {sendError?.code === "provider_not_configured" && (
        <p className="chat-notice">{errorText(sendError)} <Link className="link" to="/settings/ai">{t("chat.setupModel")} →</Link></p>
      )}

      <Composer
        conversationId={conversationId}
        runningRunId={running?.run_id ?? null}
        onSent={async () => {
          setSendError(null);
          await refresh();
        }}
        onError={(error) => {
          if (error instanceof ApiError && error.code === "provider_not_configured") setSendError(error);
          else toast.error(error);
        }}
      />

      {live.fallback && (
        <FallbackDialog
          request={live.fallback}
          onAnswer={async (decision) => {
            const request = live.fallback;
            live.dismissFallback();
            if (!request) return;
            try {
              await answerFallback(request.run_id, decision);
            } catch (error) {
              toast.error(error);
            }
          }}
        />
      )}
      {confirmDelete && (
        <ConfirmDialog
          title={t("app.delete")}
          text={t("chat.deleteConfirm")}
          confirmLabel={t("app.delete")}
          danger
          onConfirm={() => void remove()}
          onClose={() => setConfirmDelete(false)}
        />
      )}
    </section>
  );
}

function MessageItem({ message, live, isLast, onRetry }: { message: ChatMessage; live?: LiveRun; isLast: boolean; onRetry(): void }) {
  const { t, i18n } = useTranslation();
  const formatDate = useFormatDate();
  const voiceBlock = useVoiceBlock();
  if (message.role === "user") {
    return (
      <li className="msg msg--user">
        <div className="msg__bubble">
          <p className="msg__text">{message.content}</p>
          {message.attachments.length > 0 && (
            <ul className="msg__files">{message.attachments.map((a) => <li key={a.upload_id}>📎︎ {a.name}</li>)}</ul>
          )}
        </div>
        <span className="msg__meta mono">{message.modality === "voice" && <span title={t("voice.fromVoice")}>🎙︎ </span>}{formatDate(message.created_at)}</span>
      </li>
    );
  }
  const streaming = message.status === "streaming";
  const text = streaming ? (live?.text ?? "") : message.content;
  const errorKey = `errors.${message.error_code}`;
  return (
    <li className={`msg msg--assistant msg--${message.status}`}>
      <div className="msg__bubble">
        {text ? <Markdown text={text} /> : streaming && <p className="muted">{t("chat.thinking")}</p>}
        {streaming && live?.tools.length ? (
          <ul className="msg__tools">{live.tools.map((x) => <li key={x.tool} className={`tool tool--${x.status}`}>{x.tool}</li>)}</ul>
        ) : null}
        {message.status === "cancelled" && <p className="msg__status">{t("chat.cancelled")}</p>}
        {message.status === "done" && message.error_code === "output_truncated" && (
          <p className="msg__status">{t("chat.truncated")}</p>
        )}
        {message.status === "error" && (
          <p className="msg__status msg__status--error">
            {t("chat.failed")}: {message.error_code && i18n.exists(errorKey) ? t(errorKey) : message.error_code}
          </p>
        )}
        {(message.status === "error" || message.status === "cancelled") && isLast && (
          <button type="button" className="btn btn--small" onClick={onRetry}>↻ {t("chat.retry")}</button>
        )}
        {message.status === "done" && message.content && (
          <div className="msg__speak"><SpeakButton messageId={message.id} block={voiceBlock} /></div>
        )}
      </div>
      {!streaming && message.used?.memory_candidates && <MemoryCandidatesCard candidates={message.used.memory_candidates} />}
      {!streaming && message.used && <UsedBlock message={message} />}
      {!streaming && (message.status === "done" || message.status === "cancelled") && <FeedbackBar message={message} />}
    </li>
  );
}

function UsedBlock({ message }: { message: ChatMessage }) {
  const { t } = useTranslation();
  const used = message.used;
  if (!used) return null;
  return (
    <details className="msg__used">
      <summary>
        {t("chat.used")}: {used.provider_name} · <span className="mono">{used.model}</span>
        {used.fallback && <span className="badge badge--warn">⇄</span>}
      </summary>
      <dl className="kv">
        <dt>{t("ai.role")}</dt><dd>{t(`ai.roleNames.${used.role}`, { defaultValue: used.role })}</dd>
        <dt>{t("ai.model")}</dt><dd className="mono">{used.provider} · {used.model}</dd>
        {used.memory && used.memory.length > 0 && (<><dt>{t("memory.widget")}</dt><dd>{used.memory.length}</dd></>)}
        {used.tools.length > 0 && (<><dt>{t("chat.tools")}</dt><dd>{used.tools.map((x) => `${x.name}${x.ok ? "" : " ✗"}`).join(", ")}</dd></>)}
        {message.tokens && (<><dt>Tokens</dt><dd className="mono">{message.tokens.in ?? 0} / {message.tokens.out ?? 0}</dd></>)}
      </dl>
      {used.fallback && (
        <p className="msg__fallback">{t("chat.fallbackLabel", { from: `${used.fallback.from.provider_id} · ${used.fallback.from.model}` })}</p>
      )}
    </details>
  );
}

function FeedbackBar({ message }: { message: ChatMessage }) {
  const { t } = useTranslation();
  const { current } = useWorkspace();
  const queryClient = useQueryClient();
  const toast = useToast();
  const [correcting, setCorrecting] = useState(false);
  const [corrected, setCorrected] = useState(message.content);
  const [comment, setComment] = useState("");
  // F-44: 👎 first asks what was wrong; one feedback goes with the reason (it is the learning signal's note)
  const [asking, setAsking] = useState(false);
  const [ownReason, setOwnReason] = useState<string | null>(null);

  const rate = async (kind: FeedbackKind, extra: { comment?: string; corrected_text?: string } = {}) => {
    try {
      await sendFeedback(current?.id, message.id, kind, extra);
      await queryClient.invalidateQueries({ queryKey: ["messages"] });
      toast.show(t("chat.thanks"), "ok");
      setCorrecting(false);
      setAsking(false);
      setOwnReason(null);
    } catch (error) {
      toast.error(error);
    }
  };
  const reasons = ["long", "wrong", "offTopic"] as const;
  return (
    <div className="msg__feedback">
      <button type="button" className={`icon-btn${message.feedback === "thumbs_up" ? " is-on" : ""}`} aria-label={t("chat.thumbsUp")} title={t("chat.thumbsUp")} aria-pressed={message.feedback === "thumbs_up"} onClick={() => void rate("thumbs_up")}>👍︎</button>
      <button type="button" className={`icon-btn${message.feedback === "thumbs_down" ? " is-on" : ""}`} aria-label={t("chat.thumbsDown")} title={t("chat.thumbsDown")} aria-pressed={message.feedback === "thumbs_down"} aria-expanded={asking} onClick={() => setAsking((open) => !open)}>👎︎</button>
      <button type="button" className={`icon-btn${message.feedback === "correction" ? " is-on" : ""}`} aria-label={t("chat.correct")} title={t("chat.correct")} onClick={() => setCorrecting(true)}>✎</button>
      {asking && (
        <div className="msg__reasons" role="group" aria-label={t("chat.reason.title")} data-testid="feedback-reasons">
          <span className="small muted">{t("chat.reason.title")}</span>
          {reasons.map((key) => (
            <button key={key} type="button" className="chip" onClick={() => void rate("thumbs_down", { comment: t(`chat.reason.${key}`) })}>{t(`chat.reason.${key}`)}</button>
          ))}
          {ownReason === null ? (
            <button type="button" className="chip" onClick={() => setOwnReason("")}>{t("chat.reason.other")}</button>
          ) : (
            <span className="msg__reason-own">
              <input aria-label={t("chat.reason.other")} value={ownReason} onChange={(e) => setOwnReason(e.target.value)} maxLength={4000} autoFocus />
              <button type="button" className="btn btn--small btn--primary" disabled={!ownReason.trim()} onClick={() => void rate("thumbs_down", { comment: ownReason.trim() })}>{t("app.save")}</button>
            </span>
          )}
          <button type="button" className="chip" onClick={() => void rate("thumbs_down")}>{t("chat.reason.none")}</button>
        </div>
      )}
      {correcting && (
        <Modal
          title={t("chat.correctionTitle")}
          onClose={() => setCorrecting(false)}
          footer={
            <>
              <button type="button" className="btn btn--ghost" onClick={() => setCorrecting(false)}>{t("app.cancel")}</button>
              <button type="button" className="btn btn--primary" disabled={!corrected.trim()} onClick={() => void rate("correction", { corrected_text: corrected, comment: comment.trim() || undefined })}>{t("app.save")}</button>
            </>
          }
        >
          <label className="field">
            <span>{t("chat.correctionText")}</span>
            <textarea rows={8} value={corrected} onChange={(e) => setCorrected(e.target.value)} maxLength={32000} />
          </label>
          <label className="field">
            <span>{t("chat.comment")}</span>
            <input value={comment} onChange={(e) => setComment(e.target.value)} maxLength={4000} />
          </label>
        </Modal>
      )}
    </div>
  );
}

interface ComposerProps { conversationId: string; runningRunId: string | null; onSent(): Promise<unknown>; onError(error: unknown): void }

function Composer({ conversationId, runningRunId, onSent, onError }: ComposerProps) {
  const { t } = useTranslation();
  const { current } = useWorkspace();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const toast = useToast();
  const [text, setText] = useState("");
  const [files, setFiles] = useState<Attachment[]>([]);
  const [uploading, setUploading] = useState(false);
  const [sending, setSending] = useState(false);
  // Phase 3V: the draft holds recognised speech; a low-confidence result stays highlighted until edited
  const [fromVoice, setFromVoice] = useState(false);
  const [unsure, setUnsure] = useState(false);
  // 3V-2: what the field got from voice (after Claude's correction) and what the recogniser heard
  const [heard, setHeard] = useState<{ text: string; original: string; corrected: boolean; language: VoiceLanguage } | null>(null);
  const [showOriginal, setShowOriginal] = useState(false);
  // 3V-2: words the owner fixed before sending, offered for the dictionary one at a time
  const [learn, setLearn] = useState<{ language: VoiceLanguage; pairs: DictionaryPair[] } | null>(null);
  const voiceBlock = useVoiceBlock("listen");
  const unreachable = useLaptopUnreachable(); // F-15: sending needs the laptop too
  const voiceSettings = useVoiceSettings();
  const fileInput = useRef<HTMLInputElement>(null);
  // Kept across retries of the same draft so a re-send is de-duplicated by the server.
  const clientMsgId = useRef(newClientMsgId());

  const submit = async (event?: FormEvent) => {
    event?.preventDefault();
    const content = text.trim();
    if (!content || sending || runningRunId) return;
    // L-2: «заполни профиль» in Personal opens the questionnaire; it is not sent to the model
    if (current?.kind === "personal" && !current.contains_client_pii && isProfileCommand(content)) {
      setText("");
      navigate("/settings/profile/interview");
      return;
    }
    setSending(true);
    try {
      const result = await sendMessage(
        current?.id, conversationId, content, files.map((f) => f.upload_id), clientMsgId.current, fromVoice ? "voice" : "text",
      );
      if (result.warnings.includes("cg1_masked")) toast.show(t("chat.masked"));
      if (heard) {
        const pairs = fixedWords(heard.text, content);
        setLearn(pairs.length ? { language: heard.language, pairs } : null);
      }
      setText("");
      setFiles([]);
      setFromVoice(false);
      setUnsure(false);
      setHeard(null);
      setShowOriginal(false);
      clientMsgId.current = newClientMsgId();
      await onSent();
    } catch (error) {
      onError(error);
    } finally {
      setSending(false);
    }
  };
  const onKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) void submit();
    if (event.key === "Enter" && !event.shiftKey) event.preventDefault();
  };
  const addSpeech = (result: Transcript, language: VoiceLanguage) => {
    if (!result.text) {
      toast.show(t("voice.nothingHeard"));
      return;
    }
    setText(result.text); // F-11: a new phrase replaces the field, so old text is never mixed in
    setFromVoice(true);
    setUnsure(result.confidence < LOW_CONFIDENCE);
    setHeard({ text: result.text, original: result.original, corrected: result.corrected, language: result.language ?? language });
    setShowOriginal(false);
    setLearn(null);
  };
  const answerLearn = async (yes: boolean) => {
    if (!learn) return;
    const [pair, ...rest] = learn.pairs;
    setLearn(rest.length ? { ...learn, pairs: rest } : null);
    if (!yes) return;
    try {
      await addToDictionary(learn.language, pair.wrong, pair.right);
      await queryClient.invalidateQueries({ queryKey: ["voice-settings"] });
      toast.show(t("voice.learn.added"), "ok");
    } catch (error) {
      toast.error(error);
    }
  };
  const attach = async (list: FileList | null) => {
    if (!list?.length) return;
    setUploading(true);
    try {
      for (const file of Array.from(list)) {
        const uploaded = await uploadFile(current?.id, file);
        setFiles((all) => [...all, uploaded]);
      }
    } catch (error) {
      toast.error(error);
    } finally {
      setUploading(false);
      if (fileInput.current) fileInput.current.value = "";
    }
  };

  return (
    <form className="composer" onSubmit={(e) => void submit(e)}>
      {files.length > 0 && (
        <ul className="composer__files">
          {files.map((f) => (
            <li key={f.upload_id} className="chip">
              📎︎ {f.name}
              <button type="button" className="icon-btn" aria-label={t("chat.removeFile")} onClick={() => setFiles((all) => all.filter((x) => x.upload_id !== f.upload_id))}>×</button>
            </li>
          ))}
        </ul>
      )}
      <div className="composer__row">
        <input
          ref={fileInput}
          type="file"
          hidden
          multiple
          accept=".txt,.md,.pdf,.docx,.xlsx,.csv,.png,.jpg,.jpeg,.webp"
          onChange={(e) => void attach(e.target.files)}
          data-testid="file-input"
        />
        <button type="button" className="icon-btn" aria-label={t("chat.attach")} title={t("chat.attach")} disabled={uploading} onClick={() => fileInput.current?.click()}>📎︎</button>
        <MicButton block={voiceBlock} maxSeconds={voiceSettings.data?.max_seconds ?? 60} onText={addSpeech} />
        <TalkButton />
        <textarea
          className={`composer__input${unsure ? " composer__input--unsure" : ""}`}
          aria-label={t("chat.placeholder")}
          aria-describedby={unsure ? "voice-unsure" : undefined}
          placeholder={t("chat.placeholder")}
          title={t("chat.shortcuts")}
          rows={1}
          maxLength={32000}
          value={text}
          onChange={(e) => {
            setText(e.target.value);
            setUnsure(false);
            if (!e.target.value.trim()) {
              setFromVoice(false);
              setHeard(null);
            }
          }}
          onKeyDown={onKeyDown}
          data-testid="composer-input"
        />
        {runningRunId ? (
          <button type="button" className="btn btn--danger" onClick={() => void cancelRun(runningRunId).catch(onError)}>■ {t("chat.stop")}</button>
        ) : (
          <button type="submit" className="btn btn--primary composer__send" aria-label={t("chat.send")} disabled={!text.trim() || sending || uploading || unreachable} title={unreachable ? t("offline.needsLaptop") : undefined}><span className="composer__send-icon" aria-hidden="true">➤</span><span className="composer__send-text">{t("chat.send")}</span></button>
        )}
      </div>
      {unsure && <p id="voice-unsure" className="composer__hint small warn" role="status">{t("voice.unsure")}</p>}
      {heard?.corrected && (
        <div className="composer__hint small" data-testid="voice-original">
          <button type="button" className="btn btn--ghost btn--small" onClick={() => setShowOriginal((v) => !v)} aria-expanded={showOriginal}>
            {t("voice.original.toggle")}
          </button>
          {showOriginal && (
            <>
              {" "}<span className="muted">«{heard.original}»</span>{" "}
              <button type="button" className="btn btn--ghost btn--small" onClick={() => { setText(heard.original); setHeard({ ...heard, text: heard.original, corrected: false }); }}>
                {t("voice.original.use")}
              </button>
            </>
          )}
        </div>
      )}
      {learn && (
        <div className="composer__hint small" role="status" data-testid="voice-learn">
          {t("voice.learn.ask", { lang: learn.language.toUpperCase(), wrong: learn.pairs[0].wrong, right: learn.pairs[0].right })}{" "}
          <button type="button" className="btn btn--small" onClick={() => void answerLearn(true)}>{t("voice.learn.yes")}</button>{" "}
          <button type="button" className="btn btn--ghost btn--small" onClick={() => void answerLearn(false)}>{t("voice.learn.no")}</button>
        </div>
      )}
    </form>
  );
}

function FallbackDialog({ request, onAnswer }: { request: FallbackRequest; onAnswer(decision: "once" | "session" | "no"): void }) {
  const { t, i18n } = useTranslation();
  const reasonKey = `errors.${request.error}`;
  return (
    <Modal
      title={t("chat.fallbackTitle")}
      onClose={() => onAnswer("no")}
      footer={
        <>
          <button type="button" className="btn btn--ghost" onClick={() => onAnswer("no")}>{t("chat.fallbackNo")}</button>
          <button type="button" className="btn" onClick={() => onAnswer("session")}>{t("chat.fallbackSession")}</button>
          <button type="button" className="btn btn--primary" onClick={() => onAnswer("once")}>{t("chat.fallbackOnce")}</button>
        </>
      }
    >
      <p>
        {t("chat.fallbackText", {
          from: `${request.from.provider_id} · ${request.from.model}`,
          to: `${request.to.provider_id} · ${request.to.model}`,
          reason: i18n.exists(reasonKey) ? t(reasonKey) : request.reason,
        })}
      </p>
      {request.cost_ratio !== null && request.cost_ratio > 1 && <p className="warn">{t("chat.fallbackCost", { ratio: request.cost_ratio })}</p>}
    </Modal>
  );
}
