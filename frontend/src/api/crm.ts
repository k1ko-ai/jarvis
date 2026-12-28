/** CRM-1 (D-74): clients, cases with 9 stages, payments in USD/UZS, rates and debts. Owner only.
 * CRM-2 (D-75): document checklists, lead statuses and «Где теряем лиды», university commissions,
 * «Деньги» and the Excel export. Commissions, money and the export exist only in Personal: every CRM
 * request carries the current workspace and the server answers by it (decision 21). */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useLayoutEffect } from "react";
import { useWorkspace } from "../workspace/WorkspaceProvider";
import { api, ApiError, getSessionToken, type RequestOptions } from "./client";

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
export const EXPONENT: Record<string, number> = { USD: 2, UZS: 0, EUR: 2, CAD: 2, GBP: 2 };
export type CommissionCurrency = "USD" | "UZS" | "EUR" | "CAD" | "GBP";
export const COMMISSION_CURRENCIES: CommissionCurrency[] = ["USD", "UZS", "EUR", "CAD", "GBP"];
export const LEAD_GROUPS = ["no_answer", "thinking", "hot", "info_given", "lost", "other_region", "contract"] as const;
/** D-85: from this stage on («Договор и предоплата») a case counts as a contract in the report. */
export const CONTRACT_STAGE = 4;

/** D-85: a «contract» status on an open case that has not reached stage 4: the case page asks to move it. */
export function needsContractStage(item: Pick<Case, "stage" | "closed">, status: Pick<LeadStatus, "group"> | undefined): boolean {
  return !item.closed && status?.group === "contract" && item.stage < CONTRACT_STAGE;
}
export const LEAD_COLORS = [
  "light_blue", "yellow", "red", "brown", "light_red", "black", "dark_blue", "purple", "dark_teal", "light_gray", "green", "orange", "gray",
] as const;

export interface Manager { id: string; name: string; active: boolean }
export interface LeadStatus {
  id: number; name: string; hint: string; color: string; fill: string; text: string; group: string; position: number; archived: boolean;
}
export interface Meta {
  managers: Manager[]; today: string; lead_statuses: LeadStatus[]; personal: boolean;
  lead_colors: Record<string, { fill: string; text: string }>;
}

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
  lead_status_id: number | null; call_date: string | null; docs_summary: DocsSummary | null;
  docs?: CaseDoc[]; doc_template_id?: string | null; doc_suggestion?: string | null; secret?: boolean;
  commissions?: Commission[]; student_total?: StudentTotal;
}

export interface DocsSummary { done: number; required: number; expired: number; total: number }
export interface CaseDoc {
  id: string; title: string; required: boolean; has_expiry: boolean; status: "missing" | "present" | "not_needed";
  state: "missing" | "present" | "not_needed" | "expired" | "expiring"; days_left: number | null; valid_until: string | null;
  note: string | null; own: boolean;
}
export interface TemplateItem { id?: string; title: string; required: boolean; has_expiry: boolean }
export interface DocTemplate { id: string; country: string; direction: Direction; visa_type: string; archived: boolean; items: TemplateItem[]; updated_at: string }

export interface University {
  id: string; name: string; country: string; kind: "percent" | "fixed"; percent_bp: number | null; fixed_minor: number | null;
  currency: CommissionCurrency | null; note: string | null; archived: boolean;
}
export interface Commission {
  id: string; case_id: string; university_id: string; university_name: string | null; kind: "percent" | "fixed";
  percent_bp: number | null; tuition_minor: number | null; amount_minor: number; currency: CommissionCurrency; due_date: string;
  overdue: boolean; status: "expected" | "received"; received_date: string | null; received_minor: number | null;
  currency_rate: string | null; usd_rate: string | null; rate_source: "cbu" | "manual" | null; rate_date: string | null;
  usd_minor: number | null; partner_name: string | null; partner_kind: "percent" | "fixed" | null; partner_value: number | null;
  partner_minor: number; net_minor: number; net_usd_minor: number | null; note: string | null;
}
export interface StudentTotal {
  student_received_usd_minor: number; student_expected: Partial<Record<Currency, number>>;
  commission_received_net_usd_minor: number; commission_expected_net: Partial<Record<CommissionCurrency, number>>;
  total_received_usd_minor: number;
}
export interface LeadReport {
  year: number; month: number | null; total: number; by_status: Record<string, number>; by_group: Record<string, number>;
  by_brand: Record<string, number>; by_source: Record<string, number>; by_manager: Record<string, number>;
  closed_by_reason: Record<string, number>; closed_by_stage: Record<string, number>; statuses: LeadStatus[]; managers: Manager[];
}
export interface MoneyOverview {
  year: number; month: number | null; today: string; received_usd_minor: number; services_usd_minor: number;
  commissions_net_usd_minor: number; by_brand: Record<string, number>; by_direction: Record<string, number>;
  by_month: { month: number; usd_minor: number }[]; missing_usd: number; expected_services: Partial<Record<Currency, number>>;
  expected_commissions: { id: string; case_id: string; university_name: string | null; amount_minor: number; currency: CommissionCurrency; due_date: string; overdue: boolean }[];
  goal: { goal_minor: number; goal_start: string; received_usd_minor: number };
}

