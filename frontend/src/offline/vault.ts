/**
 * The phone's offline cache (Phase 3M part 2): a snapshot of what the laptop allows the phone
 * to keep, and the outbox of things made offline. Both are sealed with the PIN-derived key.
 *
 * Wipe rules: 5 wrong PINs in a row, a revoked device, 30 days without contact with the
 * laptop, and «Выйти и стереть данные». A wiped cache is simply empty: it fills again at the
 * next sync with the laptop.
 */
import { deriveKey, newSalt, open, seal, WrongKey, type Sealed } from "./crypto";
import type { OutboxItem } from "./outbox";
import type { KvStore } from "./store";

export const MAX_WRONG_PINS = 5;
export const MAX_DAYS_WITHOUT_CONTACT = 30;
export const MIN_PIN_LENGTH = 6;
const DAY_MS = 86_400_000;
const CHECK = "jarvis-offline-v1";

export interface OfflineMessage {
  id: string;
  client_msg_id: string | null;
  role: "user" | "assistant";
  content: string;
  status: string;
  created_at: string;
}

export interface OfflineConversation {
  id: string;
  title: string | null;
  updated_at: string;
  messages: OfflineMessage[];
}

export interface OfflineTask {
  id: string;
  title: string;
  status: string;
  priority: string;
  deadline: string | null;
  client_task_id: string | null;
  created_at: string;
}

export interface OfflineMemory {
  id: string;
  content: string;
  kind: string;
  category: string;
  created_at: string;
}

export interface OfflineWorkspace {
  id: string;
  name: string;
  kind: string;
  color: string;
  conversations: OfflineConversation[];
  tasks: OfflineTask[];
  memory: OfflineMemory[] | null;
}

export interface OfflineSnapshot {
  generated_at: string;
  workspaces: OfflineWorkspace[];
}

interface Meta {
  salt: Uint8Array;
  wrongPins: number;
  lastContact: number | null;
}

type Raw = Record<string, unknown>;
const text = (value: unknown): string => (typeof value === "string" ? value : "");
const textOrNull = (value: unknown): string | null => (typeof value === "string" ? value : null);
const list = (value: unknown): Raw[] => (Array.isArray(value) ? (value as Raw[]) : []);

/**
 * Only known fields are kept, whatever the laptop sends: a workspace with client data is
 * dropped (the laptop leaves them out already; this is the second lock), and so is anything
 * that is not a chat text, a task, or an active memory entry (attachments, usage, audit, ...).
 */
export function sanitizeSnapshot(input: unknown): OfflineSnapshot {
  const raw = (input ?? {}) as Raw;
  return {
    generated_at: text(raw.generated_at),
    workspaces: list(raw.workspaces)
      .filter((ws) => !ws.contains_client_pii)
      .map((ws) => ({
        id: text(ws.id),
        name: text(ws.name),
        kind: text(ws.kind),
        color: text(ws.color),
        conversations: list(ws.conversations)
          .slice(0, 20)
          .map((c) => ({
            id: text(c.id),
            title: textOrNull(c.title),
            updated_at: text(c.updated_at),
            messages: list(c.messages)
              .filter((m) => m.role === "user" || m.role === "assistant")
              .map((m) => ({
                id: text(m.id),
                client_msg_id: textOrNull(m.client_msg_id),
                role: m.role as "user" | "assistant",
                content: text(m.content),
                status: text(m.status),
                created_at: text(m.created_at),
              })),
          })),
        tasks: list(ws.tasks).map((t) => ({
          id: text(t.id),
          title: text(t.title),
          status: text(t.status),
          priority: text(t.priority),
          deadline: textOrNull(t.deadline),
          client_task_id: textOrNull(t.client_task_id),
          created_at: text(t.created_at),
        })),
        memory:
          ws.memory === null
            ? null
            : list(ws.memory).map((m) => ({
                id: text(m.id),
                content: text(m.content),
                kind: text(m.kind),
                category: text(m.category),
                created_at: text(m.created_at),
              })),
      })),
  };
}

export type UnlockResult = "ok" | "wrong" | "wiped" | "empty";

export class OfflineVault {
  private key: CryptoKey | null = null;
  private chain: Promise<unknown> = Promise.resolve();
  private readonly now: () => number;
  private readonly iterations: number | undefined;

  constructor(
    private readonly kv: KvStore,
    options: { now?: () => number; iterations?: number } = {},
  ) {
    this.now = options.now ?? Date.now;
    this.iterations = options.iterations;
  }

  /** One change at a time: the outbox is read, changed and written back as a whole. */
  private serial<T>(work: () => Promise<T>): Promise<T> {
    const next = this.chain.then(work, work);
    this.chain = next.catch(() => undefined);
    return next;
  }

