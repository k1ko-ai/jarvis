import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { api, ApiError, onAuthError, onNetworkError, setSessionToken } from "../api/client";
import type { SessionInfo } from "../api/types";
import { isIosBrowserTab } from "../lib/ios";
import { useOffline } from "../offline/OfflineProvider";
import { platform } from "../platform";

export type AuthState =
  | { kind: "connecting" }
  // The laptop does not answer. ``wiped``: the offline cache was just wiped (5 wrong PINs).
  | { kind: "offline"; wiped?: boolean }
  // Phase 3M part 2: the laptop does not answer, but this phone has an offline cache.
  | { kind: "offline_locked" }
  | { kind: "offline_ready" }
  | { kind: "unpaired"; reason: "new" | "revoked" | "invalid_link" }
  // A pairing link opened in a Safari tab on iPhone: kept unused for the Home Screen app (Phase 3M).
  | { kind: "unpaired"; reason: "install_first"; link: string }
  | { kind: "pin_login" }
  | { kind: "pin_setup" }
  | { kind: "locked" }
  | { kind: "ready" };

export type Connection = "online" | "offline";

/** Back-off between attempts to reach the laptop again, in seconds. */
export const RETRY_DELAYS_S = [2, 4, 8, 15, 30, 60];

interface AuthApi {
  state: AuthState;
  deviceId: string | null;
  autoLockMinutes: number;
  /** Whether the laptop answers right now (checked in the background while signed in). */
  connection: Connection;
  /** When the next attempt to reach the laptop is due (ms since epoch), while it does not answer. */
  nextRetryAt: number | null;
  /** Check the session with the laptop again (e.g. the live channel was closed as unauthorized). */
  retry(): void;
  /** Try to reach the laptop now instead of waiting for the next back-off step. */
  retryNow(): void;
  /** Offline, with the PIN checked against the phone's own cache. */
  unlockOffline(pin: string): Promise<void>;
  /** «Выйти и стереть данные»: revoke this device if the laptop answers, wipe the cache, unpair. */
  signOutAndWipe(): Promise<void>;
  signIn(pin: string): Promise<void>;
  setPin(pin: string): Promise<void>;
  unlock(pin: string): Promise<void>;
  lock(): Promise<void>;
  setAutoLockMinutes(minutes: number): void;
  signOutRevoked(): void;
  /** Pair this browser with a pasted pairing link or code; throws if it is invalid or used. */
  pairWith(linkOrCode: string): Promise<void>;
}

const AuthContext = createContext<AuthApi | null>(null);

function guessDeviceName(): string {
  const ua = navigator.userAgent;
  if (/iPhone|iPad/.test(ua)) return "iPhone";
  if (/Android/.test(ua)) return "Android";
  if (/Windows/.test(ua)) return "Windows";
  if (/Mac OS/.test(ua)) return "Mac";
  if (/Linux/.test(ua)) return "Linux";
  return "Browser";
}

function takeLaunchCode(): { code: string; kind: "launch" | "pair" } | null {
  // #launch=… from the backend console, #pair=… from Settings → Devices → Add device (Phase 3M).
  const match = window.location.hash.match(/(launch|pair)=([A-Za-z0-9_-]+)/);
  if (!match) return null;
  // Remove the code from the address bar and history right away.
  window.history.replaceState(null, "", window.location.pathname + window.location.search);
  return { code: match[2], kind: match[1] as "launch" | "pair" };
}

function bootstrap(code: string): Promise<void> {
  return api<{ device_id: string; device_token: string }>("/auth/bootstrap", {
    method: "POST",
    auth: false,
    body: { code, device_name: guessDeviceName() },
  }).then((result) => platform.writeDeviceToken(result.device_token));
}

type Exchange = { result: "paired" | "invalid" | "none" } | { result: "install_first"; link: string };

// StrictMode runs effects twice; a launch code must be exchanged exactly once.
let launchExchange: Promise<Exchange> | null = null;

function exchangeLaunchCode(): Promise<Exchange> {
  if (!launchExchange) {
    const taken = takeLaunchCode();
    if (!taken) {
      launchExchange = Promise.resolve({ result: "none" });
    } else if (taken.kind === "pair" && isIosBrowserTab() && !platform.readDeviceToken()) {
      // Pairing here would bind Safari, not the Home Screen app: keep the code for the app.
      launchExchange = Promise.resolve({ result: "install_first", link: `${window.location.origin}/#pair=${taken.code}` });
    } else {
      launchExchange = bootstrap(taken.code)
        .then(() => ({ result: "paired" as const }))
        .catch(() => ({ result: "invalid" as const }));
    }
  }
  return launchExchange;
}

