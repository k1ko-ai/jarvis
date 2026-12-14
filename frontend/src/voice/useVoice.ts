/** Why voice cannot be used right now (Phase 3V), or null when it can. */
import { useHealth } from "../api/hooks";
import { useVoiceSettings } from "../api/voice";
import { useAuth } from "../auth/AuthProvider";
import { useKillSwitchActive } from "../components/EmergencyStop";
import { useWorkspace } from "../workspace/WorkspaceProvider";

export type VoiceBlock = "not_configured" | "client_data" | "stopped" | "loading" | "offline";

/**
 * F-15: the laptop does not answer — the same signals as «Нет связи» at the top (the health check)
 * and the offline banner (two missed checks). Recognition, speech and sending all need the laptop.
 */
export function useLaptopUnreachable(): boolean {
  const health = useHealth();
  const { connection } = useAuth();
  return health.isError || connection === "offline";
}

export function useVoiceBlock(): VoiceBlock | null {
  const settings = useVoiceSettings();
  const { current } = useWorkspace();
  const stopped = useKillSwitchActive();
  const unreachable = useLaptopUnreachable();
  if (unreachable) return "offline";
  if (stopped) return "stopped";
  if (current?.contains_client_pii) return "client_data";
  if (settings.isLoading) return "loading";
  if (!settings.data?.key_set) return "not_configured";
  return null;
}
