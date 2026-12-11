import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { useAuth } from "../auth/AuthProvider";
import { ConfirmDialog } from "../components/Modal";
import { useErrorText } from "../components/Toasts";
import { useFormatDate } from "../lib/format";
import { useOffline } from "../offline/OfflineProvider";
import { MIN_PIN_LENGTH } from "../offline/vault";

/** Settings → «Офлайн-режим на этом устройстве» (Phase 3M part 2). */
export function OfflineSection() {
  const { t } = useTranslation();
  const errorText = useErrorText();
  const fmt = useFormatDate();
  const offline = useOffline();
  const { signOutAndWipe } = useAuth();
  const [pin, setPin] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [confirmWipe, setConfirmWipe] = useState(false);

  const reason =
    offline.support === "no_storage"
      ? t("offline.noStorage")
      : offline.support === "ios_tab"
        ? t("offline.iosTab")
        : offline.pinLength !== null && offline.pinLength < MIN_PIN_LENGTH
          ? t("offline.shortPin")
          : null;
  const queued = offline.outbox.filter((i) => i.status === "queued").length;

  async function enable(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await offline.enable(pin);
      setPin("");
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="panel" aria-labelledby="offline-title">
      <div className="page__head">
        <h2 id="offline-title">{t("offline.settingsTitle")}</h2>
        <span className={`badge${offline.enabled && !reason ? "" : " badge--warn"}`}>{offline.enabled ? t("offline.on") : t("offline.off")}</span>
      </div>
      <p className="small muted">{t("offline.settingsText")}</p>
      {reason && <p className="small banner banner--warn" role="note">{reason}</p>}
      {offline.enabled ? (
        <>
          <p className="small">
            {t("offline.lastSync", { time: offline.syncedAt ? fmt(offline.syncedAt) : t("offline.never") })}
            {queued > 0 && <> · {t("offline.queueCount", { count: queued })}</>}
          </p>
          <div className="row">
            <button type="button" className="btn" onClick={() => void offline.disable()}>{t("offline.disable")}</button>
          </div>
        </>
      ) : (
        offline.support === "ok" && (
          <form className="row" onSubmit={enable}>
            <label className="field"><span>{t("offline.enablePin")}</span>
              <input type="password" inputMode="numeric" autoComplete="off" maxLength={12} value={pin} onChange={(e) => setPin(e.target.value.replace(/\D/g, ""))} />
            </label>
            <div><button type="submit" className="btn btn--primary" disabled={busy || pin.length < 4}>{t("offline.enable")}</button></div>
          </form>
        )
      )}
      {error && <p className="form-error" role="alert">{error}</p>}
      <div>
        <button type="button" className="btn btn--danger" onClick={() => setConfirmWipe(true)}>{t("offline.signOutWipe")}</button>
      </div>
      {confirmWipe && (
        <ConfirmDialog
          title={t("offline.signOutWipe")}
          text={t("offline.signOutWipeConfirm")}
          confirmLabel={t("offline.signOutWipe")}
          danger
          onConfirm={() => void signOutAndWipe()}
          onClose={() => setConfirmWipe(false)}
        />
      )}
    </section>
  );
}
