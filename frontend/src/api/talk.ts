/** Live voice conversation settings (Phase 3V-3, D-32). The conversation itself is a WebSocket: voice/talk.ts. */
import { useQuery } from "@tanstack/react-query";
import { api } from "./client";

export type TalkModel = "gpt-realtime-2.1-mini" | "gpt-realtime-2.1";

export interface TalkSettings {
  model: TalkModel;
  voice: string;
  monthly_limit_usd: number;
  memory: boolean;
  wake_word: boolean; // F-33: answer only phrases with the name «Джарвис»
  models: TalkModel[];
  voices: string[];
  ready: boolean; // the OpenAI AI provider has a key
  usage: { month: string; seconds: number; cost_usd: number; limit_usd: number };
}

export type TalkSettingsUpdate = Partial<Pick<TalkSettings, "model" | "voice" | "monthly_limit_usd" | "memory" | "wake_word">>;

export function useTalkSettings() {
  return useQuery({ queryKey: ["talk-settings"], queryFn: () => api<TalkSettings>("/voice/talk/settings") });
}

export const saveTalkSettings = (body: TalkSettingsUpdate) => api<TalkSettings>("/voice/talk/settings", { method: "PUT", body });
