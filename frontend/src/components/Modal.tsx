import { useEffect, useId, type ReactNode } from "react";
import { useTranslation } from "react-i18next";

interface ModalProps { title: string; onClose(): void; children: ReactNode; footer?: ReactNode }

export function Modal({ title, onClose, children, footer }: ModalProps) {
  const { t } = useTranslation();
  const titleId = useId();
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => event.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  return (
    <div className="modal-backdrop" onMouseDown={(event) => event.target === event.currentTarget && onClose()}>
      <div className="modal" role="dialog" aria-modal="true" aria-labelledby={titleId}>
        <header className="modal__head">
          <h2 id={titleId}>{title}</h2>
          <button type="button" className="icon-btn" aria-label={t("app.close")} onClick={onClose}>×</button>
        </header>
        <div className="modal__body">{children}</div>
        {footer && <footer className="modal__foot">{footer}</footer>}
      </div>
    </div>
  );
}

interface ConfirmProps { title: string; text?: string; confirmLabel: string; danger?: boolean; busy?: boolean; onConfirm(): void; onClose(): void }

export function ConfirmDialog({ title, text, confirmLabel, danger, busy, onConfirm, onClose }: ConfirmProps) {
  const { t } = useTranslation();
  return (
    <Modal
      title={title}
      onClose={onClose}
      footer={
        <>
          <button type="button" className="btn" onClick={onClose}>{t("app.cancel")}</button>
          <button type="button" className={`btn ${danger ? "btn--danger" : "btn--primary"}`} disabled={busy} onClick={onConfirm}>{confirmLabel}</button>
        </>
      }
    >
      {text && <p>{text}</p>}
    </Modal>
  );
}
