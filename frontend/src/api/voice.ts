/** Voice API (Phase 3V, API_SPECIFICATION §11). Audio goes as a raw body and comes back as a blob. */
import { useQuery } from "@tanstack/react-query";
import { api, ApiError, getSessionToken } from "./client";

export type VoiceLanguage = "ru" | "uz" | "en";

export interface VoiceUsage { month: string; stt_seconds: number; tts_chars: number; cost_usd: number; limit_usd: number }

export interface VoiceSettings {
  region: string;
  languages: string[];
  voices: Record<VoiceLanguage, string>;
  monthly_limit_usd: number;
  price_stt_per_hour_usd: number;
  price_tts_per_million_chars_usd: number;
  /** F-11, F-12: words Azure should expect (phrase list), one list per language */
  phrases: Record<VoiceLanguage, string[]>;
  key_set: boolean;
  usage: VoiceUsage;
  max_seconds: number;
}

export type VoiceSettingsUpdate = Partial<Omit<VoiceSettings, "key_set" | "usage" | "max_seconds">>;

export interface Transcript { text: string; language: VoiceLanguage | null; confidence: number; duration_s: number }

export interface VoiceTestResult { ok: boolean; voices?: number; step?: string; error?: { code: string; message: string }; latency_ms: number }

/** Below this the recognised text is highlighted for checking (VOICE_SYSTEM §3). */
export const LOW_CONFIDENCE = 0.6;

export function useVoiceSettings() {
  return useQuery({ queryKey: ["voice-settings"], queryFn: () => api<VoiceSettings>("/voice/settings") });
}

export const saveVoiceSettings = (body: VoiceSettingsUpdate) => api<VoiceSettings>("/voice/settings", { method: "PUT", body });
export const saveVoiceKey = (value: string) => api<void>("/voice/key", { method: "PUT", body: { value } });
export const deleteVoiceKey = () => api<void>("/voice/key", { method: "DELETE" });
export const testVoice = () => api<VoiceTestResult>("/voice/test", { method: "POST" });

async function raw(path: string, init: RequestInit & { workspaceId?: string }): Promise<Response> {
  const headers: Record<string, string> = { ...(init.headers as Record<string, string>) };
  const token = getSessionToken();
  if (token) headers.Authorization = `Bearer ${token}`;
  if (init.workspaceId) headers["X-Workspace-Id"] = init.workspaceId;
  let response: Response;
  try {
    response = await fetch(`/api/v1${path}`, { ...init, headers });
  } catch {
    throw new ApiError(0, "network", "Network error");
  }
  if (!response.ok) {
    const payload = (await response.json().catch(() => null)) as { error?: { code: string; message: string } } | null;
    throw new ApiError(response.status, payload?.error?.code ?? "internal_error", payload?.error?.message ?? "");
  }
  return response;
}

/** F-11: the language is chosen before recording; Azure's language guess mixed up ru, uz and en. */
export async function transcribe(workspaceId: string | undefined, wav: Blob, language: VoiceLanguage): Promise<Transcript> {
  const response = await raw(`/voice/transcribe?language=${language}`, {
    method: "POST", workspaceId, body: wav, headers: { Accept: "application/json", "Content-Type": "audio/wav" },
  });
  return (await response.json()) as Transcript;
}

export async function speak(workspaceId: string | undefined, messageId: string, signal?: AbortSignal): Promise<Blob> {
  const response = await raw("/voice/speak", {
    method: "POST", workspaceId, signal, body: JSON.stringify({ message_id: messageId }),
    headers: { Accept: "audio/mpeg", "Content-Type": "application/json" },
  });
  return response.blob();
}

/** «Прослушать» in Settings → Голос: a fixed sample in a voice that may not be saved yet. */
export async function previewVoice(language: VoiceLanguage, voice: string): Promise<Blob> {
  const response = await raw("/voice/preview", {
    method: "POST", body: JSON.stringify({ language, voice }),
    headers: { Accept: "audio/mpeg", "Content-Type": "application/json" },
  });
  return response.blob();
}
