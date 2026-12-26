import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";
import type { Plugin } from "vite";

// The dev server proxies the API and WebSocket so the UI and API share one origin,
// exactly like production where FastAPI serves frontend/dist.
const env = (globalThis as { process?: { env: Record<string, string | undefined> } }).process?.env ?? {};
const backend = env.JARVIS_BACKEND_URL ?? "http://127.0.0.1:8000";

// F-29: when the app was built, shown in Settings, so the phone can be checked for the new version
const now = new Date();
const two = (n: number) => String(n).padStart(2, "0");
const build = `${now.getFullYear()}-${two(now.getMonth() + 1)}-${two(now.getDate())} ${two(now.getHours())}:${two(now.getMinutes())}`;
// F-49: a unique id per build; open pages compare it with dist/version.json and offer «Обновить»
const buildId = `${build} ${now.getTime().toString(36)}`;

const versionFile: Plugin = {
  name: "jarvis-version",
  apply: "build",
  generateBundle() {
    this.emitFile({ type: "asset", fileName: "version.json", source: JSON.stringify({ build: buildId }) });
  },
};

export default defineConfig({
  plugins: [react(), versionFile],
  define: { __BUILD__: JSON.stringify(build), __BUILD_ID__: JSON.stringify(buildId) },
  server: {
    port: 1420,
    strictPort: true,
    watch: { ignored: ["**/src-tauri/**"] },
    proxy: {
      "/api": { target: backend, ws: true },
    },
  },
  test: {
    environment: "jsdom",
    setupFiles: ["./src/test-setup.ts"],
    include: ["src/**/*.test.{ts,tsx}"],
    // 5 s per test was too tight on the laptop under load: three different untouched tests timed out
    // in the full runs of L-2 (№9, №13, №14); the flaky-tests task (F-8, F-45) looks at the causes.
    testTimeout: 15_000,
  },
});
