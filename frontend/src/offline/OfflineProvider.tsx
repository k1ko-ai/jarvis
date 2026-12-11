/**
 * Offline mode on this device (Phase 3M part 2): on/off, why it is not available, the decrypted
 * snapshot and outbox while unlocked, and the sync with the laptop while signed in.
 */
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { api } from "../api/client";
import { isIosBrowserTab } from "../lib/ios";
import { platform } from "../platform";
import { cryptoAvailable } from "./crypto";
import { flush, makeItem, reconcile, type NewItem, type OutboxItem } from "./outbox";
import { IndexedDbKv, indexedDbAvailable } from "./store";
import { MIN_PIN_LENGTH, OfflineVault, type OfflineSnapshot, type UnlockResult } from "./vault";

const PREF = "offline_cache";
const SYNC_EVERY_MS = 2 * 60_000;

export type OfflineSupport = "ok" | "no_storage" | "ios_tab";

export interface OfflineApi {
  support: OfflineSupport;
  enabled: boolean;
  /** Length of the PIN typed in this session (null until one is typed): a short PIN = no cache. */
  pinLength: number | null;
  /** Unlocked and holding data: what the offline screens show. */
  snapshot: OfflineSnapshot | null;
  outbox: OutboxItem[];
  syncedAt: string | null;
  enable(pin: string): Promise<void>;
  disable(): Promise<void>;
  /** After the laptop accepted a PIN (sign-in, unlock, new PIN). */
  rememberPin(pin: string): void;
  hasCache(): Promise<boolean>;
  unlockOffline(pin: string): Promise<UnlockResult>;
  lock(): void;
  wipe(): Promise<void>;
  expireIfStale(): Promise<boolean>;
  queue(item: NewItem & { workspace_id: string }): Promise<void>;
  /** Signed in and the laptop answers: send the outbox, then fetch a fresh snapshot. */
  sync(): Promise<void>;
}

const OfflineContext = createContext<OfflineApi | null>(null);

function detectSupport(): OfflineSupport {
  if (!indexedDbAvailable() || !cryptoAvailable()) return "no_storage";
  // iPhone: Safari tabs may lose site data after 7 days without use; the Home Screen app keeps it.
  if (isIosBrowserTab()) return "ios_tab";
  return "ok";
}

export function OfflineProvider({ children, vault: given }: { children: ReactNode; vault?: OfflineVault }) {
  const [support] = useState(detectSupport);
  const vault = useMemo(() => given ?? new OfflineVault(new IndexedDbKv()), [given]);
  const [enabled, setEnabled] = useState(() => platform.readPreference(PREF) === "on");
  const [pinLength, setPinLength] = useState<number | null>(null);
  const [snapshot, setSnapshot] = useState<OfflineSnapshot | null>(null);
  const [outbox, setOutbox] = useState<OutboxItem[]>([]);
  const [syncedAt, setSyncedAt] = useState<string | null>(null);
  const syncing = useRef(false);
  const syncLater = useRef<() => Promise<void>>(async () => undefined);

  const usable = enabled && support === "ok";

  const load = useCallback(async () => {
    if (!vault.unlocked) return;
    const [snap, items] = await Promise.all([vault.snapshot(), vault.outbox()]);
    setSnapshot(snap);
    setSyncedAt(snap?.generated_at || null);
    setOutbox(items);
  }, [vault]);

  const clearView = useCallback(() => {
    setSnapshot(null);
    setOutbox([]);
    setSyncedAt(null);
  }, []);

  const rememberPin = useCallback(
    (pin: string) => {
      setPinLength(pin.length);
      if (!usable) return;
      if (pin.length < MIN_PIN_LENGTH) {
        void vault.wipe().then(clearView); // a short PIN cannot protect a cache on a lost phone
        return;
      }
      // PBKDF2 with 600 000 rounds takes a moment: then the first sync runs at once.
      void vault
        .useOnlinePin(pin)
        .then(load)
        .then(() => syncLater.current())
        .catch(() => undefined);
    },
    [usable, vault, load, clearView],
  );

  const sync = useCallback(async () => {
    // Read the switch itself, not the render-time copy: enable() syncs before the next render.
    if (platform.readPreference(PREF) !== "on" || support !== "ok" || !vault.unlocked || syncing.current) return;
    syncing.current = true;
    try {
      const send = async (item: OutboxItem) => {
        if (item.kind === "chat_message") {
          await api(`/conversations/${item.conversation_id}/messages`, {
            method: "POST",
            workspaceId: item.workspace_id,
            body: { client_msg_id: item.id, content: item.content },
          });
        } else {
          await api("/tasks", { method: "POST", workspaceId: item.workspace_id, body: { title: item.title, client_task_id: item.id } });
        }
      };
      await flush(await vault.outbox(), send, async (id, change) => {
        setOutbox(await vault.updateOutbox((items) => items.map((i) => (i.id === id ? ({ ...i, ...change } as OutboxItem) : i))));
      });
      const fresh = await vault.saveSnapshot(await api<unknown>("/offline/snapshot"));
      await vault.markContact();
      setOutbox(await vault.updateOutbox((items) => reconcile(items, fresh)));
      setSnapshot(fresh);
      setSyncedAt(fresh.generated_at);
    } catch {
      /* the laptop went away or the session ended: the next round tries again */
    } finally {
      syncing.current = false;
    }
  }, [support, vault]);

  useEffect(() => {
    syncLater.current = sync;
  }, [sync]);

  const value = useMemo<OfflineApi>(
    () => ({
      support,
      enabled,
      pinLength,
      snapshot,
      outbox,
      syncedAt,
      enable: async (pin) => {
        await api("/auth/unlock", { method: "POST", body: { pin } }); // the laptop checks the PIN
        platform.writePreference(PREF, "on");
        setEnabled(true);
        setPinLength(pin.length);
        if (pin.length >= MIN_PIN_LENGTH && support === "ok") {
          await vault.useOnlinePin(pin);
          await load();
          void syncLater.current();
        }
      },
      disable: async () => {
        platform.writePreference(PREF, "off");
        setEnabled(false);
        await vault.wipe();
        clearView();
      },
      rememberPin,
      hasCache: async () => usable && (await vault.hasCache()),
      unlockOffline: async (pin) => {
        const result = await vault.unlockOffline(pin);
        if (result === "ok") {
          setPinLength(pin.length);
          await load();
        } else if (result === "wiped") {
          clearView();
        }
        return result;
      },
      lock: () => {
        vault.lock();
        clearView();
      },
      wipe: async () => {
        await vault.wipe();
        clearView();
      },
      expireIfStale: () => vault.expireIfStale(),
      queue: async (item) => {
        const made = makeItem(item);
        setOutbox(await vault.updateOutbox((items) => [...items, made]));
      },
      sync,
    }),
    [support, enabled, pinLength, snapshot, outbox, syncedAt, vault, load, clearView, rememberPin, usable, sync],
  );

  return <OfflineContext.Provider value={value}>{children}</OfflineContext.Provider>;
}

export function useOffline(): OfflineApi {
  const context = useContext(OfflineContext);
  if (!context) throw new Error("OfflineProvider missing");
  return context;
}

/** Inside the signed-in app: sync now, every two minutes, and when the app comes back to the front. */
export function useOfflineSync(): void {
  const { sync, enabled } = useOffline();
  useEffect(() => {
    if (!enabled) return;
    void sync();
    const timer = window.setInterval(() => void sync(), SYNC_EVERY_MS);
    const onVisible = () => {
      if (document.visibilityState === "visible") void sync();
    };
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [sync, enabled]);
}
