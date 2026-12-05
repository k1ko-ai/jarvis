import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useWorkspace } from "../workspace/WorkspaceProvider";
import { api } from "./client";
import type { AuditEntry, Device, Health, Page, Project, Settings, SystemStatus, Task, TaskView } from "./types";

export function useHealth() {
  return useQuery({
    queryKey: ["health"],
    queryFn: () => api<Health>("/health", { auth: false }),
    refetchInterval: 30_000,
    retry: false,
  });
}

export function useSystemStatus() {
  return useQuery({ queryKey: ["system"], queryFn: () => api<SystemStatus>("/system/status") });
}

export function useSettings() {
  return useQuery({ queryKey: ["settings"], queryFn: () => api<Settings>("/settings") });
}

export interface TaskFilter { view?: TaskView; projectId?: string; limit?: number }

export function useTasks(filter: TaskFilter = {}) {
  const { current } = useWorkspace();
  const params = new URLSearchParams();
  if (filter.view) params.set("view", filter.view);
  if (filter.projectId) params.set("project_id", filter.projectId);
  if (filter.limit) params.set("limit", String(filter.limit));
  return useQuery({
    queryKey: ["tasks", current?.id, filter],
    queryFn: () => api<Page<Task>>(`/tasks?${params}`, { workspaceId: current?.id }),
    enabled: Boolean(current),
  });
}

export function useProjects() {
  const { current } = useWorkspace();
  return useQuery({
    queryKey: ["projects", current?.id],
    queryFn: () => api<Page<Project>>("/projects", { workspaceId: current?.id }),
    enabled: Boolean(current),
  });
}

export function useDevices() {
  return useQuery({ queryKey: ["devices"], queryFn: () => api<Page<Device>>("/devices"), staleTime: 0 });
}

export function useRecentAudit(limit: number) {
  return useQuery({ queryKey: ["audit", "recent", limit], queryFn: () => api<Page<AuditEntry>>(`/audit?limit=${limit}`) });
}

/** Mutation in the current workspace that refreshes the given query keys afterwards. */
export function useScopedMutation<TVars, TResult = unknown>(
  run: (vars: TVars, workspaceId: string | undefined) => Promise<TResult>,
  invalidate: string[][] = [["tasks"], ["projects"]],
) {
  const queryClient = useQueryClient();
  const { current } = useWorkspace();
  return useMutation({
    mutationFn: (vars: TVars) => run(vars, current?.id),
    onSettled: () => Promise.all(invalidate.map((key) => queryClient.invalidateQueries({ queryKey: key }))),
  });
}
