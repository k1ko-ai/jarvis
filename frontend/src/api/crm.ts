/** CRM-1 (D-74): clients, cases with 9 stages, payments in USD/UZS, rates and debts. Owner only. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, ApiError } from "./client";

export type Brand = "dreams" | "goforvisa";
export type Direction = "visa" | "study" | "other";
export type Currency = "USD" | "UZS";
export type PaymentKind = "service" | "consular_fee";

export const BRANDS: Brand[] = ["dreams", "goforvisa"];
export const DIRECTIONS: Direction[] = ["visa", "study", "other"];
export const SOURCES = ["telegram", "instagram", "facebook", "site", "referral", "call", "office", "other"] as const;
export const LANGUAGES = ["ru", "uz", "en"] as const;
export const STAGES = [1, 2, 3, 4, 5, 6, 7, 8, 9] as const;
export const CLOSE_REASONS = ["expensive", "competitor", "embassy_refusal", "changed_mind", "no_answer", "other"] as const;
export const CURRENCIES: Currency[] = ["USD", "UZS"];
export const EXPONENT: Record<Currency, number> = { USD: 2, UZS: 0 };

export interface Manager { id: string; name: string; active: boolean }
export interface Meta { managers: Manager[]; today: string }

export interface Client {
  id: string; name: string; phone: string; country: string; language: string; source: string;
  note: string | null; archived: boolean; created_at: string; cases?: number;
}

export interface Payment {
  id: string; case_id: string; kind: PaymentKind; label: string; amount_minor: number; currency: Currency;
  due_date: string; status: "expected" | "received"; received_date: string | null;
  usd_rate: string | null; rate_source: "cbu" | "manual" | null; rate_date: string | null; usd_minor: number | null;
}

export interface Totals {
  price_minor: number | null; price_currency: Currency | null;
  received: Partial<Record<Currency, number>>; received_usd_minor: number;
  expected: Partial<Record<Currency, number>>; balance_minor: number | null; balance_mixed: boolean;
  consular_expected: Partial<Record<Currency, number>>; consular_received: Partial<Record<Currency, number>>;
}

export interface CaseEvent { ts: string; actor: string; kind: string; from_stage: number | null; to_stage: number | null; data: Record<string, unknown> | null }

export interface Case {
  id: string; client_id: string; client_name: string; client_phone: string; brand: Brand; direction: Direction;
  visa_country: string; visa_type: string; manager_id: string | null; manager_name: string | null;
  stage: number; outcome: "visa" | "refusal" | null; closed: boolean; closed_at: string | null;
  close_reason: string | null; closed_stage: number | null; created_at: string; updated_at: string; totals: Totals;
  note?: string | null; close_comment?: string | null; client?: Client; payments?: Payment[]; events?: CaseEvent[];
}

export interface DebtItem extends Payment { client_id: string; client_name: string; brand: Brand; visa_country: string; stage: number; days_overdue: number }
export interface Debts { today: string; overdue: DebtItem[]; upcoming: DebtItem[]; consular: DebtItem[] }

export interface CaseFilters { brand?: string; manager_id?: string; stage?: string; closed?: boolean; q?: string }

export const CRM_KEY = ["crm"];

function query(params: Record<string, string | boolean | undefined>): string {
  const out = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) if (value !== undefined && value !== "" && value !== false) out.set(key, String(value));
  const text = out.toString();
  return text ? `?${text}` : "";
}

/** «1 500 USD», «12 000 000 UZS» from the stored minor units. */
export function formatMoney(minor: number, currency: Currency | string): string {
  const exp = EXPONENT[currency as Currency] ?? 0;
  const value = minor / 10 ** exp;
  const text = new Intl.NumberFormat("ru-RU", { minimumFractionDigits: 0, maximumFractionDigits: exp }).format(value);
  return `${text.replace(/\u202f/g, "\u00a0")}\u00a0${currency}`;
}

/** The owner's typed amount («1 500», «0,5», «12000000») in minor units, or null when it is not an amount. */
export function toMinor(text: string, currency: Currency): number | null {
  const clean = text.replace(/\s/g, "").replace(",", ".");
  if (!/^\d+(\.\d+)?$/.test(clean)) return null;
  const exp = EXPONENT[currency];
  const [whole, frac = ""] = clean.split(".");
  if (frac.length > exp) return null;
  const minor = Number(whole) * 10 ** exp + Number((frac + "0".repeat(exp)).slice(0, exp) || "0");
  return minor > 0 && Number.isSafeInteger(minor) ? minor : null;
}

/** «23.12.2026» from «2026-12-23» (CRM shows dates day first, owner 2026-12-24). */
export function formatDate(iso: string | null | undefined): string {
  if (!iso) return "—";
  const [y, m, d] = iso.slice(0, 10).split("-");
  return d && m && y ? `${d}.${m}.${y}` : iso;
}

