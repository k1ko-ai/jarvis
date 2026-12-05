import { useTranslation } from "react-i18next";
import { useHealth } from "../api/hooks";

export function StatusIndicator() {
  const { t } = useTranslation();
  const health = useHealth();
  if (health.isPending) {
    return <span className="status" aria-busy="true"><span className="status__dot" aria-hidden="true" /><span className="status__label">…</span></span>;
  }
  const state = health.isError ? "offline" : health.data.kill_switch ? "stopped" : health.data.status === "ok" ? "ok" : "degraded";
  return (
    <span className={`status status--${state}`} role="status" title={health.data ? `v${health.data.version}` : undefined}>
      <span className="status__dot" aria-hidden="true" />
      <span className="status__label">{t(`status.${state}`)}</span>
    </span>
  );
}
