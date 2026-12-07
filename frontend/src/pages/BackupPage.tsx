import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { formatSize, useBackupActions, useBackups, type BackupItem } from "../api/backups";
import { Modal } from "../components/Modal";
import { useErrorText, useToast } from "../components/Toasts";
import { useFormatDate } from "../lib/format";

export default function BackupPage() {
  const { t } = useTranslation();
  const toast = useToast();
  const formatDate = useFormatDate();
  const status = useBackups();
  const actions = useBackupActions();
  const [passwordForm, setPasswordForm] = useState(false);
  const [restoring, setRestoring] = useState<BackupItem | null>(null);
  const data = status.data;

  return (
    <div className="page">
      <div className="page__head">
        <h1 className="page__title">{t("backup.title")}</h1>
        <Link className="btn btn--small" to="/settings">← {t("settings.title")}</Link>
      </div>

      {status.isLoading && <p className="muted">{t("app.loading")}</p>}
      {status.isError && <p className="form-error">{t("app.error")} <button type="button" className="btn btn--small" onClick={() => void status.refetch()}>{t("app.retry")}</button></p>}

      {data && (
        <>
          {data.last_restore && (
            <p className={`banner ${data.last_restore.ok ? "banner--ok" : "banner--danger"}`} role="status">
              {data.last_restore.ok ? t("backup.restoredBanner") : t("backup.restoreFailedBanner", { error: t(`errors.${data.last_restore.error}`, { defaultValue: data.last_restore.error ?? "" }) })}
            </p>
          )}
          {data.pending_restore && (
            <div className="banner banner--warn" role="status">
              <p>{t("backup.pendingBanner", { date: formatDate(data.pending_restore.requested_at) })}</p>
              <button type="button" className="btn btn--small" disabled={actions.cancelRestore.isPending}
                onClick={() => actions.cancelRestore.mutate(undefined, { onSuccess: () => toast.show(t("backup.restoreCancelled"), "ok"), onError: toast.error })}>
                {t("backup.cancelRestore")}
              </button>
            </div>
          )}

          <section className="panel stack">
            <div className="page__head">
              <h2>{t("backup.password")}</h2>
              {data.password_set && !passwordForm && (
                <button type="button" className="btn btn--small" onClick={() => setPasswordForm(true)}>{t("backup.changePassword")}</button>
              )}
            </div>
            {data.password_set ? <p className="small">✅ {t("backup.passwordSet")}</p> : <p className="small warn">⚠ {t("backup.passwordNotSet")}</p>}
            <p className="small muted">{t("backup.passwordHint")}</p>
            {(passwordForm || !data.password_set) && (
              <PasswordForm onDone={() => { setPasswordForm(false); toast.show(t("backup.passwordSaved"), "ok"); }} onCancel={data.password_set ? () => setPasswordForm(false) : undefined} />
            )}
          </section>

          <section className="panel stack">
            <div className="page__head">
              <h2>{t("backup.copies")}</h2>
              <button type="button" className="btn btn--primary" disabled={!data.password_set || actions.create.isPending}
                onClick={() => actions.create.mutate(undefined, {
                  onSuccess: (item) => toast.show(item.verified ? t("backup.created") : t("backup.createdUnverified"), item.verified ? "ok" : "error"),
                  onError: toast.error,
                })}>
                {actions.create.isPending ? t("backup.creating") : t("backup.createNow")}
              </button>
            </div>
            <p className="small muted">{t("backup.schedule")}</p>
            {data.stale && data.password_set && <p className="small warn">⚠ {t("backup.stale")}</p>}
            {!data.items.length ? (
              <p className="muted">{t("backup.empty")}</p>
            ) : (
              <ul className="task-list">
                {data.items.map((item) => (
                  <li key={item.id} className="panel task backup-item">
                    <div className="task__text">
                      <p className="task__title">{formatDate(item.created_at)}</p>
                      <p className="task__meta">
                        <span className="tag tag--quiet">{t(`backup.kinds.${item.kind}`)}</span>
                        <span className="mono muted">{formatSize(item.size)}</span>
                        {item.verified === true && <span className="tag">✅ {t("backup.verified")}</span>}
                        {item.verified === false && <span className="tag tag--danger">✗ {t("backup.notVerified")}</span>}
                        {item.verified === null && <span className="muted">{t("backup.unchecked")}</span>}
                      </p>
                    </div>
                    <div className="task__actions">
                      <button type="button" className="btn btn--small" disabled={actions.verify.isPending}
                        onClick={() => actions.verify.mutate({ id: item.id }, { onSuccess: () => toast.show(t("backup.verifiedOk"), "ok"), onError: toast.error })}>
                        {t("backup.verify")}
                      </button>
                      <button type="button" className="btn btn--small btn--ghost-danger" disabled={!data.password_set} onClick={() => setRestoring(item)}>
                        {t("backup.restore")}
                      </button>
                    </div>
                  </li>
                ))}
              </ul>
            )}
            <p className="small muted">{t("backup.folder")}: <span className="mono backup-folder">{data.folder}</span></p>
            <p className="small muted">{t("backup.offsite")}</p>
          </section>
        </>
      )}

      {restoring && <RestoreDialog item={restoring} onClose={() => setRestoring(null)} />}
    </div>
  );
}

