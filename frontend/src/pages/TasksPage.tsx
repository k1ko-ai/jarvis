import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useSearchParams } from "react-router-dom";
import { api } from "../api/client";
import { useProjects, useScopedMutation, useTasks } from "../api/hooks";
import type { Task, TaskStatus, TaskView } from "../api/types";
import { ConfirmDialog } from "../components/Modal";
import { useToast } from "../components/Toasts";
import { isOverdue, useFormatDate } from "../lib/format";
import { TaskForm, type TaskDraft } from "./TaskForm";

const VIEWS: (TaskView | "all")[] = ["all", "today", "overdue", "upcoming", "waiting", "blocked"];

export default function TasksPage() {
  const { t } = useTranslation();
  const toast = useToast();
  const [params, setParams] = useSearchParams();
  const view = (params.get("view") as TaskView | null) ?? undefined;
  const projectId = params.get("project") ?? undefined;
  const tasks = useTasks({ view, projectId });
  const projects = useProjects();
  const projectList = projects.data?.items ?? [];
  const [editing, setEditing] = useState<Task | "new" | null>(null);
  const [deleting, setDeleting] = useState<Task | null>(null);

  const save = useScopedMutation(async ({ draft, id }: { draft: TaskDraft; id?: string }, ws) =>
    id ? api<Task>(`/tasks/${id}`, { method: "PATCH", body: draft, workspaceId: ws }) : api<Task>("/tasks", { method: "POST", body: draft, workspaceId: ws }),
  );
  const move = useScopedMutation(({ id, status }: { id: string; status: TaskStatus }, ws) =>
    api<Task>(`/tasks/${id}`, { method: "PATCH", body: { status }, workspaceId: ws }),
  );
  const remove = useScopedMutation(({ id }: { id: string }, ws) => api(`/tasks/${id}`, { method: "DELETE", workspaceId: ws }));

  function setFilter(next: TaskView | "all") {
    const updated = new URLSearchParams(params);
    if (next === "all") updated.delete("view");
    else updated.set("view", next);
    setParams(updated, { replace: true });
  }

  const projectName = (id: string | null) => projectList.find((p) => p.id === id)?.name;
  const filterProject = projectId ? projectName(projectId) : null;

  return (
    <div className="page">
      <div className="page__head">
        <h1 className="page__title">{t("tasks.title")}</h1>
        <button type="button" className="btn btn--primary" onClick={() => setEditing("new")}>+ {t("tasks.new")}</button>
      </div>
      <div className="chips" role="tablist" aria-label={t("tasks.title")}>
        {VIEWS.map((v) => (
          <button key={v} type="button" role="tab" aria-selected={(view ?? "all") === v} className="chip" onClick={() => setFilter(v)}>
            {t(`tasks.views.${v}`)}
          </button>
        ))}
        {filterProject && (
          <button type="button" className="chip chip--on" aria-label={`${filterProject} ×`} onClick={() => { const u = new URLSearchParams(params); u.delete("project"); setParams(u, { replace: true }); }}>
            {filterProject} ×
          </button>
        )}
      </div>

      {tasks.isLoading && <p className="muted">{t("app.loading")}</p>}
      {tasks.isError && <p className="form-error">{t("app.error")} <button type="button" className="btn btn--small" onClick={() => void tasks.refetch()}>{t("app.retry")}</button></p>}
      {tasks.data && !tasks.data.items.length && <p className="panel muted center-text">{t("tasks.empty")}</p>}

      <ul className="task-list">
        {tasks.data?.items.map((task) => (
          <TaskRow
            key={task.id}
            task={task}
            projectName={projectName(task.project_id)}
            onEdit={() => setEditing(task)}
            onDelete={() => setDeleting(task)}
            onMove={(status) => move.mutate({ id: task.id, status }, { onSuccess: () => toast.show(t("tasks.updated"), "ok"), onError: toast.error })}
          />
        ))}
      </ul>

      {editing && (
        <TaskForm
          task={editing === "new" ? undefined : editing}
          projects={projectList}
          defaultProjectId={projectId}
          onClose={() => setEditing(null)}
          onSubmit={async (draft) => {
            await save.mutateAsync({ draft, id: editing === "new" ? undefined : editing.id });
            toast.show(editing === "new" ? t("tasks.created") : t("tasks.updated"), "ok");
            setEditing(null);
          }}
        />
      )}
      {deleting && (
        <ConfirmDialog
          title={t("tasks.deleteConfirm")}
          text={deleting.title}
          confirmLabel={t("app.delete")}
          danger
          busy={remove.isPending}
          onClose={() => setDeleting(null)}
          onConfirm={() =>
            remove.mutate({ id: deleting.id }, {
              onSuccess: () => { toast.show(t("tasks.deleted"), "ok"); setDeleting(null); },
              onError: toast.error,
            })
          }
        />
      )}
    </div>
  );
}

function TaskRow({ task, projectName, onEdit, onDelete, onMove }: {
  task: Task; projectName?: string; onEdit(): void; onDelete(): void; onMove(status: TaskStatus): void;
}) {
  const { t } = useTranslation();
  const formatDate = useFormatDate();
  const overdue = isOverdue(task.deadline, task.status);
  return (
    <li className={`panel task status--${task.status}`}>
      <div className="task__main">
        <span className={`prio prio--${task.priority}`} title={t(`tasks.priorities.${task.priority}`)} />
        <div className="task__text">
          <p className="task__title">{task.title}</p>
          <p className="task__meta">
            <span className="tag">{t(`tasks.statuses.${task.status}`)}</span>
            <span className="tag tag--quiet">{t(`tasks.priorities.${task.priority}`)}</span>
            {task.origin === "voice" && <span className="tag tag--quiet" title={t("voice.fromVoice")}>🎙︎ {t("voice.taskTag")}</span>}
            {task.deadline && <span className={`mono ${overdue ? "danger" : ""}`}>{formatDate(task.deadline)}</span>}
            {projectName && <span className="muted">· {projectName}</span>}
          </p>
          {task.description && <p className="task__desc muted">{task.description}</p>}
        </div>
      </div>
      <div className="task__actions">
        {task.allowed_status.length > 0 && (
          <select aria-label={t("tasks.move")} value="" onChange={(e) => e.target.value && onMove(e.target.value as TaskStatus)}>
            <option value="">{t("tasks.move")}</option>
            {task.allowed_status.map((s) => <option key={s} value={s}>{t(`tasks.statuses.${s}`)}</option>)}
          </select>
        )}
        <button type="button" className="btn btn--small" onClick={onEdit}>{t("app.edit")}</button>
        <button type="button" className="btn btn--small btn--ghost-danger" onClick={onDelete}>{t("app.delete")}</button>
      </div>
    </li>
  );
}
