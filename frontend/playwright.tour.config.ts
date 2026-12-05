import { defineConfig, devices } from "@playwright/test";

// The demo tour video (docs/DEMO_GUIDE.md). It drives the RUNNING local demo (filled with
// `python manage.py seed_demo`) - it starts no servers and changes very little data.
//   npx playwright test -c playwright.tour.config.ts
// The video is written to demo-tour-output/ (not committed).
export default defineConfig({
  testDir: "./tests/demo-tour",
  workers: 1,
  retries: 0,
  timeout: 45 * 60_000,
  reporter: "list",
  outputDir: "demo-tour-output",
  use: {
    ...devices["Desktop Chrome"],
    baseURL: process.env.DEMO_URL ?? "http://localhost:5173",
    viewport: { width: 1280, height: 720 },
    video: { mode: "on", size: { width: 1280, height: 720 } },
    actionTimeout: 20_000,
    navigationTimeout: 60_000,
  },
});
