/** L-2 profiles (D-66): «Владелец» and «DREAMS», their versions and the questionnaire without a model. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, ApiError } from "./client";

export type ProfileName = "owner" | "dreams";

export const OWNER_FIELDS = ["name", "address", "languages", "style", "work_hours", "priorities"] as const;
export const DREAMS_FIELDS = [
  "services", "countries", "average_check", "stages", "managers", "phone", "goals_2027",
  "price_list", "study_prices", "university_commissions", "client_documents", "timelines", "office_hours", "client_style", "prohibitions",
] as const;
export const FIELDS: Record<ProfileName, readonly string[]> = { owner: OWNER_FIELDS, dreams: DREAMS_FIELDS };
export const LONG_FIELDS = new Set(["style", "priorities", "services", "stages", "managers", "goals_2027", "price_list", "study_prices", "university_commissions", "client_documents", "timelines", "client_style", "prohibitions"]);

export interface ProfileData {
  version: number | null;
  updated_at: string | null;
  fields: Record<string, string>;
  limits: Record<string, number>;
  total_limit: number;
}

export interface InterviewState {
  status: "none" | "asking" | "review";
  step?: number;
  total: number;
  profile?: ProfileName;
  field?: string;
  value?: string;
  answers?: Record<ProfileName, Record<string, string>>;
  expires_at?: string | null;
  /** How full each profile will be after «Подтвердить», and its limit. */
  used?: Record<ProfileName, number>;
  limits?: Record<ProfileName, number>;
}

export interface Profiles { owner: ProfileData; dreams: ProfileData; timezone: string; interview: InterviewState }

export interface ProfileVersion { version: number; status: string; source: string; changed_fields: string[]; created_at: string }

/** Why a text was refused: the field and the kind of value (never the text itself). */
export interface Refusal { profile: ProfileName; field: string; reason?: string; limit?: number; used?: number }

export function refusalOf(error: unknown): Refusal | null {
  if (error instanceof ApiError && (error.code === "profile_rejected" || error.code === "profile_too_long")) {
    return error.details as unknown as Refusal;
  }
  return null;
}

/** «заполни профиль» typed in the Personal chat opens the questionnaire (L-2 plan §3.1). */
export function isProfileCommand(text: string): boolean {
  return /^(заполни(ть)?\s+(мой\s+)?профиль|profil(im|ni)\s+to['‘’ʻ`]?ldir|fill\s+(in\s+)?(my\s+)?profile)[.!]?$/i.test(text.trim());
}

export const PROFILE_KEY = ["profile"];

export function useProfiles() {
  return useQuery({ queryKey: PROFILE_KEY, queryFn: () => api<Profiles>("/profile") });
}

export function useVersions(profile: ProfileName) {
  return useQuery({
    queryKey: [...PROFILE_KEY, "versions", profile],
    queryFn: () => api<{ items: ProfileVersion[] }>(`/profile/${profile}/versions`),
  });
}

function useRefresh() {
  const queryClient = useQueryClient();
  return () => {
    void queryClient.invalidateQueries({ queryKey: PROFILE_KEY });
    void queryClient.invalidateQueries({ queryKey: ["audit"] });
  };
}

export function useSaveProfile() {
  const refresh = useRefresh();
  return useMutation({
    mutationFn: ({ profile, fields }: { profile: ProfileName; fields: Record<string, string> }) =>
      api<ProfileData & { saved: boolean }>(`/profile/${profile}`, { method: "PUT", body: { fields } }),
    onSuccess: refresh,
    onError: refresh, // a refusal is in the Journal
  });
}

export function useRollback() {
  const refresh = useRefresh();
  return useMutation({
    mutationFn: ({ profile, version }: { profile: ProfileName; version: number }) =>
      api<ProfileData>(`/profile/${profile}/rollback`, { method: "POST", body: { version } }),
    onSuccess: refresh,
    onError: refresh,
  });
}

export type InterviewStep = "start" | "answer" | "skip" | "back" | "finish" | "edit" | "confirm" | "discard";

export function useInterview() {
  const refresh = useRefresh();
  return useMutation({
    mutationFn: ({ step, text }: { step: InterviewStep; text?: string }) =>
      api<unknown>(`/profile/interview/${step}`, { method: "POST", body: step === "answer" ? { text: text ?? "" } : undefined }),
    onSuccess: refresh,
    onError: refresh,
  });
}
