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
export interface Workspace { id: string; name: string; kind: WorkspaceKind; color: string; language: string; currency: string; contains_client_pii: boolean; client_chat: boolean; archived: boolean; created_at: string }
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

// ---------------------------------------------------------------- Phase 2: AI chat and providers

export type ProviderKind = "openai" | "anthropic" | "google" | "openai_compatible";
export type FallbackPolicy = "never" | "ask" | "auto";
export type BudgetState = "ok" | "warning" | "exceeded" | "unlimited";
export interface Budget { scope: string; limit_usd: number | null; spent_usd: number; ratio: number | null; state: BudgetState }
export interface ModelEntry { id: string; display_name: string | null }
export interface Price { in_per_mtok: number; out_per_mtok: number }
export interface Provider {
  id: string; kind: ProviderKind; display_name: string; base_url: string | null; enabled: boolean; is_default: boolean;
  key_set: boolean; key_saved_at?: string | null; settings: { timeout_s?: number; max_retries?: number }; pricing: Record<string, Price>;
  monthly_budget_usd: number | null; budget: Budget; models: ModelEntry[]; models_fetched_at: string | null;
  status: string | null; status_error: string | null; status_checked_at: string | null;
}
export interface ModelRole {
  role: string; provider_id: string | null; model: string | null; params: Record<string, unknown>;
  fallback_provider_id: string | null; fallback_model: string | null; fallback_policy: FallbackPolicy;
  model_status: string | null; model_checked_at: string | null;
}
export interface ProvidersStatus {
  providers: { id: string; display_name: string; status: string | null; status_error: string | null; checked_at: string | null; key_set: boolean; enabled: boolean }[];
  roles: ModelRole[];
  budgets: Budget[];
}
export interface TestResult { ok: boolean; latency_ms: number; models?: number; error?: { code: string; message: string } }
export interface UsageRow { key: string; calls: number; tokens_in: number; tokens_out: number; cost_usd: number; cost_unknown_calls: number }
export interface Agent { id: string; display_name: string; model_role: string; available: boolean; available_from_phase: number }

export type MessageStatus = "streaming" | "done" | "cancelled" | "error";
export type FeedbackKind = "thumbs_up" | "thumbs_down" | "correction";
export interface Conversation {
  id: string; workspace_id: string; project_id: string | null; title: string | null; agent_id: string;
  override: { provider_id: string; model: string } | null; has_summary: boolean; archived: boolean; created_at: string; updated_at: string;
}
export interface Attachment { upload_id: string; name: string; mime: string; size: number }
export interface UsedInfo {
  agent: string; provider: string; provider_name: string; model: string; role: string;
  tools: { name: string; ok: boolean }[];
  fallback?: { from: { provider_id: string; model: string; error: string }; mode: string };
  memory?: string[]; memory_candidates?: MemoryCandidates;
}
export interface ChatMessage {
  id: string; conversation_id: string; client_msg_id: string | null; role: "user" | "assistant"; content: string;
  status: MessageStatus; error_code: string | null; language: string | null; modality?: "text" | "voice"; attachments: Attachment[];
  used: UsedInfo | null; flags: { cg1_masked?: boolean }; tokens: { in: number | null; out: number | null } | null;
  run_id: string | null; feedback: FeedbackKind | null; created_at: string;
}
export interface SendResult { message_id: string; assistant_message_id: string | null; run_id: string; duplicate: boolean; warnings: string[] }
export interface FallbackRequest {
  run_id: string; conversation_id: string; from: { provider_id: string; model: string }; to: { provider_id: string; model: string };
  reason: string; error: string; cost_ratio: number | null;
}

// ---------------------------------------------------------------- memory (Phase 3)
export type MemoryKind = "fact" | "preference" | "assumption" | "instruction" | "event" | "decision";
export type MemoryCategory = "personal" | "business" | "project" | "operational" | "knowledge";
export type MemoryStatus = "active" | "pending_review" | "outdated" | "superseded" | "deleted";
export type MemorySource = "user_explicit" | "user_implicit" | "task_result" | "document" | "web" | "feedback";
export interface MemoryItem {
  id: string; workspace_id: string; project_id: string | null; content: string; subject: string | null;
  type: "episodic" | "semantic" | "procedural"; category: MemoryCategory; kind: MemoryKind; status: MemoryStatus;
  source_type: MemorySource; source_ref: string | null; confidence: number; importance: number; valid_until: string | null;
  access_count: number; last_accessed_at: string | null; supersedes_id: string | null; created_at: string; updated_at: string;
}
export interface MemoryReviewItem extends MemoryItem { conflicts_with: MemoryItem | null }
export interface MemoryDetail extends MemoryItem { versions: MemoryItem[] }
export interface MemoryState {
  available: boolean; encrypted: boolean; locked_reason: string | null; vector_store: string | null;
  embedding_model: string | null; embedder: string | null;
}
export interface MemorySummary extends MemoryState {
  counts: Record<"active" | "pending_review" | "outdated" | "superseded" | "deleted", number>; last_written_at: string | null;
}
export interface MemoryCandidates { action: "forget" | "outdated"; query: string | null; ids: string[] }
