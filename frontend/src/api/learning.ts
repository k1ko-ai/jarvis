/** L-1 learning (D-54, D-62): the cards «Принять / Отклонить», «Разобрать сейчас», the learning limit. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "./client";

export type ProposalStatus = "pending" | "accepted" | "rejected" | "rolled_back" | "expired";
export type SignalKind = "thumbs_up" | "thumbs_down" | "correction" | "chat_correction";

export interface Evidence { id: string; kind: SignalKind; message_id: string; conversation_id: string; created_at: string }

export interface Proposal {
  id: string;
  kind: string;
  status: ProposalStatus;
  title: string;
  rule: string;
  reason: string;
  before: string;
  after: string;
  risk: "low" | "medium" | "high";
  evidence: Evidence[];
  memory_item_id: string | null;
  created_at: string;
  decided_at: string | null;
  expires_at: string;
}

export type RunStatus = "running" | "ok" | "no_signals" | "daily_cap" | "limit_reached" | "no_model" | "failed";

export interface LearningRun {
  id: string; trigger: "nightly" | "manual"; status: RunStatus; started_at: string; finished_at: string | null;
  signals: number; proposals: number; cost_usd: number; error_code: string | null;
}

export interface LearningStatus {
  enabled: boolean;
  hour: number;
  limit: { limit_usd: number; spent_usd: number; state: "ok" | "exceeded" };
  pending: number;
  last_run: LearningRun | null;
}

export const LEARNING_KEY = ["learning"];

export function useLearningStatus() {
  return useQuery({ queryKey: [...LEARNING_KEY, "status"], queryFn: () => api<LearningStatus>("/learning/status") });
}

export function useProposals(list: "pending" | "decided") {
  return useQuery({
    queryKey: [...LEARNING_KEY, "proposals", list],
    queryFn: () => api<{ items: Proposal[] }>(`/learning/proposals?status=${list}`),
  });
}

function useRefresh() {
  const queryClient = useQueryClient();
  return () => {
    void queryClient.invalidateQueries({ queryKey: LEARNING_KEY });
    void queryClient.invalidateQueries({ queryKey: ["memory"] });
    void queryClient.invalidateQueries({ queryKey: ["audit"] });
  };
}

export function useDecide() {
  const refresh = useRefresh();
  return useMutation({
    mutationFn: ({ id, action }: { id: string; action: "accept" | "reject" | "rollback" }) =>
      api<Proposal>(`/learning/proposals/${id}/${action}`, { method: "POST" }),
    onSuccess: refresh,
  });
}

export function useRunNow() {
  const refresh = useRefresh();
  return useMutation({
    mutationFn: () => api<{ run: LearningRun } & Omit<LearningStatus, "last_run">>("/learning/run", { method: "POST" }),
    onSuccess: refresh,
  });
}

export function useSaveLearningSettings() {
  const refresh = useRefresh();
  return useMutation({
    mutationFn: (body: Partial<{ enabled: boolean; hour: number; monthly_limit_usd: number }>) =>
      api<LearningStatus>("/learning/settings", { method: "PUT", body }),
    onSuccess: refresh,
  });
}
