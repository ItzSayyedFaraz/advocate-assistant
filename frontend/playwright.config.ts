import { defineConfig, devices } from "@playwright/test";

// The full-stack tests start a real Django server (SQLite, emails written to files).
// PYTHON can point at the backend interpreter; defaults to the backend virtualenv.
const python =
  process.env.PYTHON ?? (process.platform === "win32" ? String.raw`.venv\Scripts\python.exe` : ".venv/bin/python");

export default defineConfig({
  testDir: "./tests/e2e",
  fullyParallel: false,
  workers: 1,
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? "github" : "list",
  use: { baseURL: "http://localhost:5174", trace: "on-first-retry" },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: [
    {
      command: `${python} e2e_server.py 8001`,
      cwd: "../backend",
      // (Not /health/: it answers 503 when Redis is absent, which Playwright treats as not ready.)
      url: "http://127.0.0.1:8001/api/v1/reference/courts/",
      reuseExistingServer: false,
      timeout: 120_000,
    },
    {
      command: "npm run dev -- --port 5174 --strictPort",
      url: "http://localhost:5174",
      env: { VITE_API_PROXY_TARGET: "http://127.0.0.1:8001" },
      reuseExistingServer: false,
      timeout: 60_000,
    },
  ],
});