const IDLE_EVENTS = ["pointerdown", "keydown", "touchstart", "wheel"] as const;

export function AuthProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<AuthState>({ kind: "connecting" });
  const [deviceId, setDeviceId] = useState<string | null>(null);
  const [autoLockMinutes, setAutoLockMinutes] = useState(15);
  const [attempt, setAttempt] = useState(0);
  const [connection, setConnection] = useState<Connection>("online");
  const [nextRetryAt, setNextRetryAt] = useState<number | null>(null);
  const [retryRound, setRetryRound] = useState(0);
  const offline = useOffline();
  // Read the latest values inside callbacks without making them change on every render.
  const offlineRef = useRef(offline);
  const stateRef = useRef(state);
  useEffect(() => {
    offlineRef.current = offline;
    stateRef.current = state;
  });
  // Offline after a cold start, the PIN is kept in memory to sign in once the laptop answers.
  const offlinePin = useRef<string | null>(null);

  const openSession = useCallback(async (pin?: string): Promise<void> => {
    const deviceToken = platform.readDeviceToken();
    if (!deviceToken) {
      setState({ kind: "unpaired", reason: "new" });
      return;
    }
    try {
      const session = await api<SessionInfo>("/auth/session", {
        method: "POST",
        auth: false,
        body: { device_token: deviceToken, pin },
      });
      setSessionToken(session.session_token);
      setDeviceId(session.device_id);
      setAutoLockMinutes(session.auto_lock_minutes);
      setConnection("online");
      if (pin) offlineRef.current.rememberPin(pin);
      setState({ kind: session.pin_set ? "ready" : "pin_setup" });
    } catch (error) {
      if (error instanceof ApiError && error.code === "pin_required") {
        setState({ kind: "pin_login" });
        return;
      }
      if (error instanceof ApiError && error.code === "unauthorized") {
        // The device was revoked: its offline cache goes too.
        await offlineRef.current.wipe();
        platform.clearDeviceToken();
        setSessionToken(null);
        setState({ kind: "unpaired", reason: "revoked" });
        return;
      }
      if (pin !== undefined && !(error instanceof ApiError && error.status === 0)) throw error; // wrong PIN etc.
      setConnection("offline");
      setState((await offlineRef.current.hasCache()) ? { kind: "offline_locked" } : { kind: "offline" });
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    // 30 days without the laptop: the cache is wiped before anything is shown.
    void offlineRef.current
      .expireIfStale()
      .catch(() => false)
      .then(() => exchangeLaunchCode())
      .then(async (exchange) => {
      if (cancelled) return;
      if (exchange.result === "install_first") {
        setState({ kind: "unpaired", reason: "install_first", link: exchange.link });
        return;
      }
      if (exchange.result === "invalid" && !platform.readDeviceToken()) {
        setState({ kind: "unpaired", reason: "invalid_link" });
        return;
      }
      await openSession();
    });
    return () => {
      cancelled = true;
    };
  }, [openSession, attempt]);

  // A launch link pasted into an already open tab only changes the hash: pair again.
  useEffect(() => {
    const onHash = () => {
      if (/(?:launch|pair)=/.test(window.location.hash)) {
        launchExchange = null;
        setState({ kind: "connecting" });
        setAttempt((n) => n + 1);
      }
    };
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  // Server-side signals: 401 → session gone (maybe revoked), 423 → locked.
  useEffect(
    () =>
      onAuthError((error) => {
        if (error.status === 423) {
          setState({ kind: "locked" });
        } else if (error.status === 401) {
          setSessionToken(null);
          void openSession();
        }
      }),
    [openSession],
  );

  const lock = useCallback(async () => {
    offlineRef.current.lock(); // the cache key lives only while unlocked
    offlinePin.current = null;
    if (stateRef.current.kind === "offline_ready") {
      setState({ kind: "offline_locked" });
      return;
    }
    setState({ kind: "locked" });
    try {
      await api("/auth/lock", { method: "POST" });
    } catch {
      /* the server locks on idle by itself as well */
    }
  }, []);

  // Client-side idle timer; the server enforces the same limit independently.
  const lastActivity = useRef(0); // set when the session becomes ready
  useEffect(() => {
    if (state.kind !== "ready" && state.kind !== "offline_ready") return;
    lastActivity.current = Date.now();
    const mark = () => {
      lastActivity.current = Date.now();
    };
    IDLE_EVENTS.forEach((name) => window.addEventListener(name, mark, { passive: true }));
    const timer = window.setInterval(() => {
      if (Date.now() - lastActivity.current > autoLockMinutes * 60_000) void lock();
    }, 15_000);
    return () => {
      IDLE_EVENTS.forEach((name) => window.removeEventListener(name, mark));
      window.clearInterval(timer);
    };
  }, [state.kind, autoLockMinutes, lock]);

  // While signed in: is the laptop still there? Checked every 20 s and at once after a network
  // error; two misses in a row = offline. With an unlocked cache the offline screens take over.
  useEffect(() => {
    if (state.kind !== "ready" || connection === "offline") return;
    let misses = 0;
    let busy = false;
    const check = async () => {
      if (busy) return;
      busy = true;
      try {
        await api("/health", { auth: false });
        misses = 0;
      } catch {
        misses += 1;
        if (misses >= 2) {
          setConnection("offline");
          if (offlineRef.current.snapshot) setState({ kind: "offline_ready" });
        } else {
          window.setTimeout(() => void check(), 1_500);
        }
      } finally {
        busy = false;
      }
    };
    const timer = window.setInterval(() => void check(), 20_000);
    const stop = onNetworkError(() => void check());
    return () => {
      window.clearInterval(timer);
      stop();
    };
  }, [state.kind, connection]);

  // The laptop does not answer: try again with back-off (2 s … 60 s) and go back online when it does.
  const offlineNow = state.kind === "offline" || state.kind === "offline_locked" || state.kind === "offline_ready" || connection === "offline";
  useEffect(() => {
    if (!offlineNow) return;
    let cancelled = false;
    let timer = 0;
    const attemptAt = (index: number) => {
      const delay = RETRY_DELAYS_S[Math.min(index, RETRY_DELAYS_S.length - 1)] * 1000;
      setNextRetryAt(Date.now() + delay);
      timer = window.setTimeout(async () => {
        try {
          await api("/health", { auth: false });
        } catch {
          if (!cancelled) attemptAt(index + 1);
          return;
        }
        if (cancelled) return;
        setNextRetryAt(null);
        const current = stateRef.current.kind;
        if (current === "ready") {
          setConnection("online");
        } else if (current === "offline_ready" && offlinePin.current) {
          const pin = offlinePin.current;
          offlinePin.current = null;
          await openSession(pin).catch(() => openSession());
        } else if (current === "offline_ready") {
          try {
            await api("/devices"); // the session from before the outage may still be valid
            setConnection("online");
            setState({ kind: "ready" });
          } catch {
            await openSession();
          }
        } else {
          await openSession();
        }
      }, delay);
    };
    attemptAt(0);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [offlineNow, retryRound, openSession]);

  const value = useMemo<AuthApi>(
    () => ({
      state,
      deviceId,
      autoLockMinutes,
      connection,
      nextRetryAt: offlineNow ? nextRetryAt : null,
      retry: () => setAttempt((n) => n + 1),
      retryNow: () => setRetryRound((n) => n + 1),
      signIn: (pin) => openSession(pin),
      setPin: async (pin) => {
        await api("/auth/pin", { method: "POST", body: { new_pin: pin } });
        offlineRef.current.rememberPin(pin);
        setState({ kind: "ready" });
      },
      unlock: async (pin) => {
        await api("/auth/unlock", { method: "POST", body: { pin } });
        offlineRef.current.rememberPin(pin);
        setState({ kind: "ready" });
      },
      unlockOffline: async (pin) => {
        const result = await offlineRef.current.unlockOffline(pin);
        if (result === "ok") {
          offlinePin.current = pin;
          setState({ kind: "offline_ready" });
        } else if (result === "wrong") {
          throw new ApiError(401, "invalid_pin", "Wrong PIN");
        } else {
          setState({ kind: "offline", wiped: result === "wiped" });
        }
      },
      signOutAndWipe: async () => {
        const id = deviceId;
        if (id && stateRef.current.kind === "ready") {
          try {
            await api(`/devices/${id}/revoke`, { method: "POST" });
          } catch {
            /* offline or already revoked: the cache and the token go anyway */
          }
        }
        offlinePin.current = null;
        await offlineRef.current.wipe();
        platform.clearDeviceToken();
        setSessionToken(null);
        setState({ kind: "unpaired", reason: "new" });
      },
      lock,
      setAutoLockMinutes,
      signOutRevoked: () => {
        void offlineRef.current.wipe();
        platform.clearDeviceToken();
        setSessionToken(null);
        setState({ kind: "unpaired", reason: "revoked" });
      },
      pairWith: async (code) => {
        await bootstrap(code);
        await openSession();
      },
    }),
    [state, deviceId, autoLockMinutes, connection, nextRetryAt, offlineNow, openSession, lock],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthApi {
  const context = useContext(AuthContext);
  if (!context) throw new Error("AuthProvider missing");
  return context;
}
