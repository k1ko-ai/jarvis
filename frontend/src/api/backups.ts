/** Phase 3 backups (D-17): status, write-only password, create, verify, restore at next start. */

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "./client";

export interface BackupItem {
  id: string; kind: "daily" | "manual" | "pre_restore"; created_at: string; size: number;
  verified: boolean | null; verified_at: string | null; error: string | null; counts: Record<string, number> | null;
}
export interface BackupStatus {
  password_set: boolean; items: BackupItem[]; last_success_at: string | null; stale: boolean; folder: string;
  pending_restore: { backup: string; requested_at: string } | null;
  last_restore: { backup: string; ok: boolean; error: string | null; pre_restore?: string } | null;
}

const KEY = ["backups"];

export function useBackups() {
  return useQuery({ queryKey: KEY, queryFn: () => api<BackupStatus>("/backups") });
}

function useBackupMutation<TVars, TResult>(run: (vars: TVars) => Promise<TResult>) {
  const queryClient = useQueryClient();
  return useMutation({ mutationFn: run, onSettled: () => queryClient.invalidateQueries({ queryKey: KEY }) });
}

export function useBackupActions() {
  return {
    setPassword: useBackupMutation(({ password, pin }: { password: string; pin: string }) =>
      api<{ password_set: boolean }>("/backups/password", { method: "PUT", body: { password, pin } })),
    create: useBackupMutation((_: void) => api<BackupItem>("/backups", { method: "POST" })),
    verify: useBackupMutation(({ id }: { id: string }) => api<BackupItem>(`/backups/${id}/verify`, { method: "POST", body: {} })),
    restore: useBackupMutation(({ id, pin }: { id: string; pin: string }) =>
      api<{ restart_required: boolean }>(`/backups/${id}/restore`, { method: "POST", body: { pin } })),
    cancelRestore: useBackupMutation((_: void) => api<{ cancelled: boolean }>("/backups/restore", { method: "DELETE" })),
  };
}

export function formatSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}