export interface DebtItem extends Payment { client_id: string; client_name: string; brand: Brand; visa_country: string; stage: number; days_overdue: number }
export interface Debts { today: string; overdue: DebtItem[]; upcoming: DebtItem[]; consular: DebtItem[] }

export interface CaseFilters { brand?: string; manager_id?: string; stage?: string; closed?: boolean; q?: string; lead_status_id?: string }

export const CRM_KEY = ["crm"];

// The workspace of the open CRM screen; every CRM request carries it (commissions only in Personal).
let scopeId: string | null = null;

/** The current workspace for CRM requests, and whether it is Personal without client data. */
export function useCrmScope(): { id: string | null; personal: boolean } {
  const { current } = useWorkspace();
  const id = current?.id ?? null;
  // Layout effects run before React Query starts a fetch (in a passive effect), so a request of this
  // render already carries this workspace; a mutation comes later, from the owner's tap.
  useLayoutEffect(() => {
    rememberScope(id);
  }, [id]);
  return { id, personal: !!current && current.kind === "personal" && !current.contains_client_pii };
}

function rememberScope(id: string | null): void {
  scopeId = id;
}

function crm<T>(path: string, options: RequestOptions = {}): Promise<T> {
  return api<T>(`/crm${path}`, { ...options, workspaceId: scopeId });
}

/** The leads as an .xlsx file: fetched as bytes and handed to the browser; JARVIS keeps no copy. */
export async function downloadExport(body: Record<string, unknown>): Promise<{ blob: Blob; name: string }> {
  const headers: Record<string, string> = { "Content-Type": "application/json" };
  const token = getSessionToken();
  if (token) headers.Authorization = `Bearer ${token}`;
  if (scopeId) headers["X-Workspace-Id"] = scopeId;
  let response: Response;
  try {
    response = await fetch("/api/v1/crm/export", { method: "POST", headers, body: JSON.stringify(body) });
  } catch {
    throw new ApiError(0, "network", "Network error");
  }
  if (!response.ok) {
    let err: { code?: string; message?: string; details?: Record<string, unknown> } | undefined;
    try {
      err = ((await response.json()) as { error?: typeof err }).error;
    } catch {
      err = undefined;
    }
    throw new ApiError(response.status, err?.code ?? "internal_error", err?.message ?? response.statusText, err?.details ?? {});
  }
  const name = /filename="([^"]+)"/.exec(response.headers.get("Content-Disposition") ?? "")?.[1] ?? "lidlar.xlsx";
  return { blob: await response.blob(), name };
}

export function saveFile(blob: Blob, name: string): void {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 60_000);
}

/** «12,5» → 1250 basis points, or null. */
export function toBasisPoints(text: string): number | null {
  const clean = text.replace(/\s/g, "").replace("%", "").replace(",", ".");
  if (!/^\d+(\.\d{1,2})?$/.test(clean)) return null;
  const value = Math.round(Number(clean) * 100);
  return value > 0 && value <= 10000 ? value : null;
}

export function formatPercent(bp: number | null | undefined): string {
  if (bp === null || bp === undefined) return "—";
  return `${(bp / 100).toLocaleString("ru-RU", { maximumFractionDigits: 2 })}\u00a0%`;
}

