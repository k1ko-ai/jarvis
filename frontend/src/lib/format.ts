import { useCallback } from "react";
import { useTranslation } from "react-i18next";
import { useSettings } from "../api/hooks";

const LOCALES: Record<string, string> = { ru: "ru-RU", en: "en-GB", uz: "uz-Latn-UZ" };

/** Dates are shown in the owner's timezone from Settings, not the browser's. */
export function useFormatDate() {
  const { i18n } = useTranslation();
  const timeZone = useSettings().data?.timezone;
  return useCallback(
    (iso: string | null | undefined, withTime = true) => {
      if (!iso) return "—";
      try {
        return new Intl.DateTimeFormat(LOCALES[i18n.language] ?? "ru-RU", {
          timeZone,
          day: "2-digit",
          month: "short",
          ...(withTime ? { hour: "2-digit", minute: "2-digit" } : { year: "numeric" }),
        }).format(new Date(iso));
      } catch {
        return iso;
      }
    },
    [i18n.language, timeZone],
  );
}

/** <input type="datetime-local"> value (browser-local) ⇄ ISO-8601 UTC. */
export function toLocalInput(iso: string | null): string {
  if (!iso) return "";
  const date = new Date(iso);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

export function fromLocalInput(value: string): string | null {
  if (!value) return null;
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? null : date.toISOString();
}

export function isOverdue(deadline: string | null, status: string): boolean {
  return Boolean(deadline) && !["completed", "cancelled", "failed"].includes(status) && new Date(deadline!) < new Date();
}

export function formatUptime(seconds: number): string {
  const h = Math.floor(seconds / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  return h ? `${h}h ${m}m` : `${m}m`;
}

/** Dollars: cents, or four places below one cent, so a small real spend never shows as $0.00 (D-64). */
export function usd(value: number): string {
  return value > 0 && value < 0.01 ? value.toFixed(4) : value.toFixed(2);
}