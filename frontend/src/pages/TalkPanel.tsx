/**
 * «Разговор» (Phase 3V-3, D-32): a live voice conversation with Jarvis. The panel shows what was
 * said, asks for an on-screen confirmation before any task is created (voice cannot confirm), and
 * shows what this conversation costs. Closing the panel ends the conversation and frees the mic.
 *
 * F-29 (D-39): when the app goes to the background the conversation pauses; when the owner comes back
 * it continues by itself (the laptop gives OpenAI the history). If iOS needs a touch first, the panel
 * shows one big «▶ Продолжить» button. After 30 minutes away the conversation is closed; its text is in
 * the chat.
 *
 * F-29 (2nd check): the pause is also kept on the phone (a preference), so if iOS reloads the page or the panel is
 * drawn again, the «Разговор» button opens it again and the conversation goes on. Only «Закончить» or
 * closing the panel end it.
 */
import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import type { SpeechLanguage } from "../api/voice";
import { Modal } from "../components/Modal";
import { platform } from "../platform";
import { MicrophoneError } from "../voice/recorder";
import { NeedsTouch, TalkClient, type TalkEvent } from "../voice/talk";

/** Longer than this in the background and the conversation is closed (the laptop agrees). */
export const RESUME_WINDOW_MS = 30 * 60_000;

type State = "connecting" | "live" | "paused" | "touch" | "ended";

const PAUSED_KEY = "talk.paused"; // kept like other preferences: safe when storage is unavailable
export interface PausedTalk { workspaceId: string; conversationId: string; pausedAt: number; unplayed?: number }

/** A conversation paused less than 30 minutes ago, to go on with (F-29). */
export function readPausedTalk(): PausedTalk | null {
  try {
    const saved = JSON.parse(platform.readPreference(PAUSED_KEY) ?? "null") as PausedTalk | null;
    if (saved?.conversationId && Date.now() - saved.pausedAt <= RESUME_WINDOW_MS) return saved;
  } catch {
    // nothing usable saved
  }
  return null;
}

function savePausedTalk(paused: PausedTalk | null): void {
  platform.writePreference(PAUSED_KEY, paused ? JSON.stringify(paused) : "");
}

type Line = { role: "user" | "assistant"; text: string };
type Ask = Extract<TalkEvent, { type: "confirm" }>;

interface Props {
  workspaceId: string;
  language: SpeechLanguage;
  onClose(conversationId: string | null): void;
  /** A conversation paused before the page was drawn again: go on with it (F-29). */
  resume?: PausedTalk | null;
  /** Overrides the client, for tests. */
  clientFactory?: (onEvent: (e: TalkEvent) => void, onSpeaking: (on: boolean) => void) => TalkClient;
}

