/**
 * Settings → Голос (Phase 3V): Azure key (write-only), region, voices, hint words (F-11), monthly limit,
 * connection test. Phase 3V-2 (D-30): the ElevenLabs key, the main recogniser per language, Claude's
 * correction, the dictionary, a test per engine and the one-off comparison.
 */
import { useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import {
  deleteVoiceKey, ENGINES, previewVoice, withFirst, saveVoiceKey, saveVoiceSettings, testVoice, useVoiceSettings,
  type KeyEngine, type VoiceEngine, type VoiceLanguage, type VoiceSettings, type VoiceTestResult,
} from "../api/voice";
import { VoiceCompare } from "./VoiceCompare";
import { VoiceTtsCompare } from "./VoiceTtsCompare";
import { ApiError } from "../api/client";
import { MoneyInput } from "../components/MoneyInput";
import { useErrorText, useToast } from "../components/Toasts";
import { player } from "../voice/player";

const LANGS: VoiceLanguage[] = ["ru", "uz", "en"];
const VOICE_CHOICES: Record<VoiceLanguage, string[]> = {
  ru: ["ru-RU-DmitryNeural", "ru-RU-SvetlanaNeural", "ru-RU-DariyaNeural"],
  uz: ["uz-UZ-SardorNeural", "uz-UZ-MadinaNeural"],
  en: ["en-US-GuyNeural", "en-US-JennyNeural", "en-US-AriaNeural"],
};

type Form = Pick<
  VoiceSettings,
  | "region" | "voices" | "monthly_limit_usd" | "price_stt_per_hour_usd" | "price_tts_per_million_chars_usd" | "phrases"
  | "engines" | "correct" | "price_openai_per_hour_usd" | "price_elevenlabs_per_hour_usd"
>;

function pickForm(data: VoiceSettings): Form {
  const {
    region, voices, monthly_limit_usd, price_stt_per_hour_usd, price_tts_per_million_chars_usd, phrases,
    engines, correct, price_openai_per_hour_usd, price_elevenlabs_per_hour_usd,
  } = data;
  return {
    region, voices, monthly_limit_usd, price_stt_per_hour_usd, price_tts_per_million_chars_usd, phrases,
    engines, correct, price_openai_per_hour_usd, price_elevenlabs_per_hour_usd,
  };
}

function KeyForm({ engine, isSet, busy, onSave, onDelete }: {
  engine: KeyEngine; isSet: boolean; busy: boolean; onSave(value: string): Promise<void>; onDelete(): void;
}) {
  const { t } = useTranslation();
  const [value, setValue] = useState("");
  const submit = (event: FormEvent) => {
    event.preventDefault();
    void onSave(value.trim()).then(() => setValue(""));
  };
  return (
    <form className="row" onSubmit={submit}>
      <label className="field">
        <span>{t(`voice.keyOf.${engine}`)} · {isSet ? t("voice.keySet") : t("voice.keyMissing")}</span>
        <input type="password" autoComplete="off" value={value} onChange={(e) => setValue(e.target.value)} placeholder={t(`voice.keyPlaceholderOf.${engine}`)} data-testid={engine === "azure" ? "voice-key" : `voice-key-${engine}`} />
      </label>
      <button type="submit" className="btn" disabled={busy || value.trim().length < 8}>{t("app.save")}</button>
      {isSet && <button type="button" className="btn btn--ghost" disabled={busy} onClick={onDelete}>{t("app.delete")}</button>}
    </form>
  );
}

export function VoiceSection() {
  const { t } = useTranslation();
  const errorText = useErrorText();
  const toast = useToast();
  const queryClient = useQueryClient();
  const settings = useVoiceSettings();
  // The form shows the saved settings until the owner edits a field.
  const [draft, setForm] = useState<Form | null>(null);
  const [busy, setBusy] = useState(false);
  const [bad, setBad] = useState<Record<string, boolean>>({}); // amounts that are not numbers (F-30)
  const [error, setError] = useState<string | null>(null);
  const [test, setTest] = useState<VoiceTestResult | null>(null);

  const form = draft ?? (settings.data ? pickForm(settings.data) : null);

  const refresh = () => queryClient.invalidateQueries({ queryKey: ["voice-settings"] });
  const run = async (action: () => Promise<unknown>, done?: string) => {
    setBusy(true);
    setError(null);
    try {
      await action();
      await refresh();
      if (done) toast.show(done, "ok");
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  const saveKey = (engine: KeyEngine) => (value: string) =>
    run(async () => {
      await saveVoiceKey(value, engine);
      setTest(null);
    }, t("voice.keySaved"));
  const save = (event: FormEvent) => {
    event.preventDefault();
    if (form) void run(() => saveVoiceSettings(form), t("app.saved"));
  };
  const check = (engine: VoiceEngine) => void run(async () => setTest(await testVoice(engine)));
  /** F-18: «ElevenLabs не принял ключ», «на счёте OpenAI нет денег» — never another service's name. */
  const testReason = (engine: VoiceEngine, failure: { code: string; message: string }) => {
    const code = engine === "azure" && failure.code === "voice_auth" ? "voice_auth_azure" : failure.code;
    return t(`voice.testError.${code}`, {
      service: t(`voice.engine.${engine}`),
      defaultValue: errorText(new ApiError(0, failure.code, failure.message)),
    });
  };
  /** «Убрать» undoes «Да»: the pair goes, and so does the hint word it added, unless another pair uses it. */
  const dropPair = (lang: VoiceLanguage, index: number) => {
    const gone = data!.dictionary[lang][index];
    const rest = data!.dictionary[lang].filter((_, i) => i !== index);
    const keep = (word: string) => word !== gone.right || rest.some((pair) => pair.right === gone.right);
    if (draft) setForm({ ...draft, phrases: { ...draft.phrases, [lang]: draft.phrases[lang].filter(keep) } });
    void run(() => saveVoiceSettings({
      dictionary: { ...data!.dictionary, [lang]: rest },
      phrases: { ...data!.phrases, [lang]: data!.phrases[lang].filter(keep) },
    }));
  };
  const listen = (lang: VoiceLanguage) =>
    void run(async () => player.play(`preview-${lang}`, await previewVoice(lang, form!.voices[lang])));

  const data = settings.data;
  if (!data || !form) return <section className="panel"><p className="muted">{t("app.loading")}</p></section>;
  const usage = data.usage;
  return (
    <section className="panel" aria-labelledby="voice-title" data-testid="voice-section">
      <h2 id="voice-title">{t("voice.title")}</h2>
      <p className="small muted">{t("voice.intro")}</p>

      <KeyForm engine="azure" isSet={data.engines_ready.azure} busy={busy} onSave={saveKey("azure")} onDelete={() => void run(() => deleteVoiceKey("azure"))} />
      <KeyForm engine="elevenlabs" isSet={data.engines_ready.elevenlabs} busy={busy} onSave={saveKey("elevenlabs")} onDelete={() => void run(() => deleteVoiceKey("elevenlabs"))} />
      <p className="small muted" data-testid="voice-openai-key">
        {t("voice.openaiKey", { state: data.engines_ready.openai ? t("voice.keySet") : t("voice.keyMissing") })}
      </p>

      <form className="stack" onSubmit={save}>
        <label className="field">
          <span>{t("voice.region")}</span>
          <input value={form.region} onChange={(e) => setForm({ ...form, region: e.target.value.trim() })} pattern="[a-z0-9]{2,30}" required />
        </label>
        {LANGS.map((lang) => (
          <label className="field" key={lang}>
            <span>{t("voice.voiceFor", { lang: t(`voice.lang.${lang}`) })}</span>
            <span className="row">
              <select value={form.voices[lang]} onChange={(e) => setForm({ ...form, voices: { ...form.voices, [lang]: e.target.value } })}>
                {Array.from(new Set([form.voices[lang], ...VOICE_CHOICES[lang]])).map((v) => <option key={v} value={v}>{v}</option>)}
              </select>
              <button type="button" className="btn" disabled={busy || !data.key_set} onClick={() => listen(lang)} data-testid={`voice-preview-${lang}`}>
                {t("voice.listen")}
              </button>
            </span>
          </label>
        ))}
        {LANGS.map((lang) => (
          <label className="field" key={`phrases-${lang}`}>
            <span>{t("voice.phrases", { lang: t(`voice.lang.${lang}`) })}</span>
            <textarea rows={3} value={form.phrases[lang].join("\n")} onChange={(e) => setForm({ ...form, phrases: { ...form.phrases, [lang]: e.target.value.split("\n") } })} data-testid={`voice-phrases-${lang}`} />
          </label>
        ))}
        <fieldset className="stack" data-testid="voice-engines">
          <legend className="small">{t("voice.engines")}</legend>
          {LANGS.map((lang) => (
            <label className="field" key={`engine-${lang}`}>
              <span>{t("voice.engineFor", { lang: t(`voice.lang.${lang}`) })}</span>
              <select value={form.engines[lang][0]} onChange={(e) => setForm({ ...form, engines: { ...form.engines, [lang]: withFirst(e.target.value as VoiceEngine) } })} data-testid={`voice-engine-${lang}`}>
                {ENGINES.map((engine) => (
                  <option key={engine} value={engine}>
                    {t(`voice.engine.${engine}`)}{data.engines_ready[engine] ? "" : ` · ${t("voice.keyMissing")}`}
                  </option>
                ))}
              </select>
            </label>
          ))}
          <p className="small muted">{t("voice.enginesHint")}</p>
        </fieldset>
        <label className="row">
          <input type="checkbox" checked={form.correct} onChange={(e) => setForm({ ...form, correct: e.target.checked })} data-testid="voice-correct" />
          <span>{t("voice.correct")}</span>
        </label>
        <label className="field">
          <span>{t("voice.limit")}</span>
          <MoneyInput value={form.monthly_limit_usd} max={1000} onChange={(v) => setForm({ ...form, monthly_limit_usd: v })} onInvalid={(no) => setBad((was) => ({ ...was, monthly_limit_usd: no }))} testId="voice-monthly-limit-usd" />
        </label>
        <details>
          <summary className="small">{t("voice.prices")}</summary>
          <label className="field">
            <span>{t("voice.priceStt")}</span>
            <MoneyInput value={form.price_stt_per_hour_usd} max={1000} onChange={(v) => setForm({ ...form, price_stt_per_hour_usd: v })} onInvalid={(no) => setBad((was) => ({ ...was, price_stt_per_hour_usd: no }))} testId="voice-price-stt-per-hour-usd" />
          </label>
          <label className="field">
            <span>{t("voice.priceTts")}</span>
            <MoneyInput value={form.price_tts_per_million_chars_usd} max={1000} onChange={(v) => setForm({ ...form, price_tts_per_million_chars_usd: v })} onInvalid={(no) => setBad((was) => ({ ...was, price_tts_per_million_chars_usd: no }))} testId="voice-price-tts-per-million-chars-usd" />
          </label>
          <label className="field">
            <span>{t("voice.priceOpenai")}</span>
            <MoneyInput value={form.price_openai_per_hour_usd} max={1000} onChange={(v) => setForm({ ...form, price_openai_per_hour_usd: v })} onInvalid={(no) => setBad((was) => ({ ...was, price_openai_per_hour_usd: no }))} testId="voice-price-openai-per-hour-usd" />
          </label>
          <label className="field">
            <span>{t("voice.priceElevenlabs")}</span>
            <MoneyInput value={form.price_elevenlabs_per_hour_usd} max={1000} onChange={(v) => setForm({ ...form, price_elevenlabs_per_hour_usd: v })} onInvalid={(no) => setBad((was) => ({ ...was, price_elevenlabs_per_hour_usd: no }))} testId="voice-price-elevenlabs-per-hour-usd" />
          </label>
        </details>
        <div className="row">
          <button type="submit" className="btn btn--primary" disabled={busy || Object.values(bad).some(Boolean)}>{t("app.save")}</button>
        </div>
      </form>

      <div className="row" data-testid="voice-tests">
        {ENGINES.map((engine) => (
          <button key={engine} type="button" className="btn" disabled={busy || !data.engines_ready[engine]} onClick={() => check(engine)} data-testid={engine === "azure" ? "voice-test" : `voice-test-${engine}`}>
            {t("voice.testOf", { engine: t(`voice.engine.${engine}`) })}
          </button>
        ))}
      </div>

      {test && (
        <p className={test.ok ? "ok" : "warn"} role="status" data-testid="voice-test-result">
          {t(`voice.engine.${test.engine ?? "azure"}`)}:{" "}
          {test.ok
            ? test.voices != null
              ? t("voice.testOk", { voices: test.voices, ms: test.latency_ms })
              : t("voice.testOkStt", { ms: test.latency_ms })
            : t("voice.testFailed", { step: t(`voice.step.${test.step ?? "voices"}`), reason: test.error ? testReason(test.engine ?? "azure", test.error) : "" })}
        </p>
      )}
      {error && <p className="warn" role="alert">{error}</p>}

      <section className="stack" data-testid="voice-dictionary">
        <h3 className="small">{t("voice.dictionary.title")}</h3>
        {LANGS.every((lang) => data.dictionary[lang].length === 0) && <p className="small muted">{t("voice.dictionary.empty")}</p>}
        {LANGS.filter((lang) => data.dictionary[lang].length > 0).map((lang) => (
          <ul key={`dict-${lang}`} className="composer__files">
            {data.dictionary[lang].map((pair, index) => (
              <li key={`${pair.wrong}-${index}`} className="chip">
                <span className="mono">{lang.toUpperCase()}</span> {pair.wrong} → {pair.right}
                <button type="button" className="icon-btn" disabled={busy} aria-label={t("voice.dictionary.remove", { wrong: pair.wrong })} onClick={() => dropPair(lang, index)}>×</button>
              </li>
            ))}
          </ul>
        ))}
      </section>

      <VoiceCompare settings={data} onChanged={refresh} />
      <VoiceTtsCompare />

      <p className="small muted" data-testid="voice-usage">
        {t("voice.usage", {
          month: usage.month,
          minutes: Math.round(ENGINES.reduce((sum, e) => sum + usage.engine_seconds[e], 0) / 6) / 10,
          chars: usage.tts_chars,
          cost: usage.cost_usd.toFixed(2),
          limit: usage.limit_usd.toFixed(2),
        })}
        <br />
        {t("voice.usageEngines", {
          azure: Math.round(usage.engine_seconds.azure / 6) / 10,
          openai: Math.round(usage.engine_seconds.openai / 6) / 10,
          elevenlabs: Math.round(usage.engine_seconds.elevenlabs / 6) / 10,
          correction: usage.correction_usd.toFixed(2),
        })}
      </p>
    </section>
  );
}
