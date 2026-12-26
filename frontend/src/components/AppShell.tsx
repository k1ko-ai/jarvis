import { useTranslation } from "react-i18next";
import { NavLink, Outlet, useLocation } from "react-router-dom";
import { useAuth } from "../auth/AuthProvider";
import { OfflineBanner } from "../offline/OfflineScreens";
import { WorkspaceSwitcher } from "../workspace/WorkspaceSwitcher";
import { EmergencyStopButton, KillSwitchBanner } from "./EmergencyStop";
import ErrorBoundary from "./ErrorBoundary";
import { StatusIndicator } from "./StatusIndicator";
import { UpdateBanner } from "./UpdateBanner";

/** Phase 1–2 sections; the rest of the Blueprint navigation arrives with its phase. */
export const NAV_ITEMS = [
  { to: "/", key: "dashboard", icon: "◧" },
  { to: "/chat", key: "chat", icon: "✦" },
  { to: "/crm", key: "crm", icon: "◎" },
  { to: "/tasks", key: "tasks", icon: "☑" },
  { to: "/projects", key: "projects", icon: "▤" },
  { to: "/memory", key: "memory", icon: "◈" },
  { to: "/activity", key: "activity", icon: "≋" },
  { to: "/settings", key: "settings", icon: "⚙" },
] as const;

export function AppShell() {
  const { t } = useTranslation();
  const { lock, connection } = useAuth();
  const location = useLocation();

  return (
    <div className="shell">
      <header className="topbar">
        <div className="topbar__brand">
          <span className="brand">JARVIS</span>
          <StatusIndicator />
        </div>
        <WorkspaceSwitcher />
        <div className="topbar__actions">
          <button type="button" className="icon-btn" aria-label={t("auth.lockNow")} title={t("auth.lockNow")} onClick={() => void lock()}>🔒︎</button>
          <EmergencyStopButton />
        </div>
      </header>
      <nav className="sidenav" aria-label={t("nav.menu")}>
        {NAV_ITEMS.map((item) => (
          <NavLink key={item.to} to={item.to} end={item.to === "/"} className="nav-link">
            <span className="nav-link__icon" aria-hidden="true">{item.icon}</span>
            <span className="nav-link__label">{t(`nav.${item.key}`)}</span>
          </NavLink>
        ))}
      </nav>
      <main className="content">
        {connection === "offline" && <OfflineBanner working={false} />}
        <UpdateBanner />
        <KillSwitchBanner />
        <ErrorBoundary resetKey={location.pathname}>
          <Outlet />
        </ErrorBoundary>
      </main>
    </div>
  );
}
