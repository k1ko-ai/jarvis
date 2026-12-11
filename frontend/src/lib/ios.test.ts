import { describe, expect, it } from "vitest";
import { pairingCodeFrom } from "./ios";

describe("pairing code from a pasted link", () => {
  const code = "AbC_123-xyzAbC_123-xyz";
  it.each([
    [`https://zenbook.tail1234.ts.net/#pair=${code}`, code],
    [`  https://zenbook.tail1234.ts.net/#pair=${code}\n`, code],
    [`http://127.0.0.1:8000/#launch=${code}`, code],
    [code, code],
  ])("%s", (text, expected) => {
    expect(pairingCodeFrom(text)).toBe(expected);
  });

  it.each(["", "short", "https://example.com/", "#pair=bad code with spaces", "a".repeat(200)])("rejects %j", (text) => {
    expect(pairingCodeFrom(text)).toBeNull();
  });
});