function query(params: Record<string, string | number | boolean | null | undefined>): string {
  const out = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) if (value !== undefined && value !== null && value !== "" && value !== false) out.set(key, String(value));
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
export function toMinor(text: string, currency: Currency | CommissionCurrency): number | null {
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

export function sumText(amounts: Partial<Record<string, number>>): string {
  const parts = COMMISSION_CURRENCIES.filter((c) => amounts[c]).map((c) => formatMoney(amounts[c] ?? 0, c));
  return parts.length ? parts.join(" + ") : "—";
}

/** Why a value was refused: the field and the kind of value (never the text). */
export function crmRefusal(error: unknown): { field: string; reason: string } | null {
  if (error instanceof ApiError && error.code === "crm_rejected") return error.details as { field: string; reason: string };
  return null;
}

export function useCrmMeta() {
  const scope = useCrmScope();
  return useQuery({ queryKey: [...CRM_KEY, scope.id, "meta"], queryFn: () => crm<Meta>("/meta") });
}

export function useCases(filters: CaseFilters) {
  const scope = useCrmScope();
  return useQuery({
    queryKey: [...CRM_KEY, scope.id, "cases", filters],
    queryFn: () => crm<{ items: Case[] }>(`/cases${query({ ...filters })}`),
  });
}

export function useCase(id: string | undefined) {
  const scope = useCrmScope();
  return useQuery({ queryKey: [...CRM_KEY, scope.id, "case", id], queryFn: () => crm<Case>(`/cases/${id}`), enabled: !!id });
}

export function useClients(q: string, archived: boolean) {
  const scope = useCrmScope();
  return useQuery({
    queryKey: [...CRM_KEY, scope.id, "clients", q, archived],
    queryFn: () => crm<{ items: Client[] }>(`/clients${query({ q, archived })}`),
  });
}

export function useClient(id: string | undefined) {
  const scope = useCrmScope();
  return useQuery({
    queryKey: [...CRM_KEY, scope.id, "client", id],
    queryFn: () => crm<Client & { case_items: Case[] }>(`/clients/${id}`),
    enabled: !!id,
  });
}

export function useDebts() {
  const scope = useCrmScope();
  return useQuery({ queryKey: [...CRM_KEY, scope.id, "debts"], queryFn: () => crm<Debts>("/debts") });
}

/** The client already known for this phone, checked while it is typed. */
export function usePhoneLookup(phone: string) {
  const digits = phone.replace(/\D/g, "");
  const scope = useCrmScope();
  return useQuery({
    queryKey: [...CRM_KEY, scope.id, "lookup", digits],
    queryFn: () => crm<{ match: Client | null }>(`/clients/lookup${query({ phone })}`),
    enabled: digits.length >= 9,
  });
}

export function useTemplates(archived = false) {
  const scope = useCrmScope();
  return useQuery({
    queryKey: [...CRM_KEY, scope.id, "templates", archived],
    queryFn: () => crm<{ items: DocTemplate[] }>(`/doc-templates${query({ archived })}`),
  });
}

export function useLeadReport(year: number, month: number | null) {
  const scope = useCrmScope();
  return useQuery({
    queryKey: [...CRM_KEY, scope.id, "report", year, month],
    queryFn: () => crm<LeadReport>(`/reports/leads${query({ year, month })}`),
  });
}

export function useUniversities(archived = false) {
  const scope = useCrmScope();
  return useQuery({
    queryKey: [...CRM_KEY, scope.id, "universities", archived],
    queryFn: () => crm<{ items: University[] }>(`/universities${query({ archived })}`),
    enabled: scope.personal,
  });
}

export function useMoney(year: number, month: number | null) {
  const scope = useCrmScope();
  return useQuery({
    queryKey: [...CRM_KEY, scope.id, "money", year, month],
    queryFn: () => crm<MoneyOverview>(`/money${query({ year, month })}`),
    enabled: scope.personal,
  });
}

export function useCrmMutation<TArgs, TResult = Case>(fn: (args: TArgs) => Promise<TResult>) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: (result) => {
      if (result && typeof result === "object" && "id" in result && "events" in result) {
        queryClient.setQueryData([...CRM_KEY, scopeId, "case", (result as unknown as Case).id], result);
      }
      void queryClient.invalidateQueries({ queryKey: CRM_KEY });
      void queryClient.invalidateQueries({ queryKey: ["audit"] });
    },
  });
}

