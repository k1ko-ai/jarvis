import { describe, expect, it } from "vitest";
import { PBKDF2_ITERATIONS, deriveKey, newSalt, open, seal, WrongKey } from "./crypto";
import { makeItem } from "./outbox";
import { MemoryKv } from "./store";
import { MAX_WRONG_PINS, OfflineVault, sanitizeSnapshot } from "./vault";

const PIN = "482915"; // synthetic
const FAST = { iterations: 1_000 }; // the real 600 000 make each test take a second

const snapshot = {
  generated_at: "2026-12-10T10:00:00Z",
  workspaces: [
    {
      id: "ws1",
      name: "Личное",
      kind: "personal",
      color: "#3b82f6",
      conversations: [
        {
          id: "c1",
          title: "Чай",
          updated_at: "2026-12-10T09:00:00Z",
          messages: [
            { id: "m1", client_msg_id: "01J0000000000000000000001", role: "user", content: "Какой чай купить?", status: "done", created_at: "x", attachments: [{ name: "passport.jpg" }] },
            { id: "m2", client_msg_id: null, role: "assistant", content: "Зелёный.", status: "done", created_at: "x", tokens: { in: 1, out: 2 } },
            { id: "m3", client_msg_id: null, role: "system", content: "internal", status: "done", created_at: "x" },
          ],
        },
      ],
      tasks: [{ id: "t1", title: "Купить чай", status: "inbox", priority: "normal", deadline: null, client_task_id: null, created_at: "x", description: "секретная заметка" }],
      memory: [{ id: "k1", content: "Любимый чай зелёный", kind: "preference", category: "personal", created_at: "x", source_ref: "msg:1" }],
    },
    { id: "ws2", name: "Клиент Синтетик", kind: "company", color: "#000", contains_client_pii: true, conversations: [], tasks: [{ id: "t2", title: "Договор" }], memory: [] },
  ],
};

function vault(kv = new MemoryKv(), now = () => Date.parse("2026-12-10T10:00:00Z")) {
  return { kv, vault: new OfflineVault(kv, { ...FAST, now }) };
}

describe("encryption", () => {
  it("uses 600 000 PBKDF2 iterations by default", () => {
    expect(PBKDF2_ITERATIONS).toBe(600_000);
  });

  it("a wrong PIN cannot read a record, and a record cannot be read under another name", async () => {
    const salt = newSalt();
    const key = await deriveKey(PIN, salt, 1_000);
    const sealed = await seal(key, { secret: "Любимый чай зелёный" }, "snapshot");
    await expect(open(await deriveKey("482916", salt, 1_000), sealed, "snapshot")).rejects.toBeInstanceOf(WrongKey);
    await expect(open(key, sealed, "outbox")).rejects.toBeInstanceOf(WrongKey);
    expect(await open(key, sealed, "snapshot")).toEqual({ secret: "Любимый чай зелёный" });
  });

  it("nothing readable is stored: no text of the cache appears in storage", async () => {
    const { kv, vault: v } = vault();
    await v.useOnlinePin(PIN);
    await v.saveSnapshot(snapshot);
    const stored = new TextDecoder().decode(
      new Uint8Array([...kv.values.values()].flatMap((value) => Object.values(value as object).flatMap((part) => (part instanceof Uint8Array ? [...part] : [])))),
    );
    expect(stored).not.toContain("чай");
    expect(JSON.stringify([...kv.values.entries()])).not.toMatch(/чай|Личное/);
  });
});

