/**
 * F-49: an open page learns that a newer build of JARVIS is served (dist/version.json, written by the
 * build) and offers «Обновить»; it reloads by itself only when nobody is typing and no window is open.
 */
import { useEffect, useState } from "react";

export const IDLE_RELOAD_MS = 2 * 60_000;
export const CHECK_EVERY_MS = 60_000;

/** Whether a page that has a new version waiting may reload now without losing the owner's work. */
export function mayReload(state: { fresh: boolean; idleMs: number; editing: boolean; hidden: boolean }): boolean {
  if (!state.fresh || state.editing) return false;
  return state.hidden || state.idleMs >= IDLE_RELOAD_MS;
}

/** Something is being typed or a window (dialog) is open. */
export function isEditing(doc: Document = document): boolean {
  if (doc.querySelector("[role='dialog'], dialog[open]")) return true;
  const active = doc.activeElement;
  if (!active) return false;
  const tag = active.tagName;
  return tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || (active as HTMLElement).isContentEditable === true;
}

export async function servedBuild(): Promise<string | null> {
  try {
    const response = await fetch("/version.json", { cache: "no-store" });
    if (!response.ok) return null;
    const body = (await response.json()) as { build?: unknown };
    return typeof body.build === "string" ? body.build : null;
  } catch {
    return null; // offline or not built: ask again later
  }
}

/** True once the laptop serves a build other than the one this page runs. */
export function useNewVersion(current: string, enabled: boolean): boolean {
  const [fresh, setFresh] = useState(false);
  useEffect(() => {
    if (!enabled) return;
    let stopped = false;
    const check = async () => {
      const served = await servedBuild();
      if (!stopped && served && served !== current) setFresh(true);
    };
    const onVisible = () => {
      if (document.visibilityState === "visible") void check();
    };
    void check();
    const timer = window.setInterval(() => void check(), CHECK_EVERY_MS);
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      stopped = true;
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [current, enabled]);
  return fresh;
}

/** Reloads the page when a new version waits and the owner is away (idle, or the tab is hidden). */
export function useAutoReload(fresh: boolean, reload: () => void = () => window.location.reload()): void {
  useEffect(() => {
    if (!fresh) return;
    let last = Date.now();
    const touch = () => {
      last = Date.now();
    };
    const tryNow = () => {
      if (mayReload({ fresh, idleMs: Date.now() - last, editing: isEditing(), hidden: document.visibilityState === "hidden" })) reload();
    };
    // Coming back to the app counts as activity: a page must not reload under the owner's first tap
    // (26.12: it reloaded 1 s after the iPhone app was opened again and the tap hit «В архив»).
    const onVisibility = () => (document.visibilityState === "visible" ? touch() : tryNow());
    const events = ["pointerdown", "keydown", "wheel", "touchstart"] as const;
    events.forEach((name) => window.addEventListener(name, touch, { passive: true }));
    document.addEventListener("visibilitychange", onVisibility);
    const timer = window.setInterval(tryNow, 15_000);
    return () => {
      events.forEach((name) => window.removeEventListener(name, touch));
      document.removeEventListener("visibilitychange", onVisibility);
      window.clearInterval(timer);
    };
  }, [fresh, reload]);
}
