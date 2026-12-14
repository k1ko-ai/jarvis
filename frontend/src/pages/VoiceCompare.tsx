/**
 * Settings → Голос → «Сравнить сервисы» (Phase 3V-2, D-30): one phrase goes to every recogniser that is
 * set up, the answers appear side by side, and the owner marks the best. «Применить» makes the engine
 * with the most marks the main one for that language; the others stay as fallbacks. The recording
 * lives only in memory, like any other phrase.
 */
import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import {
  compareEngines, ENGINES, resetVotes, saveVoiceSettings, voteEngine, withFirst,
  type CompareResult, type VoiceEngine, type VoiceLanguage, type VoiceSettings,
} from "../api/voice";
import { ApiError } from "../api/client";
import { useErrorText, useToast } from "../components/Toasts";
import { MicrophoneError, Recorder } from "../voice/recorder";

const LANGS: VoiceLanguage[] = ["ru", "uz", "en"];

/** The engine with the most marks, or null when nobody has a mark yet. Ties keep the current order. */
export function winner(votes: Record<VoiceEngine, number>, order: VoiceEngine[]): VoiceEngine | null {
  let best: VoiceEngine | null = null;
  for (const engine of order) if (votes[engine] > 0 && (best === null || votes[engine] > votes[best])) best = engine;
  return best;
}

interface Props { settings: VoiceSettings; onChanged(): Promise<unknown>; recorderFactory?: () => Recorder }

export function VoiceCompare({ settings, onChanged, recorderFactory }: Props) {
  const { t } = useTranslation();
  const errorText = useErrorText();
  const toast = useToast();
  const [language, setLanguage] = useState<VoiceLanguage>("ru");
  const [state, setState] = useState<"idle" | "recording" | "working">("idle");
  const [results, setResults] = useState<CompareResult[] | null>(null);
  const [voted, setVoted] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const recorder = useRef<Recorder | null>(null);
  useEffect(() => () => recorder.current?.cancel(), []);

  const ready = ENGINES.filter((e) => settings.engines_ready[e]);

  const record = async () => {
    setError(null);
    if (state === "idle") {
      const next = recorderFactory ? recorderFactory() : new Recorder();
      try {
        await next.start();
      } catch (e) {
        setError(t(`voice.errors.${e instanceof MicrophoneError ? e.code : "mic_unavailable"}`));
        return;
      }
      recorder.current = next;
      setResults(null);
      setVoted(false);
      setState("recording");
      return;
    }
    if (state !== "recording") return;
    const wav = recorder.current?.stop() ?? null;
    recorder.current = null;
    if (!wav) {
      setState("idle");
      return;
    }
    setState("working");
    try {
      setResults(await compareEngines(wav, language));
      await onChanged();
    } catch (e) {
      setError(errorText(e));
    } finally {
      setState("idle");
    }
  };

  const vote = async (engine: VoiceEngine) => {
    try {
      await voteEngine(language, engine);
      setVoted(true);
      await onChanged();
    } catch (e) {
      setError(errorText(e));
    }
  };

  const apply = async () => {
    const engines = { ...settings.engines };
    for (const lang of LANGS) {
      const best = winner(settings.votes[lang], settings.engines[lang]);
      if (best) engines[lang] = withFirst(best);
    }
    try {
      await saveVoiceSettings({ engines });
      await onChanged();
      toast.show(t("app.saved"), "ok");
    } catch (e) {
      setError(errorText(e));
    }
  };

  const reset = async () => {
    try {
      await resetVotes();
      await onChanged();
    } catch (e) {
      setError(errorText(e));
    }
  };

  const anyVotes = LANGS.some((lang) => ENGINES.some((e) => settings.votes[lang][e] > 0));
  return (
    <section className="stack" aria-labelledby="voice-compare-title" data-testid="voice-compare">
      <h3 id="voice-compare-title" className="small">{t("voice.compare.title")}</h3>
      <p className="small muted">{t("voice.compare.intro", { count: ready.length })}</p>
      <div className="row">
        <select value={language} disabled={state !== "idle"} onChange={(e) => setLanguage(e.target.value as VoiceLanguage)} aria-label={t("voice.compare.language")} data-testid="voice-compare-language">
          {LANGS.map((lang) => <option key={lang} value={lang}>{t(`voice.lang.${lang}`)}</option>)}
        </select>
        <button type="button" className={`btn${state === "recording" ? " btn--danger" : ""}`} disabled={ready.length === 0 || state === "working"} onClick={() => void record()} data-testid="voice-compare-record">
          {state === "recording" ? t("voice.compare.stop") : state === "working" ? t("voice.transcribing") : t("voice.compare.record")}
        </button>
      </div>
      {error && <p className="warn" role="alert">{error}</p>}
      {results && (
        <ul className="stack" data-testid="voice-compare-results">
          {results.map((r) => (
            <li key={r.engine} className="panel" data-testid={`voice-compare-${r.engine}`}>
              <strong>{t(`voice.engine.${r.engine}`)}</strong> <span className="small muted mono">{r.latency_ms} ms</span>
              <p>
                {r.ok
                  ? r.text || <span className="muted">{t("voice.compare.nothing")}</span>
                  : <span className="warn">{errorText(new ApiError(0, r.error?.code ?? "internal_error", r.error?.message ?? ""))}</span>}
              </p>
              {r.ok && !voted && (
                <button type="button" className="btn btn--small" onClick={() => void vote(r.engine)} data-testid={`voice-vote-${r.engine}`}>
                  {t("voice.compare.best")}
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
      {voted && <p className="small ok" role="status">{t("voice.compare.voted")}</p>}
      <table className="small" data-testid="voice-compare-votes">
        <thead>
          <tr><th>{t("voice.compare.votes")}</th>{ENGINES.map((e) => <th key={e}>{t(`voice.engine.${e}`)}</th>)}</tr>
        </thead>
        <tbody>
          {LANGS.map((lang) => (
            <tr key={lang}>
              <td>{lang.toUpperCase()}</td>
              {ENGINES.map((e) => <td key={e} className="mono">{settings.votes[lang][e]}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
      <div className="row">
        <button type="button" className="btn btn--primary" disabled={!anyVotes} onClick={() => void apply()} data-testid="voice-compare-apply">{t("voice.compare.apply")}</button>
        <button type="button" className="btn btn--ghost" disabled={!anyVotes} onClick={() => void reset()}>{t("voice.compare.reset")}</button>
      </div>
    </section>
  );
}