describe("what is cached", () => {
  it("never keeps a client-data workspace, attachments, usage or extra fields", () => {
    const clean = sanitizeSnapshot(snapshot);
    const text = JSON.stringify(clean);
    expect(clean.workspaces.map((w) => w.id)).toEqual(["ws1"]);
    expect(text).not.toMatch(/Синтетик|Договор|passport|tokens|секретная|source_ref|internal/);
    expect(clean.workspaces[0].conversations[0].messages.map((m) => m.role)).toEqual(["user", "assistant"]);
  });

  it("keeps at most 20 conversations per workspace", () => {
    const many = { workspaces: [{ ...snapshot.workspaces[0], conversations: Array.from({ length: 25 }, (_, i) => ({ id: `c${i}`, messages: [] })) }] };
    expect(sanitizeSnapshot(many).workspaces[0].conversations).toHaveLength(20);
  });

  it("round-trips the snapshot with the right PIN", async () => {
    const { kv } = vault();
    const first = new OfflineVault(kv, FAST);
    await first.useOnlinePin(PIN);
    await first.saveSnapshot(snapshot);
    const later = new OfflineVault(kv, FAST); // the app was closed and opened offline
    expect(await later.unlockOffline(PIN)).toBe("ok");
    expect((await later.snapshot())?.workspaces[0].memory?.[0].content).toBe("Любимый чай зелёный");
  });
});

describe("wipe rules", () => {
  it(`wipes after ${MAX_WRONG_PINS} wrong PINs in a row, counted across reloads`, async () => {
    const { kv } = vault();
    const v = new OfflineVault(kv, FAST);
    await v.useOnlinePin(PIN);
    await v.saveSnapshot(snapshot);
    for (let i = 1; i < MAX_WRONG_PINS; i++) {
      expect(await new OfflineVault(kv, FAST).unlockOffline("000000")).toBe("wrong");
    }
    expect(await new OfflineVault(kv, FAST).unlockOffline("000000")).toBe("wiped");
    expect(kv.values.size).toBe(0);
    expect(await new OfflineVault(kv, FAST).unlockOffline(PIN)).toBe("empty");
  });

  it("a right PIN resets the wrong-PIN counter", async () => {
    const { kv, vault: v } = vault();
    await v.useOnlinePin(PIN);
    for (let i = 1; i < MAX_WRONG_PINS; i++) await v.unlockOffline("000000");
    expect(await v.unlockOffline(PIN)).toBe("ok");
    expect(await v.wrongPins()).toBe(0);
    expect(kv.values.size).toBeGreaterThan(0);
  });

  it("wipes after 30 days without contact with the laptop, not before", async () => {
    let now = Date.parse("2026-12-10T10:00:00Z");
    const kv = new MemoryKv();
    const v = new OfflineVault(kv, { ...FAST, now: () => now });
    await v.useOnlinePin(PIN);
    await v.saveSnapshot(snapshot);
    now += 29 * 86_400_000;
    expect(await v.expireIfStale()).toBe(false);
    await v.markContact(); // the laptop was reached: the 30 days start again
    now += 29 * 86_400_000;
    expect(await v.expireIfStale()).toBe(false);
    now += 2 * 86_400_000;
    expect(await v.expireIfStale()).toBe(true);
    expect(kv.values.size).toBe(0);
  });

  it("wipe() (sign out, revoked device) removes everything and locks", async () => {
    const { kv, vault: v } = vault();
    await v.useOnlinePin(PIN);
    await v.updateOutbox((items) => [...items, makeItem({ kind: "task", title: "Купить хлеб", workspace_id: "ws1" })]);
    await v.wipe();
    expect(kv.values.size).toBe(0);
    expect(v.unlocked).toBe(false);
  });

  it("a changed PIN starts a new cache: the old one cannot be opened anyway", async () => {
    const { kv, vault: v } = vault();
    await v.useOnlinePin(PIN);
    await v.saveSnapshot(snapshot);
    await v.useOnlinePin("123456");
    expect(await v.snapshot()).toBeNull();
    expect(await new OfflineVault(kv, FAST).unlockOffline(PIN)).toBe("wrong");
  });

  it("the key is gone after lock(): nothing can be read until the PIN is entered again", async () => {
    const { vault: v } = vault();
    await v.useOnlinePin(PIN);
    await v.saveSnapshot(snapshot);
    v.lock();
    await expect(v.snapshot()).rejects.toThrow(/locked/);
  });
});
