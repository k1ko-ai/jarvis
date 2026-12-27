import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import type { Workspace, WorkspaceKind } from "../api/types";
import { Modal } from "../components/Modal";
import { useErrorText } from "../components/Toasts";

export interface WorkspaceDraft { name: string; kind?: Exclude<WorkspaceKind, "personal">; color: string; contains_client_pii: boolean; client_chat: boolean }

const KINDS: Exclude<WorkspaceKind, "personal">[] = ["company", "brand", "project_group"];

export function WorkspaceForm({ title, initial, onClose, onSubmit }: { title: string; initial?: Workspace; onClose(): void; onSubmit(d: WorkspaceDraft): Promise<void> }) {
  const { t } = useTranslation();
  const errorText = useErrorText();
  const [name, setName] = useState(initial?.name ?? "");
  const [kind, setKind] = useState<Exclude<WorkspaceKind, "personal">>("company");
  const [color, setColor] = useState(initial?.color ?? "#5B8DEF");
  const [pii, setPii] = useState(initial?.contains_client_pii ?? false);
  const [clients, setClients] = useState(initial?.client_chat ?? false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await onSubmit({ name: name.trim(), color, contains_client_pii: pii, client_chat: clients, ...(initial ? {} : { kind }) });
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal title={title} onClose={onClose}>
      <form className="stack" onSubmit={submit}>
        <label className="field"><span>{t("ws.name")}</span>
          <input required maxLength={80} value={name} autoFocus onChange={(e) => setName(e.target.value)} />
        </label>
        {!initial && (
          <label className="field"><span>{t("ws.kind")}</span>
            <select value={kind} onChange={(e) => setKind(e.target.value as typeof kind)}>
              {KINDS.map((k) => <option key={k} value={k}>{t(`ws.kinds.${k}`)}</option>)}
            </select>
          </label>
        )}
        <label className="field field--row"><span>{t("ws.color")}</span>
          <input type="color" value={color} onChange={(e) => setColor(e.target.value.toUpperCase())} />
        </label>
        {initial?.kind !== "personal" && (
          <label className="check"><input type="checkbox" checked={pii} onChange={(e) => setPii(e.target.checked)} /> <span>{t("ws.pii")}</span></label>
        )}
        {initial?.kind !== "personal" && (
          <label className="check"><input type="checkbox" data-testid="ws-client-chat" checked={clients} onChange={(e) => setClients(e.target.checked)} /> <span>{t("ws.clientChat")}</span></label>
        )}
        {error && <p className="form-error" role="alert">{error}</p>}
        <button type="submit" className="btn btn--primary" disabled={busy || !name.trim()}>{initial ? t("app.save") : t("app.create")}</button>
      </form>
    </Modal>
  );
}
