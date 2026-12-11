import { describe, expect, it } from "vitest";
import { ApiError } from "../api/client";
import { flush, makeItem, NotQueueable, reconcile, type NewItem, type OutboxItem } from "./outbox";
import { MemoryKv } from "./store";
import { OfflineVault, type OfflineSnapshot } from "./vault";

const message = (content: string): OutboxItem =>
  makeItem({ kind: "chat_message", conversation_id: "c1", content, workspace_id: "ws1" });
const task = (title: string): OutboxItem => makeItem({ kind: "task", title, workspace_id: "ws1" });

/** A fake laptop: remembers what arrived by client id, like the real one (exactly once). */
function laptop() {
  const received: string[] = [];
  const ids = new Set<string>();
  let down = false;
  let failNext: ApiError | null = null;
  return {
    received,
    setDown: (value: boolean) => (down = value),
    failOnce: (error: ApiError) => (failNext = error),
    async send(item: OutboxItem) {
      if (down) throw new ApiError(0, "network", "Network error");
      if (failNext) {
        const error = failNext;
        failNext = null;
        throw error;
      }
      if (ids.has(item.id)) return; // a repeat: nothing new happens
      ids.add(item.id);
      received.push(item.kind === "task" ? item.title : item.content);
    },
  };
}

function store(items: OutboxItem[]) {
  const state = { items: [...items] };
  return {
    state,
    update: async (id: string, change: Partial<OutboxItem>) => {
      state.items = state.items.map((i) => (i.id === id ? ({ ...i, ...change } as OutboxItem) : i));
    },
  };
}

describe("outbox", () => {
  it("sends in the order things were made", async () => {
    const box = store([message("первое"), task("второе"), message("третье")]);
    const remote = laptop();
    expect(await flush(box.state.items, remote.send, box.update)).toEqual({ sent: 3, stopped: false });
    expect(remote.received).toEqual(["первое", "второе", "третье"]);
    expect(box.state.items.map((i) => i.status)).toEqual(["sent", "sent", "sent"]);
  });

  it("a lost connection stops the round; the rest goes next time, nothing twice", async () => {
    const box = store([message("1"), message("2"), message("3")]);
    const remote = laptop();
    remote.failOnce(new ApiError(0, "network", "Network error"));
    expect(await flush(box.state.items, remote.send, box.update)).toEqual({ sent: 0, stopped: true });
    expect(box.state.items.every((i) => i.status === "queued")).toBe(true);
    await flush(box.state.items, remote.send, box.update);
    await flush(box.state.items, remote.send, box.update); // a second round sends nothing again
    expect(remote.received).toEqual(["1", "2", "3"]);
  });

  it("exactly once even when the answer was lost and the item is sent again", async () => {
    const item = message("один раз");
    const remote = laptop();
    await remote.send(item); // arrived, but the phone never heard back
    const box = store([item]);
    await flush(box.state.items, remote.send, box.update);
    expect(remote.received).toEqual(["один раз"]);
    expect(box.state.items[0].status).toBe("sent");
  });

  it("an item the laptop refuses for good is marked failed and the rest still go", async () => {
    const box = store([message("в удалённый разговор"), task("дальше")]);
    const remote = laptop();
    remote.failOnce(new ApiError(404, "not_found", "Conversation not found"));
    await flush(box.state.items, remote.send, box.update);
    expect(box.state.items.map((i) => [i.status, i.error])).toEqual([["failed", "not_found"], ["sent", undefined]]);
  });

  it.each([
    [401, "unauthorized"],
    [423, "locked"],
    [409, "kill_switch_active"],
    [503, "internal_error"],
  ])("waits instead of failing on %s %s", async (status, code) => {
    const box = store([message("подождёт")]);
    const remote = laptop();
    remote.failOnce(new ApiError(status, code, code));
    expect((await flush(box.state.items, remote.send, box.update)).stopped).toBe(true);
    expect(box.state.items[0].status).toBe("queued");
  });

  it.each(["approval", "emergency_stop", "settings", "pin", "device_revoke", "memory_edit"])("never queues %s", (kind) => {
    expect(() => makeItem({ kind, title: "x", workspace_id: "ws1" } as unknown as NewItem & { workspace_id: string })).toThrow(NotQueueable);
  });

  it("each item gets its own ULID", () => {
    const a = message("a");
    const b = message("b");
    expect(a.id).toMatch(/^[0-9A-HJKMNP-TV-Z]{26}$/);
    expect(a.id).not.toBe(b.id);
  });

  it("a sent message becomes «ответ получен» once its reply is in the snapshot", () => {
    const sent = { ...message("Вопрос"), status: "sent" as const };
    const pending = { ...message("Без ответа"), status: "sent" as const };
    const snapshot: OfflineSnapshot = {
      generated_at: "",
      workspaces: [
        {
          id: "ws1", name: "", kind: "", color: "", tasks: [], memory: [],
          conversations: [
            {
              id: "c1", title: null, updated_at: "",
              messages: [
                { id: "u1", client_msg_id: sent.id, role: "user", content: "Вопрос", status: "done", created_at: "" },
                { id: "a1", client_msg_id: null, role: "assistant", content: "Ответ", status: "done", created_at: "" },
                { id: "u2", client_msg_id: pending.id, role: "user", content: "Без ответа", status: "done", created_at: "" },
              ],
            },
          ],
        },
      ],
    };
    expect(reconcile([sent, pending], snapshot).map((i) => i.status)).toEqual(["answered", "sent"]);
  });

  it("the outbox is kept encrypted and survives a reload", async () => {
    const kv = new MemoryKv();
    const v = new OfflineVault(kv, { iterations: 1_000 });
    await v.useOnlinePin("482915");
    await v.updateOutbox((items) => [...items, task("Купить хлеб")]);
    expect(JSON.stringify([...kv.values.entries()])).not.toContain("хлеб");
    const later = new OfflineVault(kv, { iterations: 1_000 });
    await later.unlockOffline("482915");
    expect((await later.outbox()).map((i) => i.kind === "task" && i.title)).toEqual(["Купить хлеб"]);
  });
});
