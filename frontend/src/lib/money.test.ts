import { describe, expect, it } from "vitest";
import { parseMoney } from "./money";

describe("a typed dollar amount (F-30)", () => {
  it("takes a comma or a point", () => {
    expect(parseMoney("0,90")).toBe(0.9);
    expect(parseMoney("0.90")).toBe(0.9);
    expect(parseMoney(" 10 ")).toBe(10);
    expect(parseMoney("0,")).toBe(0);
    expect(parseMoney(",5")).toBe(0.5);
  });

  it("is null when empty and undefined when not an amount", () => {
    expect(parseMoney("")).toBeNull();
    for (const text of ["abc", "0,9,0", "0.9.0", "-1", "1e3", "$5"]) expect(parseMoney(text)).toBeUndefined();
  });
});
