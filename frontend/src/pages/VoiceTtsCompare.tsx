/**
 * Settings → Голос → «Сравнить голоса» (UZ-1, D-76): 8 made-up Uzbek phrases in Latin and Cyrillic,
 * each read by every Uzbek voice under a number («Голос 1», «Голос 2» …). The owner marks 1–5 «звучит
 * как живой узбек» and notes the mistakes; «Показать, какой голос какой» opens the names and averages.
 * The audio plays in the browser only and is never saved.
 */
import { useState } from "react";
import { useTranslation } from "react-i18next";
import {
  getTtsCompare, markTts, playTts, revealTts, ttsMarkKey, type TtsCompare, type TtsMark, type TtsPhrase,
} from "../api/voice";
import { useErrorText } from "../components/Toasts";
import { player } from "../voice/player";

function VoiceRow({ phrase, n, mark, busy, onPlay, onMark }: {
  phrase: TtsPhrase; n: number; mark?: TtsMark; busy: boolean; onPlay(): void; onMark(m: TtsMark): void;
}) {
  const { t } = useTranslation();
  const [note, setNote] = useState(mark?.note ?? "");
  const score = mark?.score ?? null;
  const id = `tts-${phrase.phrase}-${phrase.script}-${n}`;
  return (
    <li className="row tts-row" data-testid={id}>
      <button type="button" className="btn btn--ghost" disabled={busy} onClick={onPlay}>▶ {t("voice.tts.voice", { n })}</button>
      <label className="field field--row">
        <span className="small">{t("voice.tts.score")}</span>
        <select value={score ?? ""} data-testid={`${id}-score`} onChange={(e) => onMark({ score: e.target.value ? Number(e.target.value) : null, note })}>
          <option value="">—</option>
          {[1, 2, 3, 4, 5].map((v) => <option key={v} value={v}>{v}</option>)}
        </select>
      </label>
      <input
        className="tts-note" maxLength={300} placeholder={t("voice.tts.note")} aria-label={t("voice.tts.note")} value={note}
        data-testid={`${id}-note`} onChange={(e) => setNote(e.target.value)}
        onBlur={() => { if (note !== (mark?.note ?? "")) onMark({ score, note }); }}
      />
    </li>
  );
}

export function VoiceTtsCompare() {
  const { t } = useTranslation();
  const errorText = useErrorText();
  const [data, setData] = useState<TtsCompare | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const run = async (work: () => Promise<void>) => {
    setBusy(true);
    setError(null);
    try {
      await work();
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  };
  const open = (event: React.SyntheticEvent<HTMLDetailsElement>) => {
    if (event.currentTarget.open && !data) void run(async () => setData(await getTtsCompare()));
  };

  return (
    <details className="stack" data-testid="voice-tts-compare" onToggle={open}>
      <summary><h3 className="small inline">{t("voice.tts.title")}</h3></summary>
      <p className="small muted">{t("voice.tts.hint")}</p>
      {error && <p className="form-error" role="alert">{error}</p>}
      {data?.phrases.map((p) => (
        <section key={`${p.phrase}-${p.script}`} className="stack">
          <p><strong>{p.phrase}. {t(`voice.tts.${p.script}`)}</strong> {p.text}</p>
          <ul className="list">
            {p.voices.map((n) => (
              <VoiceRow
                key={n} phrase={p} n={n} mark={data.marks[ttsMarkKey(p, n)]} busy={busy}
                onPlay={() => void run(async () => player.play(`tts-${p.phrase}-${n}`, await playTts(p.phrase, n)))}
                onMark={(m) => void run(async () => setData(await markTts(p, n, m)))}
              />
            ))}
          </ul>
        </section>
      ))}
      {data && !data.revealed && (
        <button type="button" className="btn" disabled={busy} data-testid="voice-tts-reveal" onClick={() => void run(async () => setData(await revealTts()))}>
          {t("voice.tts.reveal")}
        </button>
      )}
      {data?.voices && (
        <ul className="list" data-testid="voice-tts-revealed">
          {data.voices.map((v) => (
            <li key={v.n}>{t("voice.tts.voice", { n: v.n })} — {v.label}: {v.average ?? "—"}</li>
          ))}
        </ul>
      )}
    </details>
  );
}