  get unlocked(): boolean {
    return this.key !== null;
  }

  private meta(): Promise<Meta | undefined> {
    return this.kv.get<Meta>("meta");
  }

  async hasCache(): Promise<boolean> {
    return (await this.kv.get("check")) !== undefined;
  }

  async lastContact(): Promise<number | null> {
    return (await this.meta())?.lastContact ?? null;
  }

  async wrongPins(): Promise<number> {
    return (await this.meta())?.wrongPins ?? 0;
  }

  /** Online, after the laptop accepted the PIN: open the cache, or start a new one (first use,
   *  or the PIN was changed and the old cache can no longer be opened: it is wiped). */
  useOnlinePin(pin: string): Promise<void> {
    return this.serial(async () => {
      const meta = await this.meta();
      const check = await this.kv.get<Sealed>("check");
      if (meta && check) {
        const key = await deriveKey(pin, meta.salt, this.iterations);
        try {
          await open(key, check, "check");
          this.key = key;
          await this.kv.set("meta", { ...meta, wrongPins: 0 });
          return;
        } catch (error) {
          if (!(error instanceof WrongKey)) throw error;
        }
      }
      await this.kv.clear();
      const salt = newSalt();
      const key = await deriveKey(pin, salt, this.iterations);
      await this.kv.set("meta", { salt, wrongPins: 0, lastContact: this.now() } satisfies Meta);
      await this.kv.set("check", await seal(key, CHECK, "check"));
      this.key = key;
    });
  }

  /** Offline: the PIN is checked against the cache itself. After 5 wrong PINs in a row the
   *  cache is wiped; the counter survives reloads. */
  unlockOffline(pin: string): Promise<UnlockResult> {
    return this.serial(async () => {
      const meta = await this.meta();
      const check = await this.kv.get<Sealed>("check");
      if (!meta || !check) return "empty";
      const key = await deriveKey(pin, meta.salt, this.iterations);
      try {
        await open(key, check, "check");
      } catch (error) {
        if (!(error instanceof WrongKey)) throw error;
        const wrongPins = meta.wrongPins + 1;
        if (wrongPins >= MAX_WRONG_PINS) {
          await this.wipeNow();
          return "wiped";
        }
        await this.kv.set("meta", { ...meta, wrongPins });
        return "wrong";
      }
      this.key = key;
      await this.kv.set("meta", { ...meta, wrongPins: 0 });
      return "ok";
    });
  }

  lock(): void {
    this.key = null;
  }

  private async wipeNow(): Promise<void> {
    this.key = null;
    await this.kv.clear();
  }

  wipe(): Promise<void> {
    return this.serial(() => this.wipeNow());
  }

  /** 30 days without contact with the laptop: the cache is wiped before anything is shown. */
  expireIfStale(): Promise<boolean> {
    return this.serial(async () => {
      const last = (await this.meta())?.lastContact;
      if (last == null || this.now() - last <= MAX_DAYS_WITHOUT_CONTACT * DAY_MS) return false;
      await this.wipeNow();
      return true;
    });
  }

  markContact(): Promise<void> {
    return this.serial(async () => {
      const meta = await this.meta();
      if (meta) await this.kv.set("meta", { ...meta, lastContact: this.now() });
    });
  }

  private requireKey(): CryptoKey {
    if (!this.key) throw new Error("The offline cache is locked");
    return this.key;
  }

  saveSnapshot(snapshot: unknown): Promise<OfflineSnapshot> {
    return this.serial(async () => {
      const clean = sanitizeSnapshot(snapshot);
      await this.kv.set("snapshot", await seal(this.requireKey(), clean, "snapshot"));
      return clean;
    });
  }

  async snapshot(): Promise<OfflineSnapshot | null> {
    const sealed = await this.kv.get<Sealed>("snapshot");
    return sealed ? open<OfflineSnapshot>(this.requireKey(), sealed, "snapshot") : null;
  }

  private async readOutbox(): Promise<OutboxItem[]> {
    const sealed = await this.kv.get<Sealed>("outbox");
    return sealed ? open<OutboxItem[]>(this.requireKey(), sealed, "outbox") : [];
  }

  outbox(): Promise<OutboxItem[]> {
    return this.serial(() => this.readOutbox());
  }

  updateOutbox(change: (items: OutboxItem[]) => OutboxItem[]): Promise<OutboxItem[]> {
    return this.serial(async () => {
      const next = change(await this.readOutbox());
      await this.kv.set("outbox", await seal(this.requireKey(), next, "outbox"));
      return next;
    });
  }
}
