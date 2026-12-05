import { useState, type FormEvent, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { useErrorText } from "../components/Toasts";
import { useAuth } from "./AuthProvider";

const PIN_RE = /^\d{4,12}$/;

function Frame({ title, text, children }: { title: string; text?: string; children?: ReactNode }) {
  return (
    <main className="auth">
      <section className="auth__card" aria-labelledby="auth-title">
        <p className="eyebrow">JARVIS 2.0</p>
        <h1 id="auth-title">{title}</h1>
        {text && <p className="muted">{text}</p>}
        {children}
      </section>
    </main>
  );
}

function PinInput({ label, value, onChange, autoFocus }: { label: string; value: string; onChange(v: string): void; autoFocus?: boolean }) {
  return (
    <label className="field">
      <span>{label}</span>
      <input
        type="password"
        inputMode="numeric"
        autoComplete="off"
        pattern="[0-9]*"
        maxLength={12}
        value={value}
        autoFocus={autoFocus}
        onChange={(event) => onChange(event.target.value.replace(/\D/g, ""))}
        className="pin-input"
      />
    </label>
  );
}

function PinForm({ submitLabel, onSubmit }: { submitLabel: string; onSubmit(pin: string): Promise<void> }) {
  const { t } = useTranslation();
  const errorText = useErrorText();
  const [pin, setPin] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await onSubmit(pin);
    } catch (e) {
      setError(errorText(e));
      setPin("");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="stack">
      <PinInput label={t("auth.pin")} value={pin} onChange={setPin} autoFocus />
      {error && <p className="form-error" role="alert">{error}</p>}
      <button type="submit" className="btn btn--primary" disabled={busy || pin.length < 4}>{submitLabel}</button>
    </form>
  );
}

export function PinSetupScreen() {
  const { t } = useTranslation();
  const { setPin } = useAuth();
  const errorText = useErrorText();
  const [pin, setPinValue] = useState("");
  const [repeat, setRepeat] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!PIN_RE.test(pin)) return setError(t("auth.pinFormat"));
    if (pin !== repeat) return setError(t("auth.pinMismatch"));
    setBusy(true);
    try {
      await setPin(pin);
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Frame title={t("auth.pinSetupTitle")} text={t("auth.pinSetupText")}>
      <form onSubmit={submit} className="stack">
        <PinInput label={t("auth.pin")} value={pin} onChange={setPinValue} autoFocus />
        <PinInput label={t("auth.pinRepeat")} value={repeat} onChange={setRepeat} />
        {error && <p className="form-error" role="alert">{error}</p>}
        <button type="submit" className="btn btn--primary" disabled={busy}>{t("auth.setPin")}</button>
      </form>
    </Frame>
  );
}

export function PinLoginScreen() {
  const { t } = useTranslation();
  const { signIn } = useAuth();
  return (
    <Frame title={t("auth.pinLoginTitle")}>
      <PinForm submitLabel={t("auth.signIn")} onSubmit={signIn} />
    </Frame>
  );
}

export function LockScreen() {
  const { t } = useTranslation();
  const { unlock } = useAuth();
  return (
    <Frame title={t("auth.lockedTitle")}>
      <PinForm submitLabel={t("auth.unlock")} onSubmit={unlock} />
    </Frame>
  );
}

export function UnpairedScreen({ reason }: { reason: "new" | "revoked" | "invalid_link" }) {
  const { t } = useTranslation();
  const text = reason === "new" ? t("auth.welcomeText") : reason === "revoked" ? t("auth.revoked") : t("errors.invalid_launch_code");
  return <Frame title={t("auth.welcomeTitle")} text={text} />;
}

export function ConnectingScreen({ offline, onRetry }: { offline: boolean; onRetry(): void }) {
  const { t } = useTranslation();
  return (
    <Frame title={offline ? t("app.backendDown") : t("auth.connecting")}>
      {offline && <button type="button" className="btn btn--primary" onClick={onRetry}>{t("app.retry")}</button>}
    </Frame>
  );
}
