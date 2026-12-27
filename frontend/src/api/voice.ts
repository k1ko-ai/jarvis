/** Voice API (Phase 3V, API_SPECIFICATION §11). Audio goes as a raw body and comes back as a blob. */
import { useQuery } from "@tanstack/react-query";
import { api, ApiError, getSessionToken } from "./client";

export type VoiceLanguage = "ru" | "uz" | "en";
/** D-35: what the switch at the microphone sends; «auto» (the default) lets the service find the language. */
export type SpeechLanguage = VoiceLanguage | "auto";

/** Phase 3V-2 (D-30): recognition engines, tried in the order set per language. */
export type VoiceEngine = "azure" | "openai" | "elevenlabs";
export const ENGINES: VoiceEngine[] = ["azure", "openai", "elevenlabs"];
/** The chosen engine first, the others after it as fallbacks, in the usual order. */
export const withFirst = (engine: VoiceEngine): VoiceEngine[] => [engine, ...ENGINES.filter((e) => e !== engine)];

export interface VoiceUsage {
  month: string; stt_seconds: number; tts_chars: number; cost_usd: number; limit_usd: number;
  engine_seconds: Record<VoiceEngine, number>; correction_usd: number;
}

export interface DictionaryPair { wrong: string; right: string }

export interface VoiceSettings {
  region: string;
  languages: string[];
  voices: Record<VoiceLanguage, string>;
  monthly_limit_usd: number;
  price_stt_per_hour_usd: number;
  price_tts_per_million_chars_usd: number;
  /** F-11, F-12: words Azure should expect (phrase list), one list per language */
  phrases: Record<VoiceLanguage, string[]>;
  /** 3V-2: recognition order per language; the first engine that is set up is used */
  engines: Record<VoiceLanguage, VoiceEngine[]>;
  price_openai_per_hour_usd: number;
  price_elevenlabs_per_hour_usd: number;
  /** 3V-2: Claude fixes spelling and names after recognition */
  correct: boolean;
  /** 3V-2: «wrong → right» pairs the owner approved */
  dictionary: Record<VoiceLanguage, DictionaryPair[]>;
  key_set: boolean;
  engines_ready: Record<VoiceEngine, boolean>;
  votes: Record<VoiceLanguage, Record<VoiceEngine, number>>;
  usage: VoiceUsage;
  max_seconds: number;
}

export type VoiceSettingsUpdate = Partial<Omit<VoiceSettings, "key_set" | "engines_ready" | "votes" | "usage" | "max_seconds">>;

export interface Transcript {
  text: string;
  /** 3V-2: what the recogniser heard, before Claude's correction */
  original: string;
  corrected: boolean;
  engine: VoiceEngine;
  language: VoiceLanguage | null;
  confidence: number;
  duration_s: number;
}

export interface VoiceTestResult {
  ok: boolean; engine?: VoiceEngine; voices?: number | null; step?: string;
  error?: { code: string; message: string }; latency_ms: number;
}

export interface CompareResult {
  engine: VoiceEngine; ok: boolean; text?: string; confidence?: number;
  error?: { code: string; message: string }; latency_ms: number;
}

/** Below this the recognised text is highlighted for checking (VOICE_SYSTEM §3). */
export const LOW_CONFIDENCE = 0.6;

export function useVoiceSettings() {
  return useQuery({ queryKey: ["voice-settings"], queryFn: () => api<VoiceSettings>("/voice/settings") });
}

export const saveVoiceSettings = (body: VoiceSettingsUpdate) => api<VoiceSettings>("/voice/settings", { method: "PUT", body });
export type KeyEngine = "azure" | "elevenlabs"; // OpenAI uses the OpenAI provider's key
export const saveVoiceKey = (value: string, engine: KeyEngine = "azure") =>
  api<void>(`/voice/key?engine=${engine}`, { method: "PUT", body: { value } });
export const deleteVoiceKey = (engine: KeyEngine = "azure") => api<void>(`/voice/key?engine=${engine}`, { method: "DELETE" });
export const testVoice = (engine: VoiceEngine = "azure") => api<VoiceTestResult>(`/voice/test?engine=${engine}`, { method: "POST" });
export const voteEngine = (language: VoiceLanguage, engine: VoiceEngine) =>
  api<{ votes: VoiceSettings["votes"] }>("/voice/compare/vote", { method: "POST", body: { language, engine } });
export const resetVotes = () => api<{ votes: VoiceSettings["votes"] }>("/voice/compare/votes", { method: "DELETE" });
export const addToDictionary = (language: VoiceLanguage, wrong: string, right: string) =>
  api<VoiceSettings>("/voice/dictionary", { method: "POST", body: { language, wrong, right } });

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
export async function transcribe(workspaceId: string | undefined, wav: Blob, language: SpeechLanguage): Promise<Transcript> {
  const response = await raw(`/voice/transcribe?language=${language}`, {
    method: "POST", workspaceId, body: wav, headers: { Accept: "application/json", "Content-Type": "audio/wav" },
  });
  return (await response.json()) as Transcript;
}

/** 3V-2: one recording to every engine that is set up, results side by side (Settings → Голос). */
export async function compareEngines(wav: Blob, language: VoiceLanguage): Promise<CompareResult[]> {
  const response = await raw(`/voice/compare?language=${language}`, {
    method: "POST", body: wav, headers: { Accept: "application/json", "Content-Type": "audio/wav" },
  });
  return ((await response.json()) as { results: CompareResult[] }).results;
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

/** UZ-1 «Сравнить голоса»: phrases with numbered voices; which voice is which only after the reveal. */
export interface TtsPhrase { phrase: number; script: "latn" | "cyrl"; text: string; voices: number[] }
export interface TtsMark { score: number | null; note: string }
export interface TtsCompare {
  phrases: TtsPhrase[];
  marks: Record<string, TtsMark>;
  revealed: boolean;
  voices?: { n: number; label: string; average: number | null }[];
}
export const ttsMarkKey = (p: TtsPhrase, n: number) => `${p.phrase}-${p.script}:${n}`;
export const getTtsCompare = () => api<TtsCompare>("/voice/tts-compare");
export const markTts = (p: TtsPhrase, n: number, mark: TtsMark) =>
  api<TtsCompare>("/voice/tts-compare/mark", { method: "PUT", body: { phrase: p.phrase, script: p.script, n, ...mark } });
export const revealTts = () => api<TtsCompare>("/voice/tts-compare/reveal", { method: "POST" });
export async function playTts(phrase: number, n: number): Promise<Blob> {
  const response = await raw("/voice/tts-compare/play", {
    method: "POST", body: JSON.stringify({ phrase, n }),
    headers: { Accept: "audio/mpeg", "Content-Type": "application/json" },
  });
  return response.blob();
}
