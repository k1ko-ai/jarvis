import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { afterEach, describe, expect, it } from "vitest";
import "../i18n";
import { MoneyInput } from "./MoneyInput";

let saved: number[] = [];
let invalid = false;

function Form({ start }: { start: number }) {
  const [value, setValue] = useState(start);
  return <MoneyInput value={value} max={500} onChange={(v) => { saved.push(v); setValue(v); }} onInvalid={(no) => { invalid = no; }} testId="limit" />;
}

function type(...steps: string[]) {
  const input = screen.getByTestId("limit") as HTMLInputElement;
  for (const step of steps) fireEvent.change(input, { target: { value: step } });
  return input;
}

describe("a dollar amount field (F-30)", () => {
  afterEach(cleanup);

  it("keeps the comma while typing «0,90» on the iPhone and saves 0.9", () => {
    saved = [];
    render(<Form start={10} />);
    const input = type("", "0", "0,", "0,9", "0,90");
    expect(input.value).toBe("0,90");
    expect(input).toHaveAttribute("inputmode", "decimal");
    expect(saved.at(-1)).toBe(0.9);
    expect(invalid).toBe(false);
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("keeps the point too: «0.90» is 0.9, never 90", () => {
    saved = [];
    render(<Form start={10} />);
    const input = type("", "0", "0.", "0.9", "0.90");
    expect(input.value).toBe("0.90");
    expect(saved).not.toContain(90);
    expect(saved.at(-1)).toBe(0.9);
  });

  it("shows an error, and keeps the last good amount, when the text is not an amount or too big", () => {
    saved = [];
    render(<Form start={10} />);
    const input = type("0,9,0");
    expect(input.value).toBe("0,9,0");
    expect(invalid).toBe(true);
    expect(screen.getByRole("alert")).toHaveTextContent("Введите сумму от 0 до 500, например 0,90");
    expect(saved).toEqual([]);
    type("900");
    expect(invalid).toBe(true);
    expect(saved).toEqual([]);
    type("");
    expect(invalid).toBe(true); // the limit is required
    type("12");
    expect(invalid).toBe(false);
    expect(saved).toEqual([12]);
  });

  it("shows a new value from outside (after saving or reloading)", () => {
    const none = () => undefined;
    const { rerender } = render(<MoneyInput value={10} max={500} onChange={none} onInvalid={none} testId="limit" />);
    rerender(<MoneyInput value={25} max={500} onChange={none} onInvalid={none} testId="limit" />);
    expect((screen.getByTestId("limit") as HTMLInputElement).value).toBe("25");
  });
});
