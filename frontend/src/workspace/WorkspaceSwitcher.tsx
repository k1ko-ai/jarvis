import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { api } from "../api/client";
import type { Workspace } from "../api/types";
import { useToast } from "../components/Toasts";
import { WorkspaceForm, type WorkspaceDraft } from "./WorkspaceForm";
import { useWorkspace } from "./WorkspaceProvider";

export function WorkspaceSwitcher() {
  const { t } = useTranslation();
  const { workspaces, current, select } = useWorkspace();
  const [creating, setCreating] = useState(false);
  const queryClient = useQueryClient();
  const toast = useToast();

  async function create(draft: WorkspaceDraft) {
    const workspace = await api<Workspace>("/workspaces", { method: "POST", body: draft });
    await queryClient.invalidateQueries({ queryKey: ["workspaces"] });
    select(workspace.id);
    setCreating(false);
    toast.show(workspace.name, "ok");
  }

  return (
    <div className="ws-switch">
      <span className="ws-switch__dot" style={{ background: current?.color }} aria-hidden="true" />
      <select aria-label={t("ws.label")} value={current?.id ?? ""} onChange={(event) => select(event.target.value)}>
        {workspaces.map((workspace) => (
          <option key={workspace.id} value={workspace.id}>{workspace.name}</option>
        ))}
      </select>
      <button type="button" className="icon-btn" aria-label={t("ws.new")} title={t("ws.new")} onClick={() => setCreating(true)}>+</button>
      {creating && <WorkspaceForm title={t("ws.new")} onClose={() => setCreating(false)} onSubmit={create} />}
    </div>
  );
}
