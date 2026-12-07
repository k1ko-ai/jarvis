import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { api, ApiError, onAuthError, setSessionToken } from "../api/client";
import type { SessionInfo } from "../api/types";
import { isIosBrowserTab } from "../lib/ios";
import { platform } from "../platform";

export type AuthState =
  | { kind: "connecting" }
  | { kind: "offline" }
  | { kind: "unpaired"; reason: "new" | "revoked" | "invalid_link" }
  // A pairing link opened in a Safari tab on iPhone: kept unused for the Home Screen app (Phase 3M).
  | { kind: "unpaired"; reason: "install_first"; link: string }
  | { kind: "pin_login" }
  | { kind: "pin_setup" }
  | { kind: "locked" }
  | { kind: "ready" };

interface AuthApi {
  state: AuthState;
  deviceId: string | null;
  autoLockMinutes: number;
  retry(): void;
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
      setState({ kind: session.pin_set ? "ready" : "pin_setup" });
    } catch (error) {
      if (error instanceof ApiError && error.code === "pin_required") {
        setState({ kind: "pin_login" });
        return;
      }
      if (error instanceof ApiError && error.code === "unauthorized") {
        platform.clearDeviceToken();
        setSessionToken(null);
        setState({ kind: "unpaired", reason: "revoked" });
        return;
      }
      if (pin !== undefined) throw error; // wrong PIN etc.: shown by the PIN form
      setState({ kind: "offline" });
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    void exchangeLaunchCode().then(async (exchange) => {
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
    if (state.kind !== "ready") return;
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

  const value = useMemo<AuthApi>(
    () => ({
      state,
      deviceId,
      autoLockMinutes,
      retry: () => setAttempt((n) => n + 1),
      signIn: (pin) => openSession(pin),
      setPin: async (pin) => {
        await api("/auth/pin", { method: "POST", body: { new_pin: pin } });
        setState({ kind: "ready" });
      },
      unlock: async (pin) => {
        await api("/auth/unlock", { method: "POST", body: { pin } });
        setState({ kind: "ready" });
      },
      lock,
      setAutoLockMinutes,
      signOutRevoked: () => {
        platform.clearDeviceToken();
        setSessionToken(null);
        setState({ kind: "unpaired", reason: "revoked" });
      },
      pairWith: async (code) => {
        await bootstrap(code);
        await openSession();
      },
    }),
    [state, deviceId, autoLockMinutes, openSession, lock],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthApi {
  const context = useContext(AuthContext);
  if (!context) throw new Error("AuthProvider missing");
  return context;
}