export const crmApi = {
  createCase: (body: Record<string, unknown>) => crm<Case>("/cases", { method: "POST", body }),
  updateCase: (id: string, body: Record<string, unknown>) => crm<Case>(`/cases/${id}`, { method: "PATCH", body }),
  setStage: (id: string, stage: number, outcome?: string) => crm<Case>(`/cases/${id}/stage`, { method: "POST", body: { stage, outcome } }),
  close: (id: string, reason: string, comment: string) => crm<Case>(`/cases/${id}/close`, { method: "POST", body: { reason, comment: comment || null } }),
  reopen: (id: string) => crm<Case>(`/cases/${id}/reopen`, { method: "POST" }),
  addPayment: (id: string, body: Record<string, unknown>) => crm<Case>(`/cases/${id}/payments`, { method: "POST", body }),
  updatePayment: (id: string, body: Record<string, unknown>) => crm<Case>(`/payments/${id}`, { method: "PATCH", body }),
  deletePayment: (id: string) => crm<Case>(`/payments/${id}`, { method: "DELETE" }),
  receive: (id: string, received_date: string, rate?: string) =>
    crm<Case>(`/payments/${id}/receive`, { method: "POST", body: { received_date, rate: rate || null } }),
  unreceive: (id: string) => crm<Case>(`/payments/${id}/unreceive`, { method: "POST" }),
  rate: (day: string, currency = "USD") => crm<{ date: string; rate: string; set_date: string }>(`/rates/${day}${query({ currency: currency === "USD" ? undefined : currency })}`),
  updateClient: (id: string, body: Record<string, unknown>) => crm<Client>(`/clients/${id}`, { method: "PATCH", body }),
  archive: (id: string, archived: boolean) => crm<Client>(`/clients/${id}/${archived ? "archive" : "restore"}`, { method: "POST" }),
  addManager: (name: string) => crm<Manager>("/managers", { method: "POST", body: { name } }),
  updateManager: (id: string, body: { name?: string; active?: boolean }) => crm<Manager>(`/managers/${id}`, { method: "PATCH", body }),
  // CRM-2: document checklists
  createTemplate: (body: Record<string, unknown>) => crm<DocTemplate>("/doc-templates", { method: "POST", body }),
  updateTemplate: (id: string, body: Record<string, unknown>) => crm<DocTemplate>(`/doc-templates/${id}`, { method: "PATCH", body }),
  copyTemplate: (id: string, body: Record<string, unknown>) => crm<DocTemplate>(`/doc-templates/${id}/copy`, { method: "POST", body }),
  applyTemplate: (caseId: string, templateId: string) => crm<Case>(`/cases/${caseId}/docs/apply`, { method: "POST", body: { template_id: templateId } }),
  addDoc: (caseId: string, body: Record<string, unknown>) => crm<Case>(`/cases/${caseId}/docs`, { method: "POST", body }),
  updateDoc: (id: string, body: Record<string, unknown>) => crm<Case>(`/case-docs/${id}`, { method: "PATCH", body }),
  // lead statuses
  addLeadStatus: (body: Record<string, unknown>) => crm<LeadStatus>("/lead-statuses", { method: "POST", body }),
  updateLeadStatus: (id: number, body: Record<string, unknown>) => crm<LeadStatus>(`/lead-statuses/${id}`, { method: "PATCH", body }),
  setLeadStatus: (caseId: string, leadStatusId: number | null, callDate: string) =>
    crm<Case>(`/cases/${caseId}/lead-status`, { method: "POST", body: { lead_status_id: leadStatusId, call_date: callDate } }),
  // universities and commissions (Personal only)
  addUniversity: (body: Record<string, unknown>) => crm<University>("/universities", { method: "POST", body }),
  updateUniversity: (id: string, body: Record<string, unknown>) => crm<University>(`/universities/${id}`, { method: "PATCH", body }),
  addCommission: (caseId: string, body: Record<string, unknown>) => crm<Case>(`/cases/${caseId}/commissions`, { method: "POST", body }),
  updateCommission: (id: string, body: Record<string, unknown>) => crm<Case>(`/commissions/${id}`, { method: "PATCH", body }),
  deleteCommission: (id: string) => crm<Case>(`/commissions/${id}`, { method: "DELETE" }),
  receiveCommission: (id: string, body: Record<string, unknown>) => crm<Case>(`/commissions/${id}/receive`, { method: "POST", body }),
  unreceiveCommission: (id: string) => crm<Case>(`/commissions/${id}/unreceive`, { method: "POST" }),
  moneySettings: (body: Record<string, unknown>) => crm<MoneyOverview["goal"]>("/money/settings", { method: "PATCH", body }),
};