/** «23.12.2026 18:05» in the device's time from a stored UTC moment. */
export function formatDateTime(iso: string): string {
  const at = new Date(iso);
  if (Number.isNaN(at.getTime())) return iso;
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${pad(at.getDate())}.${pad(at.getMonth() + 1)}.${at.getFullYear()} ${pad(at.getHours())}:${pad(at.getMinutes())}`;
}

/** A payment's value in the case's price currency, or null when it cannot be told without a rate. */
export function inPriceCurrency(amountMinor: number, currency: Currency, priceCurrency: Currency | null, rate?: string | null): number | null {
  if (!priceCurrency || currency === priceCurrency) return amountMinor;
  const value = Number(String(rate ?? "").replace(/\s/g, "").replace(",", "."));
  if (priceCurrency === "USD" && currency === "UZS" && value > 0) return Math.round((amountMinor / value) * 100);
  return null;
}

export function sumText(amounts: Partial<Record<Currency, number>>): string {
  const parts = CURRENCIES.filter((c) => amounts[c]).map((c) => formatMoney(amounts[c] ?? 0, c));
  return parts.length ? parts.join(" + ") : "—";
}

/** Why a value was refused: the field and the kind of value (never the text). */
export function crmRefusal(error: unknown): { field: string; reason: string } | null {
  if (error instanceof ApiError && error.code === "crm_rejected") return error.details as { field: string; reason: string };
  return null;
}

export function useCrmMeta() {
  return useQuery({ queryKey: [...CRM_KEY, "meta"], queryFn: () => api<Meta>("/crm/meta") });
}

export function useCases(filters: CaseFilters) {
  return useQuery({
    queryKey: [...CRM_KEY, "cases", filters],
    queryFn: () => api<{ items: Case[] }>(`/crm/cases${query({ ...filters })}`),
  });
}

export function useCase(id: string | undefined) {
  return useQuery({ queryKey: [...CRM_KEY, "case", id], queryFn: () => api<Case>(`/crm/cases/${id}`), enabled: !!id });
}

export function useClients(q: string, archived: boolean) {
  return useQuery({
    queryKey: [...CRM_KEY, "clients", q, archived],
    queryFn: () => api<{ items: Client[] }>(`/crm/clients${query({ q, archived })}`),
  });
}

export function useClient(id: string | undefined) {
  return useQuery({
    queryKey: [...CRM_KEY, "client", id],
    queryFn: () => api<Client & { case_items: Case[] }>(`/crm/clients/${id}`),
    enabled: !!id,
  });
}

export function useDebts() {
  return useQuery({ queryKey: [...CRM_KEY, "debts"], queryFn: () => api<Debts>("/crm/debts") });
}

/** The client already known for this phone, checked while it is typed. */
export function usePhoneLookup(phone: string) {
  const digits = phone.replace(/\D/g, "");
  return useQuery({
    queryKey: [...CRM_KEY, "lookup", digits],
    queryFn: () => api<{ match: Client | null }>(`/crm/clients/lookup${query({ phone })}`),
    enabled: digits.length >= 9,
  });
}

export function useCrmMutation<TArgs, TResult = Case>(fn: (args: TArgs) => Promise<TResult>) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: (result) => {
      if (result && typeof result === "object" && "id" in result && "events" in result) {
        queryClient.setQueryData([...CRM_KEY, "case", (result as unknown as Case).id], result);
      }
      void queryClient.invalidateQueries({ queryKey: CRM_KEY });
      void queryClient.invalidateQueries({ queryKey: ["audit"] });
    },
  });
}

export const crmApi = {
  createCase: (body: Record<string, unknown>) => api<Case>("/crm/cases", { method: "POST", body }),
  updateCase: (id: string, body: Record<string, unknown>) => api<Case>(`/crm/cases/${id}`, { method: "PATCH", body }),
  setStage: (id: string, stage: number, outcome?: string) => api<Case>(`/crm/cases/${id}/stage`, { method: "POST", body: { stage, outcome } }),
  close: (id: string, reason: string, comment: string) => api<Case>(`/crm/cases/${id}/close`, { method: "POST", body: { reason, comment: comment || null } }),
  reopen: (id: string) => api<Case>(`/crm/cases/${id}/reopen`, { method: "POST" }),
  addPayment: (id: string, body: Record<string, unknown>) => api<Case>(`/crm/cases/${id}/payments`, { method: "POST", body }),
  updatePayment: (id: string, body: Record<string, unknown>) => api<Case>(`/crm/payments/${id}`, { method: "PATCH", body }),
  deletePayment: (id: string) => api<Case>(`/crm/payments/${id}`, { method: "DELETE" }),
  receive: (id: string, received_date: string, rate?: string) =>
    api<Case>(`/crm/payments/${id}/receive`, { method: "POST", body: { received_date, rate: rate || null } }),
  unreceive: (id: string) => api<Case>(`/crm/payments/${id}/unreceive`, { method: "POST" }),
  rate: (day: string) => api<{ date: string; rate: string; set_date: string }>(`/crm/rates/${day}`),
  updateClient: (id: string, body: Record<string, unknown>) => api<Client>(`/crm/clients/${id}`, { method: "PATCH", body }),
  archive: (id: string, archived: boolean) => api<Client>(`/crm/clients/${id}/${archived ? "archive" : "restore"}`, { method: "POST" }),
  addManager: (name: string) => api<Manager>("/crm/managers", { method: "POST", body: { name } }),
  updateManager: (id: string, body: { name?: string; active?: boolean }) => api<Manager>(`/crm/managers/${id}`, { method: "PATCH", body }),
};
