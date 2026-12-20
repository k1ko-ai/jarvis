/** Settings → Разговор (Phase 3V-3, D-32): model, voice, monthly limit and memory search. */
import { useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { saveTalkSettings, useTalkSettings, type TalkModel, type TalkSettingsUpdate } from "../api/talk";
import { MoneyInput } from "../components/MoneyInput";
import { useErrorText, useToast } from "../components/Toasts";

export function TalkSection() {
  const { t } = useTranslation();
  const settings = useTalkSettings();
  const queryClient = useQueryClient();
  const toast = useToast();
  const errorText = useErrorText();
  const [draft, setDraft] = useState<TalkSettingsUpdate | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [badLimit, setBadLimit] = useState(false);

  const data = settings.data;
  if (!data) return <section className="panel"><p className="muted">{t("app.loading")}</p></section>;
  const form = { model: data.model, voice: data.voice, monthly_limit_usd: data.monthly_limit_usd, memory: data.memory, wake_word: data.wake_word, ...draft };

  const save = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await saveTalkSettings(form);
      setDraft(null);
      await queryClient.invalidateQueries({ queryKey: ["talk-settings"] });
      toast.show(t("app.saved"), "ok");
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  const usage = data.usage;
  return (
    <section className="panel" aria-labelledby="talk-title" data-testid="talk-section">
      <h2 id="talk-title">{t("talk.settings.title")}</h2>
      <p className="small muted">{t("talk.settings.intro")}</p>
      <p className={`small ${data.ready ? "muted" : "warn"}`} data-testid="talk-ready">
        {t("talk.settings.ready", { state: data.ready ? t("voice.keySet") : t("voice.keyMissing") })}
      </p>
      <form className="stack" onSubmit={(e) => void save(e)}>
        <label className="field">
          <span>{t("talk.settings.model")}</span>
          <select value={form.model} onChange={(e) => setDraft({ ...draft, model: e.target.value as TalkModel })} data-testid="talk-model">
            {data.models.map((model) => <option key={model} value={model}>{t(`talk.settings.models.${model.replace(/\./g, "_")}`)}</option>)}
          </select>
        </label>
        <label className="field">
          <span>{t("talk.settings.voice")}</span>
          <select value={form.voice} onChange={(e) => setDraft({ ...draft, voice: e.target.value })} data-testid="talk-voice">
            {data.voices.map((voice) => <option key={voice} value={voice}>{voice}</option>)}
          </select>
        </label>
        <label className="field">
          <span>{t("talk.settings.limit")}</span>
          <MoneyInput value={form.monthly_limit_usd} max={500} onChange={(v) => setDraft({ ...draft, monthly_limit_usd: v })} onInvalid={setBadLimit} testId="talk-limit" />
        </label>
        <label className="row">
          <input type="checkbox" checked={form.memory} onChange={(e) => setDraft({ ...draft, memory: e.target.checked })} data-testid="talk-memory" />
          <span>{t("talk.settings.memory")}</span>
        </label>
        {form.memory && <p className="small warn" role="note" data-testid="talk-memory-warning">{t("talk.settings.memoryWarn")}</p>}
        <label className="row">
          <input type="checkbox" checked={form.wake_word} onChange={(e) => setDraft({ ...draft, wake_word: e.target.checked })} data-testid="talk-wake-word" />
          <span>{t("talk.settings.wakeWord")}</span>
        </label>
        <p className="small muted">{t("talk.settings.wakeWordHint")}</p>
        <div className="row">
          <button type="submit" className="btn btn--primary" disabled={busy || !draft || badLimit}>{t("app.save")}</button>
        </div>
      </form>
      {error && <p className="warn" role="alert">{error}</p>}
      <p className="small muted" data-testid="talk-usage">
        {t("talk.settings.usage", { month: usage.month, minutes: (usage.seconds / 60).toFixed(1), cost: usage.cost_usd.toFixed(2), limit: usage.limit_usd.toFixed(2) })}
      </p>
    </section>
  );
}
