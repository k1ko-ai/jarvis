/** Phase 3 memory API: list and search, review queue, versioned edits, status, delete, export. */

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useWorkspace } from "../workspace/WorkspaceProvider";
import { ApiError, api, getSessionToken } from "./client";
import type {
  MemoryCategory, MemoryDetail, MemoryItem, MemoryKind, MemoryReviewItem, MemoryState, MemoryStatus, MemorySummary,
} from "./types";

export const MEMORY_KEY = ["memory"];

/** Search by meaning works (a model is configured and has not failed); otherwise words only. */
export function searchesByMeaning(state: MemoryState): boolean {
  return Boolean(state.embedding_model) && state.embedder !== "unavailable" && state.embedder !== "off";
}

export interface MemoryFilter { q?: string; status?: MemoryStatus; kind?: MemoryKind; category?: MemoryCategory }

export function useMemoryList(filter: MemoryFilter) {
  const { current } = useWorkspace();
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(filter)) if (value) params.set(key, value);
  return useQuery({
    queryKey: ["memory", "list", current?.id, filter],
    queryFn: () => api<{ items: MemoryItem[]; status: MemoryState }>(`/memory?${params}`, { workspaceId: current?.id }),
    enabled: Boolean(current),
    retry: (count, error) => !(error instanceof ApiError && error.code === "memory_locked") && count < 2,
  });
}

export function useMemoryReview(enabled = true) {
  const { current } = useWorkspace();
  return useQuery({
    queryKey: ["memory", "review", current?.id],
    queryFn: () => api<{ items: MemoryReviewItem[] }>("/memory/review", { workspaceId: current?.id }),
    enabled: Boolean(current) && enabled,
  });
}

export function useMemorySummary() {
  const { current } = useWorkspace();
  return useQuery({
    queryKey: ["memory", "summary", current?.id],
    queryFn: () => api<MemorySummary>("/memory/summary", { workspaceId: current?.id }),
    enabled: Boolean(current),
  });
}

export function useMemoryItem(id: string | null) {
  const { current } = useWorkspace();
  return useQuery({
    queryKey: ["memory", "item", current?.id, id],
    queryFn: () => api<MemoryDetail>(`/memory/${id}`, { workspaceId: current?.id }),
    enabled: Boolean(current && id),
    retry: false,
  });
}

/** A memory mutation in the current workspace; every memory query is refreshed afterwards. */
export function useMemoryMutation<TVars, TResult = unknown>(run: (vars: TVars, workspaceId: string | undefined) => Promise<TResult>) {
  const queryClient = useQueryClient();
  const { current } = useWorkspace();
  return useMutation({
    mutationFn: (vars: TVars) => run(vars, current?.id),
    onSettled: () => queryClient.invalidateQueries({ queryKey: MEMORY_KEY }),
  });
}

export interface MemoryDraft { content: string; kind: MemoryKind; category: MemoryCategory }

export function useMemoryActions() {
  return {
    add: useMemoryMutation((draft: MemoryDraft, ws) =>
      api<{ action: string; item: MemoryItem | null }>("/memory", { method: "POST", body: draft, workspaceId: ws })),
    edit: useMemoryMutation(({ id, draft }: { id: string; draft: Partial<MemoryDraft> }, ws) =>
      api<MemoryItem>(`/memory/${id}`, { method: "PATCH", body: draft, workspaceId: ws })),
    status: useMemoryMutation(({ id, status, via }: { id: string; status: "active" | "outdated"; via?: "chat" | "memory_screen" }, ws) =>
      api<MemoryItem>(`/memory/${id}/status`, { method: "POST", body: { status, via: via ?? "memory_screen" }, workspaceId: ws })),
    remove: useMemoryMutation(({ id, hard }: { id: string; hard?: boolean }, ws) =>
      api<{ deleted: number; hard: boolean }>(`/memory/${id}${hard ? "?hard=true" : ""}`, { method: "DELETE", workspaceId: ws })),
  };
}

/** Download the export as a file (the session token goes in a header, never in a URL). */
export async function downloadMemoryExport(workspaceId: string | undefined, format: "json" | "md"): Promise<void> {
  const headers: Record<string, string> = {};
  const token = getSessionToken();
  if (token) headers.Authorization = `Bearer ${token}`;
  if (workspaceId) headers["X-Workspace-Id"] = workspaceId;
  let response: Response;
  try {
    response = await fetch(`/api/v1/memory/export?format=${format}`, { headers });
  } catch {
    throw new ApiError(0, "network", "Network error");
  }
  if (!response.ok) {
    const payload = (await response.json().catch(() => null)) as { error?: { code: string; message: string } } | null;
    throw new ApiError(response.status, payload?.error?.code ?? "internal_error", payload?.error?.message ?? "");
  }
  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = `jarvis-memory.${format}`;
  document.body.append(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}
