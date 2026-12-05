/**
 * Platform boundary. Desktop-only calls (tray, global hotkeys, autostart — Phase 1b)
 * live here behind one interface; the browser implementation is a safe no-op, so the
 * same UI runs in a desktop webview and on a phone browser.
 */

export interface Platform {
  kind: "browser" | "desktop";
  /** Long-lived device token (D-07). The short-lived session token is never stored. */
  readDeviceToken(): string | null;
  writeDeviceToken(token: string): void;
  clearDeviceToken(): void;
  readPreference(key: string): string | null;
  writePreference(key: string, value: string): void;
  registerEmergencyHotkey(handler: () => void): () => void;
}

const DEVICE_TOKEN_KEY = "jarvis.device_token";

function safeGet(key: string): string | null {
  try {
    return window.localStorage.getItem(key);
  } catch {
    return null;
  }
}

function safeSet(key: string, value: string | null): void {
  try {
    if (value === null) window.localStorage.removeItem(key);
    else window.localStorage.setItem(key, value);
  } catch {
    /* storage unavailable (private mode): the device simply pairs again */
  }
}

export const browserPlatform: Platform = {
  kind: "browser",
  readDeviceToken: () => safeGet(DEVICE_TOKEN_KEY),
  writeDeviceToken: (token) => safeSet(DEVICE_TOKEN_KEY, token),
  clearDeviceToken: () => safeSet(DEVICE_TOKEN_KEY, null),
  readPreference: (key) => safeGet(`jarvis.pref.${key}`),
  writePreference: (key, value) => safeSet(`jarvis.pref.${key}`, value),
  registerEmergencyHotkey: () => () => undefined, // global hotkey arrives with the desktop shell (Phase 1b)
};

export const platform: Platform = browserPlatform;
