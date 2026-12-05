import { Navigate, Route, Routes } from "react-router-dom";
import { useEffect } from "react";
import { useAuth } from "./auth/AuthProvider";
import { ConnectingScreen, LockScreen, PinLoginScreen, PinSetupScreen, UnpairedScreen } from "./auth/AuthScreens";
import { useSettings } from "./api/hooks";
import { AppShell } from "./components/AppShell";
import { setLanguage } from "./i18n";
import ActivityPage from "./pages/ActivityPage";
import AiProvidersPage from "./pages/AiProvidersPage";
import ChatPage from "./pages/ChatPage";
import DashboardPage from "./pages/DashboardPage";
import ProjectsPage from "./pages/ProjectsPage";
import SettingsPage from "./pages/SettingsPage";
import TasksPage from "./pages/TasksPage";
import { WorkspaceProvider } from "./workspace/WorkspaceProvider";
import { useLiveEvents } from "./ws/useLiveEvents";

function SignedInApp() {
  useLiveEvents();
  const settings = useSettings();
  useEffect(() => {
    if (settings.data) setLanguage(settings.data.language);
  }, [settings.data]);

  return (
    <WorkspaceProvider>
      <Routes>
        <Route element={<AppShell />}>
          <Route index element={<DashboardPage />} />
          <Route path="chat" element={<ChatPage />} />
          <Route path="tasks" element={<TasksPage />} />
          <Route path="projects" element={<ProjectsPage />} />
          <Route path="activity" element={<ActivityPage />} />
          <Route path="settings" element={<SettingsPage />} />
          <Route path="settings/ai" element={<AiProvidersPage />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Route>
      </Routes>
    </WorkspaceProvider>
  );
}

export default function App() {
  const { state, retry } = useAuth();
  switch (state.kind) {
    case "connecting":
    case "offline":
      return <ConnectingScreen offline={state.kind === "offline"} onRetry={retry} />;
    case "unpaired":
      return <UnpairedScreen reason={state.reason} />;
    case "pin_login":
      return <PinLoginScreen />;
    case "pin_setup":
      return <PinSetupScreen />;
    case "locked":
      return <LockScreen />;
    case "ready":
      return <SignedInApp />;
  }
}
