import { defineConfig, devices } from "@playwright/test";

// Each viewport gets its own backend and database, so the suites never share state.
const python =
  (globalThis as { process?: { env: Record<string, string | undefined>; platform: string } }).process?.env.JARVIS_PYTHON ??
  ((globalThis as { process?: { platform: string } }).process?.platform === "win32" ? "../backend/.venv/Scripts/python.exe" : "python");

// Phase 3V: Chromium's fake microphone (a steady tone), allowed without a prompt; audio may play unattended.
const launchOptions = {
  args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", "--autoplay-policy=no-user-gesture-required"],
};

const servers = [
  { name: "desktop", port: 8765, use: { ...devices["Desktop Chrome"], viewport: { width: 1280, height: 800 }, launchOptions } },
  { name: "phone", port: 8766, use: { ...devices["Desktop Chrome"], viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true, launchOptions } },
  // Phase 3M: the owner's phone (iPhone 17 Pro Max) in WebKit, the engine of Safari on iOS; CRM-1 and CRM-2 there too.
  { name: "iphone", port: 8767, use: { ...devices["iPhone 17 Pro Max"] }, testMatch: /phase3m\.spec\.ts|phasecrm[12]\.spec\.ts|phaseuz1\.spec\.ts/ },
];

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  workers: 1,
  retries: 0,
  timeout: 60_000,
  expect: { timeout: 7_000 },
  reporter: [["list"]],
  use: { trace: "retain-on-failure", screenshot: "only-on-failure" },
  projects: servers.map((s) => ({
    name: s.name,
    testMatch: "testMatch" in s ? s.testMatch : undefined,
    // WebKit on Windows is several times slower than Chromium; the steps are the same.
    timeout: s.name === "iphone" ? 180_000 : undefined,
    use: { ...s.use, baseURL: `http://127.0.0.1:${s.port}` },
    metadata: { dataDir: `e2e/.data-${s.port}` },
  })),
  webServer: servers.map((s) => ({
    command: `"${python}" e2e/server.py ${s.port} e2e/.data-${s.port}`,
    url: `http://127.0.0.1:${s.port}/api/v1/health`,
    reuseExistingServer: false,
    timeout: 60_000,
    stdout: "pipe",
  })),
});
