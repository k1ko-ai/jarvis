import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import { useProjects, useScopedMutation } from "../api/hooks";
import type { Project, ProjectStatus } from "../api/types";
import { ConfirmDialog, Modal } from "../components/Modal";
import { useErrorText, useToast } from "../components/Toasts";

const STATUSES: ProjectStatus[] = ["active", "paused", "done", "archived"];
interface Draft { name: string; description: string | null; status: ProjectStatus }

export default function ProjectsPage() {
  const { t } = useTranslation();
  const toast = useToast();
  const projects = useProjects();
  const [editing, setEditing] = useState<Project | "new" | null>(null);
  const [deleting, setDeleting] = useState<Project | null>(null);
  const save = useScopedMutation(({ draft, id }: { draft: Draft; id?: string }, ws) =>
    id ? api<Project>(`/projects/${id}`, { method: "PATCH", body: draft, workspaceId: ws }) : api<Project>("/projects", { method: "POST", body: draft, workspaceId: ws }),
  );
  const remove = useScopedMutation(({ id }: { id: string }, ws) => api(`/projects/${id}`, { method: "DELETE", workspaceId: ws }));

  return (
    <div className="page">
      <div className="page__head">
        <h1 className="page__title">{t("projects.title")}</h1>
        <button type="button" className="btn btn--primary" onClick={() => setEditing("new")}>+ {t("projects.new")}</button>
      </div>
      {projects.isLoading && <p className="muted">{t("app.loading")}</p>}
      {projects.isError && <p className="form-error">{t("app.error")} <button type="button" className="btn btn--small" onClick={() => void projects.refetch()}>{t("app.retry")}</button></p>}
      {projects.data && !projects.data.items.length && <p className="panel muted center-text">{t("projects.empty")}</p>}
      <ul className="grid">
        {projects.data?.items.map((project) => (
          <li key={project.id} className="panel card project">
            <header className="card__head">
              <h2>{project.name}</h2>
              <span className={`tag status-${project.status}`}>{t(`projects.statuses.${project.status}`)}</span>
            </header>
            {project.description && <p className="muted">{project.description}</p>}
            <p className="mono muted">{project.open_tasks} {t("projects.openTasks")}</p>
            <div className="card__actions">
              <Link className="btn btn--small" to={`/tasks?project=${project.id}`}>{t("projects.tasks")}</Link>
              <button type="button" className="btn btn--small" onClick={() => setEditing(project)}>{t("app.edit")}</button>
              <button type="button" className="btn btn--small btn--ghost-danger" onClick={() => setDeleting(project)}>{t("app.delete")}</button>
            </div>
          </li>
        ))}
      </ul>
      {editing && (
        <ProjectForm
          project={editing === "new" ? undefined : editing}
          onClose={() => setEditing(null)}
          onSubmit={async (draft) => {
            await save.mutateAsync({ draft, id: editing === "new" ? undefined : editing.id });
            toast.show(t("app.saved"), "ok");
            setEditing(null);
          }}
        />
      )}
      {deleting && (
        <ConfirmDialog
          title={t("projects.deleteConfirm")}
          text={deleting.name}
          confirmLabel={t("app.delete")}
          danger
          busy={remove.isPending}
          onClose={() => setDeleting(null)}
          onConfirm={() => remove.mutate({ id: deleting.id }, {
            onSuccess: () => { toast.show(t("app.saved"), "ok"); setDeleting(null); },
            onError: (e) => { toast.error(e); setDeleting(null); },
          })}
        />
      )}
    </div>
  );
}

function ProjectForm({ project, onClose, onSubmit }: { project?: Project; onClose(): void; onSubmit(d: Draft): Promise<void> }) {
  const { t } = useTranslation();
  const errorText = useErrorText();
  const [name, setName] = useState(project?.name ?? "");
  const [description, setDescription] = useState(project?.description ?? "");
  const [status, setStatus] = useState<ProjectStatus>(project?.status ?? "active");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await onSubmit({ name: name.trim(), description: description.trim() || null, status });
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal title={project ? t("projects.edit") : t("projects.new")} onClose={onClose}>
      <form className="stack" onSubmit={submit}>
        <label className="field"><span>{t("projects.name")}</span>
          <input required maxLength={120} autoFocus value={name} onChange={(e) => setName(e.target.value)} />
        </label>
        <label className="field"><span>{t("projects.description")}</span>
          <textarea rows={3} maxLength={4000} value={description} onChange={(e) => setDescription(e.target.value)} />
        </label>
        <label className="field"><span>{t("projects.status")}</span>
          <select value={status} onChange={(e) => setStatus(e.target.value as ProjectStatus)}>
            {STATUSES.map((s) => <option key={s} value={s}>{t(`projects.statuses.${s}`)}</option>)}
          </select>
        </label>
        {error && <p className="form-error" role="alert">{error}</p>}
        <button type="submit" className="btn btn--primary" disabled={busy || !name.trim()}>{project ? t("app.save") : t("app.create")}</button>
      </form>
    </Modal>
  );
}
