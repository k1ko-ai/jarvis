/** «Карта JARVIS» (D-51): GET /system/map — services, their state and limits; never keys or addresses. */
import { useQuery } from "@tanstack/react-query";
import { api } from "./client";
import type { Budget } from "./types";

export interface MapService {
  id: string; // "provider:<id>", "azure", "elevenlabs"
  kind: string;
  name: string;
  enabled: boolean;
  key_set: boolean;
  status: string | null;
  used_for: string[]; // model roles, "fallback:<role>", "talk", "stt", "tts"
  limits: Budget[];
}

export interface JarvisMap {
  parts: {
    remote_access: "tailnet" | "off";
    kill_switch: boolean;
    memory: { available: boolean; encrypted: boolean; embedder: string | null };
    backups: { password_set: boolean; count: number; last_success_at: string | null; stale: boolean };
  };
  services: MapService[];
  limits: { global_ai: Budget; voice: Budget; talk: Budget };
  voice: { correct: boolean; engines: Record<string, string[]> };
  talk: { model: string; memory: boolean };
}

export function useJarvisMap() {
  return useQuery({ queryKey: ["jarvis-map"], queryFn: () => api<JarvisMap>("/system/map") });
}
