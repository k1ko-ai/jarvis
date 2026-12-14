/** Phase 2 API: conversations, messages, runs, uploads, providers, model roles, budget. */

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useWorkspace } from "../workspace/WorkspaceProvider";
import { ApiError, api, getSessionToken } from "./client";
import type {
  Agent, Attachment, ChatMessage, Conversation, FeedbackKind, FallbackPolicy, ModelRole, Page, Provider,
  ProviderKind, ProvidersStatus, SendResult, TestResult, UsageRow, Budget,
} from "./types";

// ---------------------------------------------------------------- chat

export function useConversations() {
  const { current } = useWorkspace();
  return useQuery({
    queryKey: ["conversations", current?.id],
    queryFn: () => api<Page<Conversation>>("/conversations", { workspaceId: current?.id }),
    enabled: Boolean(current),
  });
}

export function useMessages(conversationId: string | null) {
  const { current } = useWorkspace();
  return useQuery({
    queryKey: ["messages", current?.id, conversationId],
    queryFn: () => api<Page<ChatMessage>>(`/conversations/${conversationId}/messages`, { workspaceId: current?.id }),
    enabled: Boolean(current && conversationId),
  });
}

export function useAgents() {
  return useQuery({ queryKey: ["agents"], queryFn: () => api<{ items: Agent[] }>("/agents"), staleTime: 60_000 });
}

export function createConversation(workspaceId: string | undefined, title?: string) {
  return api<Conversation>("/conversations", { method: "POST", body: title ? { title } : {}, workspaceId });
}

export function renameConversation(workspaceId: string | undefined, id: string, title: string) {
  return api<Conversation>(`/conversations/${id}`, { method: "PATCH", body: { title }, workspaceId });
}

export function deleteConversation(workspaceId: string | undefined, id: string) {
  return api<void>(`/conversations/${id}`, { method: "DELETE", workspaceId });
}

/** Client-generated id: a re-send of the same message is de-duplicated by the server (D-08 outbox). */
export function newClientMsgId(): string {
  const bytes = new Uint8Array(12);
  crypto.getRandomValues(bytes);
  return "c" + Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
}

export function sendMessage(
  workspaceId: string | undefined, conversationId: string, content: string, attachments: string[], clientMsgId: string,
  modality: "text" | "voice" = "text",
) {
  return api<SendResult>(`/conversations/${conversationId}/messages`, {
    method: "POST", workspaceId, body: { client_msg_id: clientMsgId, content, attachments, modality },
  });
}

export const cancelRun = (runId: string) => api<{ cancelled: boolean }>(`/runs/${runId}/cancel`, { method: "POST" });
export const answerFallback = (runId: string, decision: "once" | "session" | "no") =>
  api<{ decision: string }>(`/runs/${runId}/fallback`, { method: "POST", body: { decision } });
export const retryMessage = (workspaceId: string | undefined, messageId: string) =>
  api<{ run_id: string; assistant_message_id: string }>(`/messages/${messageId}/retry`, { method: "POST", workspaceId });
export const sendFeedback = (
  workspaceId: string | undefined, messageId: string, kind: FeedbackKind, extra: { comment?: string; corrected_text?: string } = {},
) => api<{ id: string }>(`/messages/${messageId}/feedback`, { method: "POST", workspaceId, body: { kind, ...extra } });

/** Raw-body upload (D-12): the file name travels percent-encoded in X-File-Name. */
export async function uploadFile(workspaceId: string | undefined, file: File): Promise<Attachment> {
  const headers: Record<string, string> = {
    Accept: "application/json", "Content-Type": "application/octet-stream", "X-File-Name": encodeURIComponent(file.name),
  };
  const token = getSessionToken();
  if (token) headers.Authorization = `Bearer ${token}`;
  if (workspaceId) headers["X-Workspace-Id"] = workspaceId;
  let response: Response;
  try {
    response = await fetch("/api/v1/uploads", { method: "POST", headers, body: file });
  } catch {
    throw new ApiError(0, "network", "Network error");
  }
  const payload = (await response.json().catch(() => null)) as
    | (Attachment & { error?: { code: string; message: string } })
    | null;
  if (!response.ok) throw new ApiError(response.status, payload?.error?.code ?? "internal_error", payload?.error?.message ?? "");
  return payload as Attachment;
}

// ---------------------------------------------------------------- providers and roles

export function useProviders() {
  return useQuery({ queryKey: ["providers"], queryFn: () => api<Page<Provider>>("/providers") });
}

export function useProvidersStatus() {
  return useQuery({ queryKey: ["providers-status"], queryFn: () => api<ProvidersStatus>("/providers/status"), refetchInterval: 60_000 });
}

export function useModelRoles() {
  return useQuery({ queryKey: ["model-roles"], queryFn: () => api<{ items: ModelRole[] }>("/model-roles") });
}

export function useUsage(period: "day" | "month") {
  return useQuery({
    queryKey: ["usage", period],
    queryFn: () => api<{ items: UsageRow[]; budgets: Budget[] }>(`/usage?period=${period}&group_by=provider`),
  });
}

export function useGlobalBudget() {
  return useQuery({ queryKey: ["budget"], queryFn: () => api<{ monthly_budget_usd: number | null }>("/usage/budget") });
}

export interface NewProvider {
  id: string; kind: ProviderKind; display_name: string; base_url?: string | null; api_key?: string; monthly_budget_usd?: number | null;
}

export interface RoleUpdate {
  provider_id: string | null; model: string | null; fallback_provider_id: string | null; fallback_model: string | null;
  fallback_policy: FallbackPolicy; params?: Record<string, unknown>;
}

const PROVIDER_KEYS = [["providers"], ["providers-status"], ["model-roles"], ["usage"], ["budget"]];

/** Any provider/role/budget change refreshes every view of that data. */
export function useProviderMutation<TVars, TResult = unknown>(run: (vars: TVars) => Promise<TResult>) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: run,
    onSettled: () => Promise.all(PROVIDER_KEYS.map((key) => queryClient.invalidateQueries({ queryKey: key }))),
  });
}

export const providerApi = {
  create: (body: NewProvider) => api<Provider>("/providers", { method: "POST", body }),
  update: (id: string, body: Record<string, unknown>) => api<Provider>(`/providers/${id}`, { method: "PATCH", body }),
  remove: (id: string) => api<void>(`/providers/${id}`, { method: "DELETE" }),
  setKey: (id: string, apiKey: string) => api<void>(`/providers/${id}/key`, { method: "PUT", body: { api_key: apiKey } }),
  deleteKey: (id: string) => api<void>(`/providers/${id}/key`, { method: "DELETE" }),
  test: (id: string) => api<TestResult>(`/providers/${id}/test`, { method: "POST" }),
  saveRoles: (roles: Record<string, RoleUpdate>) => api<{ items: ModelRole[] }>("/model-roles", { method: "PUT", body: roles }),
  saveBudget: (value: number | null) => api<{ monthly_budget_usd: number | null }>("/usage/budget", { method: "PUT", body: { monthly_budget_usd: value } }),
};
