/**
 * Push-to-talk (Phase 3V): press to start, press again to stop; holding the button longer than half
 * a second and letting go also stops. The recognised text goes back to the composer; it is never sent
 * from here (acceptance 2, 3).
 */
import { useEffect, useRef, useState, type MouseEvent } from "react";
import { useTranslation } from "react-i18next";
import { transcribe, type SpeechLanguage, type Transcript, type VoiceLanguage } from "../api/voice";
import { useErrorText } from "../components/Toasts";
import { useWorkspace } from "../workspace/WorkspaceProvider";
import { MicrophoneError, Recorder } from "./recorder";
import type { VoiceBlock } from "./useVoice";

const HOLD_MS = 500;
const WARN_BEFORE_END_S = 10;

type State = "idle" | "recording" | "transcribing";

// F-11: the language of the next phrase, chosen before recording and kept on this device.
// D-35: «Авто» first and by default; RU / UZ / EN stay as a manual fallback.
const LANGUAGES: SpeechLanguage[] = ["auto", "ru", "uz", "en"];
const LANGUAGE_KEY = "jarvis.voice.language";

export function savedLanguage(): SpeechLanguage {
  try {
    const value = localStorage.getItem(LANGUAGE_KEY);
    return LANGUAGES.includes(value as SpeechLanguage) ? (value as SpeechLanguage) : "auto";
  } catch {
    return "auto";
  }
}

interface Props {
  block: VoiceBlock | null;
  maxSeconds: number;
  onText(result: Transcript, language: VoiceLanguage): void;
  /** Overrides the microphone, for tests. */
  recorderFactory?: () => Recorder;
}

export function MicButton({ block, maxSeconds, onText, recorderFactory }: Props) {
  const { t } = useTranslation();
  const errorText = useErrorText();
  const { current } = useWorkspace();
  const [state, setState] = useState<State>("idle");
  const [seconds, setSeconds] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [language, setLanguage] = useState<SpeechLanguage>(savedLanguage);
  const recorder = useRef<Recorder | null>(null);
  const pressedAt = useRef(0);
  const timer = useRef<number | null>(null);
  const stopRef = useRef<() => void>(() => undefined);

  const clearTimer = () => {
    if (timer.current !== null) window.clearInterval(timer.current);
    timer.current = null;
  };

  // Leaving the chat or the page never leaves the microphone on.
  useEffect(() => () => {
    clearTimer();
    recorder.current?.cancel();
  }, []);

  const start = async () => {
    setError(null);
    const next = recorderFactory ? recorderFactory() : new Recorder();
    recorder.current = next;
    try {
      await next.start();
    } catch (e) {
      recorder.current = null;
      setError(t(`voice.errors.${e instanceof MicrophoneError ? e.code : "mic_unavailable"}`));
      return;
    }
    setSeconds(0);
    setState("recording");
    const began = Date.now();
    timer.current = window.setInterval(() => {
      const elapsed = Math.floor((Date.now() - began) / 1000);
      setSeconds(elapsed);
      if (elapsed >= maxSeconds) stopRef.current();
    }, 250);
  };

  const stop = async () => {
    clearTimer();
    const wav = recorder.current?.stop() ?? null;
    recorder.current = null;
    if (!wav) {
      setState("idle");
      return;
    }
    setState("transcribing");
    try {
      const result = await transcribe(current?.id, wav, language);
      // D-35: in «Авто» the dictionary and corrections follow the language that was found
      onText(result, result.language ?? (language === "auto" ? "ru" : language));
    } catch (e) {
      setError(errorText(e));
    } finally {
      setState("idle");
    }
  };
  // The timer reads the latest stop() through this ref.
  useEffect(() => {
    stopRef.current = () => void stop();
  });

  const blocked = block !== null && block !== "loading";
  const disabled = blocked || block === "loading" || state === "transcribing";
  // F-31: in a client workspace the buttons stay pressable (grey), so the iPhone can show why
  const clientData = block === "client_data";
  const explain = () => setError(t("voice.blocked.client_data"));

  const onPointerDown = () => {
    if (disabled) return;
    if (state === "idle") {
      pressedAt.current = Date.now();
      void start();
    } else if (state === "recording") {
      pressedAt.current = 0;
      void stop();
    }
  };
  const onPointerUp = () => {
    if (state === "recording" && pressedAt.current && Date.now() - pressedAt.current > HOLD_MS) void stop();
  };
  // Keyboard (Enter, Space) fires click with detail 0: toggle there; pointer presses are handled above.
  const onClick = (event: MouseEvent) => {
    if (clientData) return explain();
    if (disabled || event.detail !== 0) return;
    if (state === "idle") void start();
    else if (state === "recording") void stop();
  };

  const nextLanguage = () => {
    const next = LANGUAGES[(LANGUAGES.indexOf(language) + 1) % LANGUAGES.length];
    setLanguage(next);
    try {
      localStorage.setItem(LANGUAGE_KEY, next);
    } catch {
      // private mode: the choice lasts until the page closes
    }
  };

  const title = blocked ? t(`voice.blocked.${block}`) : state === "recording" ? t("voice.stopRecording") : t("voice.record");
  const nearEnd = state === "recording" && seconds >= maxSeconds - WARN_BEFORE_END_S;
  const languageTitle = t("voice.recordLanguage", { lang: t(`voice.lang.${language}`) });
  return (
    <span className="mic">
      <button
        type="button"
        className="icon-btn mic__lang mono"
        aria-label={languageTitle}
        title={languageTitle}
        disabled={(disabled || state !== "idle") && !clientData}
        aria-disabled={clientData || undefined}
        onClick={clientData ? explain : nextLanguage}
        data-testid="mic-language"
      >
        {language === "auto" ? t("voice.auto") : language.toUpperCase()}
      </button>
      <button
        type="button"
        className={`icon-btn mic__button mic__button--${state}`}
        aria-label={title}
        title={title}
        aria-pressed={state === "recording"}
        disabled={disabled && !clientData}
        aria-disabled={clientData || undefined}
        onPointerDown={onPointerDown}
        onPointerUp={onPointerUp}
        onClick={onClick}
        data-testid="mic-button"
      >
        {state === "transcribing" ? "…" : "🎙︎"}
      </button>
      {state === "recording" && (
        <span className={`mic__timer mono${nearEnd ? " mic__timer--warn" : ""}`} role="status">
          ● {seconds}s{nearEnd ? ` · ${t("voice.nearEnd", { s: maxSeconds - seconds })}` : ""}
        </span>
      )}
      {state === "transcribing" && <span className="mic__timer small muted" role="status">{t("voice.transcribing")}</span>}
      {error && <span className="mic__error small" role="alert">{error}</span>}
    </span>
  );
}
