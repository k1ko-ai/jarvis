/**
 * The phone's outbox (Phase 3M part 2): only new chat messages and new tasks wait for the laptop.
 * Each carries a ULID made on the phone (client_msg_id / client_task_id), so sending it again
 * after a lost answer changes nothing on the laptop: delivery is exactly once. Items are sent in
 * the order they were made; a network error stops the round and the rest wait for the next one.
 *
 * Never queued: approvals, Emergency Stop, settings, PIN, devices, memory edits, anything above
 * L1. Offline those buttons say «нужна связь с ноутбуком».
 */
import { ApiError } from "../api/client";
import { ulid } from "./ulid";
import type { OfflineSnapshot } from "./vault";

export type OutboxStatus = "queued" | "sent" | "answered" | "failed";

interface Base {
  id: string; // the ULID sent as client_msg_id / client_task_id
  workspace_id: string;
  created_at: string;
  status: OutboxStatus;
  error?: string;
}

export interface QueuedMessage extends Base {
  kind: "chat_message";
  conversation_id: string;
  content: string;
}

export interface QueuedTask extends Base {
  kind: "task";
  title: string;
}

export type OutboxItem = QueuedMessage | QueuedTask;
export type NewItem = Omit<QueuedMessage, keyof Base> | Omit<QueuedTask, keyof Base>;

export const QUEUEABLE: ReadonlySet<string> = new Set(["chat_message", "task"]);

export class NotQueueable extends Error {
  constructor(kind: string) {
    super(`"${kind}" needs the laptop and is never queued`);
  }
}

export function makeItem(item: NewItem & { workspace_id: string }, now: Date = new Date()): OutboxItem {
  if (!QUEUEABLE.has(item.kind)) throw new NotQueueable(item.kind);
  if (item.kind === "chat_message" && !item.content.trim()) throw new Error("empty message");
  if (item.kind === "task" && !item.title.trim()) throw new Error("empty task");
  return { ...item, id: ulid(now.getTime()), created_at: now.toISOString(), status: "queued" } as OutboxItem;
}

export type SendResult = "sent" | { failed: string } | "stop";
export type Sender = (item: OutboxItem) => Promise<void>;

/** One item: delivered, refused by the laptop for good, or not reachable now (stop the round). */
export async function sendOne(item: OutboxItem, send: Sender): Promise<SendResult> {
  try {
    await send(item);
    return "sent";
  } catch (error) {
    if (error instanceof ApiError) {
      // network, session gone, locked, Emergency Stop, rate limit, server trouble: try again later
      if (error.status === 0 || error.status === 401 || error.status === 423 || error.status === 429 || error.status >= 500)
        return "stop";
      if (error.code === "kill_switch_active") return "stop";
      return { failed: error.code };
    }
    return "stop";
  }
}

/**
 * Sends the queued items in order. ``update`` persists each change before the next item is
 * sent, so a reload in the middle never sends an item twice and never loses one.
 */
export async function flush(
  items: readonly OutboxItem[],
  send: Sender,
  update: (id: string, change: Partial<OutboxItem>) => Promise<void>,
): Promise<{ sent: number; stopped: boolean }> {
  let sent = 0;
  for (const item of items) {
    if (item.status !== "queued") continue;
    const result = await sendOne(item, send);
    if (result === "stop") return { sent, stopped: true };
    if (result === "sent") {
      sent += 1;
      await update(item.id, { status: "sent" });
    } else {
      await update(item.id, { status: "failed", error: result.failed });
    }
  }
  return { sent, stopped: false };
}

/** After a sync: a sent message whose reply is in the snapshot is «ответ получен»; items older
 *  than a week that are done are dropped. */
export function reconcile(items: readonly OutboxItem[], snapshot: OfflineSnapshot | null, now: Date = new Date()): OutboxItem[] {
  const answered = new Set<string>();
  for (const ws of snapshot?.workspaces ?? []) {
    for (const c of ws.conversations) {
      c.messages.forEach((m, i) => {
        const reply = c.messages.slice(i + 1).find((next) => next.role === "assistant");
        if (m.role === "user" && m.client_msg_id && reply && reply.status === "done") answered.add(m.client_msg_id);
      });
    }
  }
  const weekAgo = now.getTime() - 7 * 86_400_000;
  return items
    .map((item) => (item.kind === "chat_message" && item.status === "sent" && answered.has(item.id) ? { ...item, status: "answered" as const } : item))
    .filter((item) => item.status === "queued" || item.status === "failed" || Date.parse(item.created_at) > weekAgo);
}
