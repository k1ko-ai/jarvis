export type TaskStatus =
  | "inbox" | "planned" | "in_progress" | "waiting" | "needs_approval"
  | "blocked" | "completed" | "failed" | "cancelled";
export type Priority = "low" | "normal" | "high" | "urgent";
export type TaskView = "today" | "overdue" | "waiting" | "blocked" | "upcoming";
export type ProjectStatus = "active" | "paused" | "done" | "archived";
export type WorkspaceKind = "personal" | "company" | "brand" | "project_group";

export interface Health { status: "ok" | "degraded"; version: string; env: string; db: string; kill_switch: boolean; uptime_s: number }
export interface SystemStatus { status: "idle" | "stopped"; kill_switch: { active: boolean; since: string | null }; active_runs: number; version: string; uptime_s: number }
export interface SessionInfo { session_token: string; device_id: string; pin_set: boolean; expires_in_s: number; auto_lock_minutes: number }
export interface Me { device_id: string; device_name: string | null; pin_set: boolean; auto_lock_minutes: number }
export interface Settings { display_name: string; language: "ru" | "en" | "uz"; timezone: string; auto_lock_minutes: number; pin_set: boolean }
export interface Workspace { id: string; name: string; kind: WorkspaceKind; color: string; language: string; currency: string; contains_client_pii: boolean; archived: boolean; created_at: string }
export interface Project { id: string; workspace_id: string; name: string; description: string | null; status: ProjectStatus; created_at: string; open_tasks: number }
export interface Task {
  id: string; workspace_id: string; project_id: string | null; title: string; description: string | null;
  status: TaskStatus; status_reason: string | null; priority: Priority; deadline: string | null;
  follow_up: string | null; follow_up_at: string | null; origin: string; created_at: string; updated_at: string;
  started_at: string | null; completed_at: string | null; allowed_status: TaskStatus[];
}
export interface Device { id: string; name: string; created_at: string; last_seen_at: string | null; revoked_at: string | null; current: boolean }
export interface AuditEntry { id: number; ts: string; actor: string; action: string; target: string | null; decision: string | null; data: Record<string, unknown> | null }
export interface Page<T> { items: T[]; next_cursor?: number | null }
