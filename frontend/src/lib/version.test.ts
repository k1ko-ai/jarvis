import { renderHook } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { IDLE_RELOAD_MS, isEditing, mayReload, useAutoReload } from "./version";

describe("F-49: reloading for a new version", () => {
  it("reloads only when a new version waits and nobody is working", () => {
    const base = { fresh: true, idleMs: IDLE_RELOAD_MS, editing: false, hidden: false };
    expect(mayReload(base)).toBe(true);
    expect(mayReload({ ...base, fresh: false })).toBe(false);
    expect(mayReload({ ...base, editing: true })).toBe(false);
    expect(mayReload({ ...base, idleMs: 1000 })).toBe(false);
    expect(mayReload({ ...base, idleMs: 0, hidden: true })).toBe(true);
    expect(mayReload({ ...base, hidden: true, editing: true })).toBe(false);
  });

  it("sees typing and open windows", () => {
    document.body.innerHTML = "<input id='a'><div id='b' role='dialog'></div>";
    expect(isEditing()).toBe(true);
    document.getElementById("b")?.remove();
    (document.getElementById("a") as HTMLInputElement).focus();
    expect(isEditing()).toBe(true);
    (document.getElementById("a") as HTMLInputElement).blur();
    expect(isEditing()).toBe(false);
    document.body.innerHTML = "";
  });

  describe("coming back to the app", () => {
    let state: DocumentVisibilityState = "visible";
    afterEach(() => {
      vi.useRealTimers();
      state = "visible";
    });

    it("does not reload under the first tap after the app is opened again", () => {
      vi.useFakeTimers();
      Object.defineProperty(document, "visibilityState", { configurable: true, get: () => state });
      const reload = vi.fn();
      renderHook(() => useAutoReload(true, reload));
      // the iPhone froze the page for 3 minutes: no timers ran, only the clock moved
      vi.setSystemTime(Date.now() + 3 * 60_000);
      state = "visible";
      document.dispatchEvent(new Event("visibilitychange"));
      vi.advanceTimersByTime(15_000);
      expect(reload).not.toHaveBeenCalled();
      vi.advanceTimersByTime(IDLE_RELOAD_MS);
      expect(reload).toHaveBeenCalled(); // after 2 quiet minutes on screen it still updates itself
    });
  });
});
