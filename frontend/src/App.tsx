import { Navigate, Route, Routes } from "react-router-dom";
import { lazy, Suspense, useEffect } from "react";
import { useAuth } from "./auth/AuthProvider";
import { ConnectingScreen, LockScreen, PinLoginScreen, PinSetupScreen, UnpairedScreen } from "./auth/AuthScreens";
import { useSettings } from "./api/hooks";
import { AppShell } from "./components/AppShell";
import { setLanguage } from "./i18n";
import ActivityPage from "./pages/ActivityPage";
import DashboardPage from "./pages/DashboardPage";
import ProjectsPage from "./pages/ProjectsPage";
import SettingsPage from "./pages/SettingsPage";
import TasksPage from "./pages/TasksPage";
import { WorkspaceProvider } from "./workspace/WorkspaceProvider";
import { useLiveEvents } from "./ws/useLiveEvents";
import { useOfflineSync } from "./offline/OfflineProvider";
import { OfflineApp, OfflineBanner, OfflineUnlockScreen } from "./offline/OfflineScreens";

// Chat (markdown renderer) and AI providers are loaded on first visit to keep the first load small.
const ChatPage = lazy(() => import("./pages/ChatPage"));
const AiProvidersPage = lazy(() => import("./pages/AiProvidersPage"));
const MemoryPage = lazy(() => import("./pages/MemoryPage"));
const BackupPage = lazy(() => import("./pages/BackupPage"));
const MapPage = lazy(() => import("./pages/MapPage"));
const LearningPage = lazy(() => import("./pages/LearningPage"));
const ProfilePage = lazy(() => import("./pages/ProfilePage"));
const ProfileInterview = lazy(() => import("./pages/ProfileInterview"));
const CrmPage = lazy(() => import("./pages/crm/CrmPage"));
const CrmCasePage = lazy(() => import("./pages/crm/CrmCasePage"));
const CrmClientPage = lazy(() => import("./pages/crm/CrmPage").then((m) => ({ default: m.CrmClientPage })));

function SignedInApp() {
  useLiveEvents();
  useOfflineSync(); // Phase 3M: send the phone's outbox, refresh its encrypted copy
  const settings = useSettings();
  useEffect(() => {
    if (settings.data) setLanguage(settings.data.language);
  }, [settings.data]);

  return (
    <WorkspaceProvider>
      <Routes>
        <Route element={<AppShell />}>
          <Route index element={<DashboardPage />} />
          <Route path="chat" element={<Suspense fallback={null}><ChatPage /></Suspense>} />
          <Route path="crm" element={<Suspense fallback={null}><CrmPage /></Suspense>} />
          <Route path="crm/cases/:id" element={<Suspense fallback={null}><CrmCasePage /></Suspense>} />
          <Route path="crm/clients/:id" element={<Suspense fallback={null}><CrmClientPage /></Suspense>} />
          <Route path="tasks" element={<TasksPage />} />
          <Route path="projects" element={<ProjectsPage />} />
          <Route path="memory" element={<Suspense fallback={null}><MemoryPage /></Suspense>} />
          <Route path="activity" element={<ActivityPage />} />
          <Route path="settings" element={<SettingsPage />} />
          <Route path="settings/backup" element={<Suspense fallback={null}><BackupPage /></Suspense>} />
          <Route path="settings/map" element={<Suspense fallback={null}><MapPage /></Suspense>} />
          <Route path="settings/learning" element={<Suspense fallback={null}><LearningPage /></Suspense>} />
          <Route path="settings/profile" element={<Suspense fallback={null}><ProfilePage /></Suspense>} />
          <Route path="settings/profile/interview" element={<Suspense fallback={null}><ProfileInterview /></Suspense>} />
          <Route path="settings/ai" element={<Suspense fallback={null}><AiProvidersPage /></Suspense>} />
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
      return <ConnectingScreen offline={false} onRetry={retry} />;
    case "offline":
      return (
        <ConnectingScreen offline wiped={state.wiped} onRetry={retry}>
          <OfflineBanner working={false} />
        </ConnectingScreen>
      );
    case "offline_locked":
      return <OfflineUnlockScreen />;
    case "offline_ready":
      return <OfflineApp />;
    case "unpaired":
      return <UnpairedScreen reason={state.reason} link={"link" in state ? state.link : undefined} />;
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