function PasswordForm({ onDone, onCancel }: { onDone(): void; onCancel?: () => void }) {
  const { t } = useTranslation();
  const errorText = useErrorText();
  const actions = useBackupActions();
  const [password, setPassword] = useState("");
  const [repeat, setRepeat] = useState("");
  const [pin, setPin] = useState("");
  const [error, setError] = useState<string | null>(null);
  const tooShort = password.length > 0 && password.length < 12;
  const mismatch = repeat.length > 0 && repeat !== password;

  async function submit(event: FormEvent) {
    event.preventDefault();
    setError(null);
    try {
      await actions.setPassword.mutateAsync({ password, pin });
      // write-only: the value is dropped from the page as soon as it is saved
      setPassword(""); setRepeat(""); setPin("");
      onDone();
    } catch (cause) {
      setError(errorText(cause));
    }
  }

  return (
    <form className="stack" onSubmit={submit} autoComplete="off">
      <div className="row">
        <label className="field"><span>{t("backup.newPassword")}</span>
          <input type="password" autoComplete="new-password" value={password} onChange={(e) => setPassword(e.target.value)} />
        </label>
        <label className="field"><span>{t("backup.repeatPassword")}</span>
          <input type="password" autoComplete="new-password" value={repeat} onChange={(e) => setRepeat(e.target.value)} />
        </label>
      </div>
      <label className="field"><span>{t("auth.pin")}</span>
        <input type="password" inputMode="numeric" autoComplete="off" value={pin} onChange={(e) => setPin(e.target.value)} />
      </label>
      {tooShort && <p className="form-error">{t("backup.tooShort")}</p>}
      {mismatch && <p className="form-error">{t("backup.mismatch")}</p>}
      {error && <p className="form-error" role="alert">{error}</p>}
      <div className="row">
        <button type="submit" className="btn btn--primary" disabled={password.length < 12 || password !== repeat || pin.length < 4 || actions.setPassword.isPending}>
          {t("backup.savePassword")}
        </button>
        {onCancel && <button type="button" className="btn" onClick={onCancel}>{t("app.cancel")}</button>}
      </div>
    </form>
  );
}

function RestoreDialog({ item, onClose }: { item: BackupItem; onClose(): void }) {
  const { t } = useTranslation();
  const toast = useToast();
  const errorText = useErrorText();
  const formatDate = useFormatDate();
  const actions = useBackupActions();
  const [pin, setPin] = useState("");
  const [error, setError] = useState<string | null>(null);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setError(null);
    try {
      await actions.restore.mutateAsync({ id: item.id, pin });
      toast.show(t("backup.restoreStaged"), "ok");
      onClose();
    } catch (cause) {
      setError(errorText(cause));
    }
  }

  return (
    <Modal title={t("backup.restoreTitle")} onClose={onClose}>
      <form className="stack" onSubmit={submit}>
        <p>{t("backup.restoreText", { date: formatDate(item.created_at) })}</p>
        <label className="field"><span>{t("auth.pin")}</span>
          <input type="password" inputMode="numeric" autoComplete="off" value={pin} onChange={(e) => setPin(e.target.value)} />
        </label>
        {error && <p className="form-error" role="alert">{error}</p>}
        <button type="submit" className="btn btn--danger" disabled={pin.length < 4 || actions.restore.isPending}>{t("backup.restoreConfirm")}</button>
      </form>
    </Modal>
  );
}
