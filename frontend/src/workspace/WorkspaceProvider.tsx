import { useQuery } from "@tanstack/react-query";
import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { api } from "../api/client";
import type { Page, Workspace } from "../api/types";
import { platform } from "../platform";

interface WorkspaceApi {
  workspaces: Workspace[];
  current: Workspace | null;
  select(id: string): void;
}

const WorkspaceContext = createContext<WorkspaceApi | null>(null);

export function WorkspaceProvider({ children }: { children: ReactNode }) {
  const query = useQuery({
    queryKey: ["workspaces"],
    queryFn: () => api<Page<Workspace>>("/workspaces"),
  });
  const [selected, setSelected] = useState<string | null>(() => platform.readPreference("workspace"));
  const workspaces = useMemo(() => query.data?.items ?? [], [query.data]);
  const current = workspaces.find((w) => w.id === selected) ?? workspaces[0] ?? null;

  useEffect(() => {
    if (current && current.id !== selected) setSelected(current.id);
  }, [current, selected]);

  const value = useMemo<WorkspaceApi>(
    () => ({
      workspaces,
      current,
      select: (id) => {
        setSelected(id);
        platform.writePreference("workspace", id);
      },
    }),
    [workspaces, current],
  );
  return <WorkspaceContext.Provider value={value}>{children}</WorkspaceContext.Provider>;
}

export function useWorkspace(): WorkspaceApi {
  const context = useContext(WorkspaceContext);
  if (!context) throw new Error("WorkspaceProvider missing");
  return context;
}