export function TalkPanel({ workspaceId, language, onClose, resume = null, clientFactory }: Props) {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  const [state, setState] = useState<State>("connecting");
  const [speaking, setSpeaking] = useState(false);
  const [lines, setLines] = useState<Line[]>([]);
  const [ask, setAsk] = useState<Ask | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [cost, setCost] = useState<{ session: number; month: number; limit: number } | null>(null);
  const [ending, setEnding] = useState<string | null>(null);
  const [conversationId, setConversationId] = useState<string | null>(null);
  const client = useRef<TalkClient | null>(null);
  const resumeNow = useRef<(touched: boolean) => void>(() => undefined);
  const endNow = useRef<() => void>(() => undefined);
  const stopNow = useRef<() => void>(() => undefined);
  const resumeFrom = useRef(resume);

  useEffect(() => {
    let error: string | null = null;
    let ended = false; // the laptop said why it ended (no automatic «continue» then)
    let running = false; // a conversation is open (or opening)
    let pausedAt: number | null = null;
    let unplayed = 0; // seconds of the answer not yet played when the app was left
    let id: string | null = null; // the chat conversation, once something is said
    let talkId: string | null = null; // F-29: known at once, what the laptop needs to go on
    const remember = (conversationId: string | null | undefined) => {
      if (!conversationId) return;
      id = conversationId;
      setConversationId(conversationId);
    };
    const pause = () => {
      running = false;
      pausedAt = Date.now();
      unplayed = client.current?.pause() ?? 0;
      const resumeId = talkId ?? id;
      if (resumeId) savePausedTalk({ workspaceId, conversationId: resumeId, pausedAt, unplayed });
    };
    const finish = (text: string) => {
      running = false;
      savePausedTalk(null);
      setState("ended");
      setAsk(null);
      setEnding(text);
    };
    const onEvent = (event: TalkEvent) => {
      switch (event.type) {
        case "ready":
          savePausedTalk(null);
          remember(event.conversation_id);
          if (event.talk_id) talkId = event.talk_id;
          break;
        case "listening": // «Слушаю — говорите» only once the sound really goes to the laptop
          setState("live");
          break;
        case "history": // after coming back: the whole conversation, even what never reached the phone
          setLines(event.items);
          break;
        case "conversation":
          remember(event.id);
          break;
        case "user":
        case "assistant":
          setLines((all) => [...all, { role: event.type, text: event.text }]);
          break;
        case "trim": // F-36: Jarvis was stopped mid-answer: keep only what was heard
          setLines((all) => {
            const last = all.map((line) => line.role).lastIndexOf("assistant");
            if (last < 0) return all;
            return event.text
              ? all.map((line, i) => (i === last ? { ...line, text: event.text } : line))
              : all.filter((_, i) => i !== last);
          });
          break;
        case "confirm":
          setAsk(event);
          break;
        case "confirm.result":
          setAsk(null);
          setNotice(t(event.ok ? "talk.created" : "talk.declined"));
          if (event.ok) void queryClient.invalidateQueries({ queryKey: ["tasks"] });
          break;
        case "usage":
          setCost({ session: event.session_usd, month: event.month_usd, limit: event.limit_usd });
          break;
        case "error":
          error = event.code;
          setEnding(t(`talk.errors.${event.code}`, { detail: event.detail ?? "—", defaultValue: t(`errors.${event.code}`, { defaultValue: t("talk.ended.failed") }) }));
          break;
        case "end":
          ended = true;
          savePausedTalk(null);
          remember(event.conversation_id);
          if (!error) setEnding(t(`talk.ended.${event.reason}`, { defaultValue: t("talk.ended.failed") }));
          break;
        case "closed":
          running = false;
          setAsk(null);
          void queryClient.invalidateQueries({ queryKey: ["talk-settings"] });
          void queryClient.invalidateQueries({ queryKey: ["conversations"] });
          if (!ended && !error && (talkId ?? id)) {
            setState("touch"); // the line dropped on its own: one press continues
            break;
          }
          setState("ended");
          setEnding((text) => text ?? t("talk.ended.closed"));
          break;
      }
    };
    const open = (resume: string | null, touched: boolean) => {
      error = null;
      ended = false;
      running = true;
      setState("connecting");
      setEnding(null);
      setNotice(null);
      const talk = clientFactory ? clientFactory(onEvent, setSpeaking) : new TalkClient(onEvent, setSpeaking);
      client.current = talk;
      talk.start(workspaceId, language, resume, touched, resume ? unplayed : 0).catch((e: unknown) => {
        if (client.current !== talk) return;
        running = false;
        if (e instanceof NeedsTouch) setState("touch");
        else finish(t(`voice.errors.${e instanceof MicrophoneError ? e.code : "mic_unavailable"}`));
      });
    };
    resumeNow.current = (touched) => open(talkId ?? id, touched);
    endNow.current = () => {
      running = false;
      savePausedTalk(null);
      client.current?.close(); // ended for good, the microphone is freed
    };
    // F-34: «Закончить» ends it on the screen at once; the laptop finishes saving in the background
    stopNow.current = () => {
      ended = true;
      running = false;
      savePausedTalk(null);
      client.current?.end();
      setSpeaking(false);
      setAsk(null);
      setState("ended");
      setEnding(t("talk.ended.owner"));
    };
    const comeBack = () => {
      if (pausedAt === null) return;
      const away = Date.now() - pausedAt;
      pausedAt = null;
      if (away > RESUME_WINDOW_MS) finish(t("talk.errors.talk_resume_expired"));
      else open(talkId ?? id, false);
    };
    const onVisibility = () => {
      if (document.visibilityState === "hidden") {
        if (!running) return;
        pause();
        setAsk(null);
        setState("paused");
        return;
      }
      comeBack();
    };
    // iOS home-screen apps do not always send visibilitychange: pagehide/pageshow/focus as well
    const onHide = () => onVisibility();
    const onShow = () => {
      if (document.visibilityState !== "hidden") comeBack();
    };
    document.addEventListener("visibilitychange", onVisibility);
    window.addEventListener("pagehide", onHide);
    window.addEventListener("pageshow", onShow);
    window.addEventListener("focus", onShow);
    const from = resumeFrom.current;
    if (from && from.workspaceId === workspaceId) {
      talkId = from.conversationId;
      unplayed = from.unplayed ?? 0;
      open(from.conversationId, false); // drawn again after a pause: go on by itself
    } else {
      open(null, true);
    }
    return () => {
      document.removeEventListener("visibilitychange", onVisibility);
      window.removeEventListener("pagehide", onHide);
      window.removeEventListener("pageshow", onShow);
      window.removeEventListener("focus", onShow);
      // not closed by the owner (the page is drawn again): pause, so it can go on; the mic goes off
      if (running) pause();
      else client.current?.close();
    };
  }, [workspaceId, language, clientFactory, queryClient, t]);

  const close = () => {
    endNow.current();
    onClose(conversationId);
  };
  const answer = (ok: boolean) => {
    if (ask) client.current?.answer(ask.id, ok);
  };

  const status =
    state === "connecting" ? t("talk.connecting")
    : state === "paused" ? t("talk.paused")
    : state === "touch" ? t("talk.touch")
    : state === "ended" ? ending
    : speaking ? t("talk.speaking") : t("talk.listening");
  const stopped = state === "ended" || state === "touch";
  return (
    <Modal
      title={t("talk.title")}
      onClose={close}
      footer={
        stopped ? (
          <button type="button" className="btn btn--primary" onClick={close} data-testid="talk-close">{conversationId ? t("talk.openText") : t("app.close")}</button>
        ) : (
          <button type="button" className="btn btn--danger" onClick={() => stopNow.current()} data-testid="talk-end">■ {t("talk.end")}</button>
        )
      }
    >
      <div className="stack" data-testid="talk-panel">
        {state === "touch" && (
          <button type="button" className="btn btn--primary talk-continue" onClick={() => resumeNow.current(true)} data-testid="talk-continue">
            ▶ {t("talk.continue")}
          </button>
        )}
        {speaking && !stopped && (
          <button type="button" className="btn btn--danger talk-stop" onClick={() => client.current?.stop()} data-testid="talk-stop">
            ■ {t("talk.stop")}
          </button>
        )}
        <p className={state === "ended" ? "warn" : "small"} role="status" data-testid="talk-status">
          {!stopped && <span className={`talk-dot${speaking ? " talk-dot--speaking" : ""}`} aria-hidden="true" />} {status}
        </p>
        <ol className="talk-log stack" data-testid="talk-log" aria-live="polite">
          {lines.map((line, index) => (
            <li key={index} className={`talk-line talk-line--${line.role}`}>
              <strong>{line.role === "user" ? t("talk.you") : "Jarvis"}:</strong> {line.text}
            </li>
          ))}
        </ol>
        {ask && (
          <div className="panel stack" role="alertdialog" aria-labelledby="talk-confirm-title" data-testid="talk-confirm">
            <p id="talk-confirm-title"><strong>{t("talk.confirmTask", { title: ask.title })}</strong></p>
            {ask.deadline && <p className="small muted">{t("talk.deadline", { date: new Date(ask.deadline).toLocaleString() })}</p>}
            <p className="small muted">{t("talk.confirmHint")}</p>
            <div className="row">
              <button type="button" className="btn btn--primary" onClick={() => answer(true)}>{t("app.confirm")}</button>
              <button type="button" className="btn" onClick={() => answer(false)}>{t("app.cancel")}</button>
            </div>
          </div>
        )}
        {notice && <p className="small ok" data-testid="talk-notice">{notice}</p>}
        {cost && (
          <p className="small muted" data-testid="talk-cost">
            {t("talk.cost", { session: cost.session.toFixed(2), month: cost.month.toFixed(2), limit: cost.limit.toFixed(2) })}
          </p>
        )}
      </div>
    </Modal>
  );
}
