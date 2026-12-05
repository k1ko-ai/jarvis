import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import type { FallbackRequest } from "../api/types";
import { useToast } from "../components/Toasts";
import { subscribeLive } from "../ws/liveBus";

export interface LiveRun {
  text: string;
  tools: { tool: string; status: string }[];
  fallbackTo?: string;
}

/** Streamed state of runs in one conversation, fed by WS chat.* events. Persisted messages
 * stay the source of truth: on chat.done the message list is refetched. The caller mounts
 * one instance per conversation (React key), so switching conversations starts clean. */
export function useChatLive(conversationId: string | null) {
  const queryClient = useQueryClient();
  const toast = useToast();
  const { t } = useTranslation();
  const [runs, setRuns] = useState<Record<string, LiveRun>>({});
  const [fallback, setFallback] = useState<FallbackRequest | null>(null);

  useEffect(() => {
    return subscribeLive((event) => {
      if (event.type === "notification") {
        const code = String(event.code ?? "");
        // cg1_masked is shown from the POST response (warnings), so it is not repeated here.
        if (code === "budget_warning") toast.show(t("chat.budgetWarning", { text: String(event.text ?? "") }));
        return;
      }
      if (!event.type.startsWith("chat.") || event.conversation_id !== conversationId) return;
      const runId = String(event.run_id ?? "");
      const update = (change: (run: LiveRun) => LiveRun) =>
        setRuns((all) => ({ ...all, [runId]: change(all[runId] ?? { text: "", tools: [] }) }));
      switch (event.type) {
        case "chat.delta":
          update((run) => ({ ...run, text: run.text + String(event.text ?? "") }));
          break;
        case "chat.tool":
          update((run) => ({
            ...run,
            tools: [...run.tools.filter((x) => x.tool !== event.tool), { tool: String(event.tool), status: String(event.status) }],
          }));
          break;
        case "chat.fallback_request":
          setFallback(event as unknown as FallbackRequest);
          break;
        case "chat.fallback_used": {
          const to = event.to as { provider_id: string; model: string } | undefined;
          update((run) => ({ ...run, fallbackTo: to ? `${to.provider_id} · ${to.model}` : undefined }));
          setFallback((current) => (current?.run_id === runId ? null : current));
          break;
        }
        case "chat.done":
          setFallback((current) => (current?.run_id === runId ? null : current));
          void Promise.all([
            queryClient.invalidateQueries({ queryKey: ["messages"] }),
            queryClient.invalidateQueries({ queryKey: ["conversations"] }),
          ]).then(() =>
            setRuns((all) => {
              const rest = { ...all };
              delete rest[runId];
              return rest;
            }),
          );
          break;
      }
    });
  }, [conversationId, queryClient, toast, t]);

  return { runs, fallback, dismissFallback: () => setFallback(null) };
}
