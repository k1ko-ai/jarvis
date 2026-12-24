import { describe, expect, it } from "vitest";
import { formatDate, formatMoney, inPriceCurrency, sumText, toMinor } from "./crm";

describe("CRM amounts", () => {
  it("reads the owner's typed amount in minor units", () => {
    expect(toMinor("1 500", "USD")).toBe(150000);
    expect(toMinor("0,5", "USD")).toBe(50);
    expect(toMinor("12.34", "USD")).toBe(1234);
    expect(toMinor("12 000 000", "UZS")).toBe(12000000);
    expect(toMinor("12 000", "UZS")).toBe(12000);
  });

  it("refuses what is not an amount", () => {
    for (const bad of ["", "abc", "0", "-5", "1,234", "1.5.5", "1e3"]) expect(toMinor(bad, "USD")).toBeNull();
    expect(toMinor("10,5", "UZS")).toBeNull(); // no tiyin
  });

  it("formats stored amounts", () => {
    expect(formatMoney(150000, "USD").replace(/\s/g, " ")).toBe("1 500 USD");
    expect(formatMoney(1234, "USD").replace(/\s/g, " ")).toBe("12,34 USD");
    expect(formatMoney(12000000, "UZS").replace(/\s/g, " ")).toBe("12 000 000 UZS");
    expect(sumText({})).toBe("—");
    expect(sumText({ USD: 100, UZS: 5000 }).replace(/\s/g, " ")).toBe("1 USD + 5 000 UZS");
  });

  it("shows dates day first", () => {
    expect(formatDate("2026-12-23")).toBe("23.12.2026");
    expect(formatDate(null)).toBe("—");
  });

  it("tells a payment's value in the price currency, or nothing without a rate", () => {
    expect(inPriceCurrency(150000, "USD", "USD")).toBe(150000);
    expect(inPriceCurrency(12000000, "UZS", "USD", "12 000")).toBe(100000);
    expect(inPriceCurrency(12000000, "UZS", "USD", "")).toBeNull();
    expect(inPriceCurrency(100, "USD", "UZS", "12000")).toBeNull();
    expect(inPriceCurrency(100, "USD", null)).toBe(100);
  });
});
