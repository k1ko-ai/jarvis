import { describe, expect, it } from "vitest";
import en from "./en";
import ru from "./ru";
import uz from "./uz";

function keys(value: unknown, prefix = ""): string[] {
  if (typeof value !== "object" || value === null) return [prefix];
  return Object.entries(value).flatMap(([k, v]) => keys(v, prefix ? `${prefix}.${k}` : k));
}

describe("translations", () => {
  it("ru and uz cover every English key", () => {
    const reference = keys(en).sort();
    expect(keys(ru).sort()).toEqual(reference);
    expect(keys(uz).sort()).toEqual(reference);
  });
});
