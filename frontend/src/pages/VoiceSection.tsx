/** Settings → Голос (Phase 3V): Azure key (write-only), region, voices, hint words (F-11), monthly limit, connection test. */
import { useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import {
  deleteVoiceKey, previewVoice, saveVoiceKey, saveVoiceSettings, testVoice, useVoiceSettings,
  type VoiceLanguage, type VoiceSettings, type VoiceTestResult,
} from "../api/voice";
import { ApiError } from "../api/client";
import { useErrorText, useToast } from "../components/Toasts";
import { player } from "../voice/player";

const LANGS: VoiceLanguage[] = ["ru", "uz", "en"];
const VOICE_CHOICES: Record<VoiceLanguage, string[]> = {
  ru: ["ru-RU-DmitryNeural", "ru-RU-SvetlanaNeural", "ru-RU-DariyaNeural"],
  uz: ["uz-UZ-SardorNeural", "uz-UZ-MadinaNeural"],
  en: ["en-US-GuyNeural", "en-US-JennyNeural", "en-US-AriaNeural"],
};

type Form = Pick<VoiceSettings, "region" | "voices" | "monthly_limit_usd" | "price_stt_per_hour_usd" | "price_tts_per_million_chars_usd" | "phrases">;

function pickForm(data: VoiceSettings): Form {
  const { region, voices, monthly_limit_usd, price_stt_per_hour_usd, price_tts_per_million_chars_usd, phrases } = data;
  return { region, voices, monthly_limit_usd, price_stt_per_hour_usd, price_tts_per_million_chars_usd, phrases };
}

export function VoiceSection() {
  const { t } = useTranslation();
  const errorText = useErrorText();
  const toast = useToast();
  const queryClient = useQueryClient();
  const settings = useVoiceSettings();
  // The form shows the saved settings until the owner edits a field.
  const [draft, setForm] = useState<Form | null>(null);
  const [key, setKey] = useState("");
  const [busy, setBusy] = useState(false);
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

  const saveKey = (event: FormEvent) => {
    event.preventDefault();
    void run(async () => {
      await saveVoiceKey(key.trim());
      setKey("");
      setTest(null);
    }, t("voice.keySaved"));
  };
  const save = (event: FormEvent) => {
    event.preventDefault();
    if (form) void run(() => saveVoiceSettings(form), t("app.saved"));
  };
  const check = () => void run(async () => setTest(await testVoice()));
  const listen = (lang: VoiceLanguage) =>
    void run(async () => player.play(`preview-${lang}`, await previewVoice(lang, form!.voices[lang])));

  const data = settings.data;
  if (!data || !form) return <section className="panel"><p className="muted">{t("app.loading")}</p></section>;
  const usage = data.usage;
  return (
    <section className="panel" aria-labelledby="voice-title" data-testid="voice-section">
      <h2 id="voice-title">{t("voice.title")}</h2>
      <p className="small muted">{t("voice.intro")}</p>

      <form className="row" onSubmit={saveKey}>
        <label className="field">
          <span>{t("voice.key")} · {data.key_set ? t("voice.keySet") : t("voice.keyMissing")}</span>
          <input type="password" autoComplete="off" value={key} onChange={(e) => setKey(e.target.value)} placeholder={t("voice.keyPlaceholder")} data-testid="voice-key" />
        </label>
        <button type="submit" className="btn" disabled={busy || key.trim().length < 8}>{t("app.save")}</button>
        {data.key_set && (
          <button type="button" className="btn btn--ghost" disabled={busy} onClick={() => void run(deleteVoiceKey)}>{t("app.delete")}</button>
        )}
      </form>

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
        <label className="field">
          <span>{t("voice.limit")}</span>
          <input type="number" min={0} max={1000} step={0.5} value={form.monthly_limit_usd} onChange={(e) => setForm({ ...form, monthly_limit_usd: Number(e.target.value) })} />
        </label>
        <details>
          <summary className="small">{t("voice.prices")}</summary>
          <label className="field">
            <span>{t("voice.priceStt")}</span>
            <input type="number" min={0} max={1000} step={0.01} value={form.price_stt_per_hour_usd} onChange={(e) => setForm({ ...form, price_stt_per_hour_usd: Number(e.target.value) })} />
          </label>
          <label className="field">
            <span>{t("voice.priceTts")}</span>
            <input type="number" min={0} max={1000} step={0.5} value={form.price_tts_per_million_chars_usd} onChange={(e) => setForm({ ...form, price_tts_per_million_chars_usd: Number(e.target.value) })} />
          </label>
        </details>
        <div className="row">
          <button type="submit" className="btn btn--primary" disabled={busy}>{t("app.save")}</button>
          <button type="button" className="btn" disabled={busy || !data.key_set} onClick={check} data-testid="voice-test">{t("voice.test")}</button>
        </div>
      </form>

      {test && (
        <p className={test.ok ? "ok" : "warn"} role="status" data-testid="voice-test-result">
          {test.ok
            ? t("voice.testOk", { voices: test.voices ?? 0, ms: test.latency_ms })
            : t("voice.testFailed", { step: t(`voice.step.${test.step ?? "voices"}`), reason: test.error ? errorText(new ApiError(0, test.error.code, test.error.message)) : "" })}
        </p>
      )}
      {error && <p className="warn" role="alert">{error}</p>}

      <p className="small muted" data-testid="voice-usage">
        {t("voice.usage", {
          month: usage.month,
          minutes: Math.round(usage.stt_seconds / 6) / 10,
          chars: usage.tts_chars,
          cost: usage.cost_usd.toFixed(2),
          limit: usage.limit_usd.toFixed(2),
        })}
      </p>
    </section>
  );
}
