import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import type { Priority, Project, Task } from "../api/types";
import { Modal } from "../components/Modal";
import { useErrorText } from "../components/Toasts";
import { fromLocalInput, toLocalInput } from "../lib/format";

export interface TaskDraft { title: string; description: string | null; priority: Priority; deadline: string | null; project_id: string | null; follow_up: string | null }

const PRIORITIES: Priority[] = ["low", "normal", "high", "urgent"];

export function TaskForm({ task, projects, defaultProjectId, onClose, onSubmit }: {
  task?: Task; projects: Project[]; defaultProjectId?: string; onClose(): void; onSubmit(draft: TaskDraft): Promise<void>;
}) {
  const { t } = useTranslation();
  const errorText = useErrorText();
  const [title, setTitle] = useState(task?.title ?? "");
  const [description, setDescription] = useState(task?.description ?? "");
  const [priority, setPriority] = useState<Priority>(task?.priority ?? "normal");
  const [deadline, setDeadline] = useState(toLocalInput(task?.deadline ?? null));
  const [projectId, setProjectId] = useState(task?.project_id ?? defaultProjectId ?? "");
  const [followUp, setFollowUp] = useState(task?.follow_up ?? "");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await onSubmit({
        title: title.trim(),
        description: description.trim() || null,
        priority,
        deadline: fromLocalInput(deadline),
        project_id: projectId || null,
        follow_up: followUp.trim() || null,
      });
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal title={task ? t("tasks.edit") : t("tasks.new")} onClose={onClose}>
      <form className="stack" onSubmit={submit}>
        <label className="field"><span>{t("tasks.taskTitle")}</span>
          <input required maxLength={300} autoFocus value={title} onChange={(e) => setTitle(e.target.value)} />
        </label>
        <label className="field"><span>{t("tasks.description")}</span>
          <textarea rows={3} maxLength={10000} value={description} onChange={(e) => setDescription(e.target.value)} />
        </label>
        <div className="row">
          <label className="field"><span>{t("tasks.priority")}</span>
            <select value={priority} onChange={(e) => setPriority(e.target.value as Priority)}>
              {PRIORITIES.map((p) => <option key={p} value={p}>{t(`tasks.priorities.${p}`)}</option>)}
            </select>
          </label>
          <label className="field"><span>{t("tasks.deadline")}</span>
            <input type="datetime-local" value={deadline} onChange={(e) => setDeadline(e.target.value)} />
          </label>
        </div>
        <label className="field"><span>{t("tasks.project")}</span>
          <select value={projectId} onChange={(e) => setProjectId(e.target.value)}>
            <option value="">{t("tasks.noProject")}</option>
            {projects.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select>
        </label>
        <label className="field"><span>{t("tasks.followUp")}</span>
          <input maxLength={2000} value={followUp} onChange={(e) => setFollowUp(e.target.value)} />
        </label>
        {error && <p className="form-error" role="alert">{error}</p>}
        <button type="submit" className="btn btn--primary" disabled={busy || !title.trim()}>{task ? t("app.save") : t("app.create")}</button>
      </form>
    </Modal>
  );
}
