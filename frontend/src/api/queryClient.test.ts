import { describe, expect, it } from "vitest";
import { invalidationsFor } from "../ws/useLiveEvents";
import { createQueryClient } from "./queryClient";

describe("local backend without internet (R2-14)", () => {
  it("queries and mutations run while the browser reports offline", () => {
    const defaults = createQueryClient().getDefaultOptions();
    expect(defaults.queries?.networkMode).toBe("always");
    expect(defaults.mutations?.networkMode).toBe("always");
  });

  it("a reconnect re-reads messages and conversations; the first connect does not", () => {
    expect(invalidationsFor("auth.ok", true)).toEqual(
      expect.arrayContaining([["messages"], ["conversations"], ["system"], ["health"]]),
    );
    expect(invalidationsFor("auth.ok", false)).toEqual([["system"], ["health"]]);
    expect(invalidationsFor("chat.done", true)).toEqual([["providers-status"], ["memory"]]);
    expect(invalidationsFor("chat.delta", true)).toEqual([]);
  });

  it("a memory write refreshes the memory screen and widget", () => {
    expect(invalidationsFor("memory.written", false)).toEqual([["memory"]]);
  });
});
