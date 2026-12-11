import { useState, type FormEvent, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { useErrorText } from "../components/Toasts";
import { pairingCodeFrom } from "../lib/ios";
import { useAuth } from "./AuthProvider";

const PIN_RE = /^\d{4,12}$/;

export function Frame({ title, text, children }: { title: string; text?: string; children?: ReactNode }) {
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

export function PinForm({ submitLabel, onSubmit }: { submitLabel: string; onSubmit(pin: string): Promise<void> }) {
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

type UnpairedReason = "new" | "revoked" | "invalid_link" | "install_first";

export function UnpairedScreen({ reason, link }: { reason: UnpairedReason; link?: string }) {
  const { t } = useTranslation();
  if (reason === "install_first" && link) return <InstallFirstScreen link={link} />;
  const text = reason === "new" ? t("auth.welcomeText") : reason === "revoked" ? t("auth.revoked") : t("errors.invalid_launch_code");
  return (
    <Frame title={t("auth.welcomeTitle")} text={text}>
      <PasteLinkForm />
    </Frame>
  );
}

/** For the app on the iPhone Home Screen: a QR opens Safari, so the link is pasted here. */
function PasteLinkForm() {
  const { t } = useTranslation();
  const errorText = useErrorText();
  const { pairWith } = useAuth();
  const [text, setText] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const code = pairingCodeFrom(text);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!code) return;
    setBusy(true);
    setError(null);
    try {
      await pairWith(code);
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="stack" onSubmit={submit}>
      <label className="field"><span>{t("auth.pasteLink")}</span>
        <input type="text" autoComplete="off" autoCapitalize="off" spellCheck={false} value={text} onChange={(e) => setText(e.target.value)} />
      </label>
      {error && <p className="form-error">{error}</p>}
      <button type="submit" className="btn btn--primary" disabled={!code || busy}>{t("auth.pair")}</button>
    </form>
  );
}

/** A pairing link opened in a Safari tab on iPhone: the code is kept for the installed app. */
function InstallFirstScreen({ link }: { link: string }) {
  const { t } = useTranslation();
  const errorText = useErrorText();
  const { pairWith } = useAuth();
  const [copied, setCopied] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function copy() {
    try {
      await navigator.clipboard.writeText(link);
      setCopied(true);
    } catch (e) {
      setError(errorText(e));
    }
  }

  async function pairHere() {
    try {
      await pairWith(link.split("#pair=")[1] ?? "");
    } catch (e) {
      setError(errorText(e));
    }
  }

  return (
    <Frame title={t("auth.installTitle")} text={t("auth.installText")}>
      <ol className="steps small">
        <li>{t("auth.installStep1")}</li>
        <li>{t("auth.installStep2")}</li>
        <li>{t("auth.installStep3")}</li>
      </ol>
      <button type="button" className="btn btn--primary" onClick={() => void copy()}>{copied ? t("settings.addDeviceCopied") : t("settings.addDeviceCopy")}</button>
      <button type="button" className="btn" onClick={() => void pairHere()}>{t("auth.pairInSafari")}</button>
      {error && <p className="form-error">{error}</p>}
    </Frame>
  );
}

export function ConnectingScreen({ offline, wiped, onRetry, children }: { offline: boolean; wiped?: boolean; onRetry(): void; children?: ReactNode }) {
  const { t } = useTranslation();
  return (
    <Frame title={offline ? t("app.backendDown") : t("auth.connecting")} text={wiped ? t("offline.wiped") : undefined}>
      {children}
      {offline && <button type="button" className="btn btn--primary" onClick={onRetry}>{t("app.retry")}</button>}
    </Frame>
  );
}
