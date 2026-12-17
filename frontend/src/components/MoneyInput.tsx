/**
 * A required dollar amount (F-30). The owner's text is kept as typed, so «0,» or «0.» never loses
 * its separator on the iPhone's decimal keypad; the form gets a number only when the text is a valid
 * amount from 0 to `max`, and otherwise the field shows an error and `onInvalid(true)` blocks saving.
 */
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { parseMoney } from "../lib/money";

export function MoneyInput({ value, max, onChange, onInvalid, testId }: {
  value: number; max: number; onChange(value: number): void; onInvalid(invalid: boolean): void; testId?: string;
}) {
  const { t } = useTranslation();
  const [text, setText] = useState(String(value));
  const [seen, setSeen] = useState(value);
  // a new value from outside (saved, reloaded) replaces the text; the owner's own typing does not
  if (value !== seen) {
    setSeen(value);
    if (parseMoney(text) !== value) setText(String(value));
  }
  const amount = parseMoney(text);
  const invalid = amount == null || amount > max;
  return (
    <>
      <input
        inputMode="decimal" autoComplete="off" value={text} aria-invalid={invalid} data-testid={testId}
        onChange={(e) => {
          const next = parseMoney(e.target.value);
          const bad = next == null || next > max;
          setText(e.target.value);
          onInvalid(bad);
          if (!bad) onChange(next);
        }}
      />
      {invalid && <span className="small warn" role="alert">{t("app.badAmount", { max })}</span>}
    </>
  );
}
