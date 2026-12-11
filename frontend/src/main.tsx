import "@fontsource/inter/400.css";
import "@fontsource/inter/500.css";
import "@fontsource/inter/600.css";
import "@fontsource/jetbrains-mono/400.css";
import { QueryClientProvider } from "@tanstack/react-query";
import React from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import App from "./App";
import { createQueryClient } from "./api/queryClient";
import { AuthProvider } from "./auth/AuthProvider";
import { OfflineProvider } from "./offline/OfflineProvider";
import ErrorBoundary from "./components/ErrorBoundary";
import { ToastProvider } from "./components/Toasts";
import "./i18n";
import "./styles/tokens.css";
import "./styles/app.css";

const queryClient = createQueryClient();

// Phase 3M: the installed app (iPhone Home Screen) keeps its shell; API data is never cached here.
if (import.meta.env.PROD && "serviceWorker" in navigator && window.isSecureContext && /^https?:$/.test(window.location.protocol)) {
  window.addEventListener("load", () => {
    void navigator.serviceWorker.register("/sw.js", { scope: "/" }).catch(() => undefined);
  });
}

createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <ErrorBoundary>
      <QueryClientProvider client={queryClient}>
        <ToastProvider>
          <OfflineProvider>
            <AuthProvider>
              <BrowserRouter>
                <App />
              </BrowserRouter>
            </AuthProvider>
          </OfflineProvider>
        </ToastProvider>
      </QueryClientProvider>
    </ErrorBoundary>
  </React.StrictMode>,
);
