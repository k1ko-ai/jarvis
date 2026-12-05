import { describe, expect, it } from "vitest";
import { fromLocalInput, isOverdue, toLocalInput } from "./format";

describe("format helpers", () => {
  it("round-trips datetime-local values through UTC", () => {
    const iso = fromLocalInput("2026-12-05T10:30")!;
    expect(iso.endsWith("Z")).toBe(true);
    expect(toLocalInput(iso)).toBe("2026-12-05T10:30");
    expect(fromLocalInput("")).toBeNull();
  });

  it("treats only open tasks with a past deadline as overdue", () => {
    const past = new Date(Date.now() - 60_000).toISOString();
    expect(isOverdue(past, "inbox")).toBe(true);
    expect(isOverdue(past, "completed")).toBe(false);
    expect(isOverdue(null, "inbox")).toBe(false);
  });
});
