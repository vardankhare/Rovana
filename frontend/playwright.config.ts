import { defineConfig } from "@playwright/test";
import os from "node:os";
import path from "node:path";

const E2E_RUNTIME_DIR =
  process.env.ROVANA_E2E_RUNTIME_DIR ||
  path.join(os.tmpdir(), "rovana_e2e_browser_runtime");

const E2E_RESULTS_DIR = path.join(os.tmpdir(), "rovana_playwright_artifacts");

export default defineConfig({
  testDir: "./e2e",
  outputDir: E2E_RESULTS_DIR,
  timeout: 60_000,
  expect: {
    timeout: 12_000,
  },
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [["list"]],
  use: {
    baseURL: "http://127.0.0.1:3101",
    channel: "chrome",
    headless: true,
    viewport: { width: 1280, height: 800 },
    screenshot: "only-on-failure",
    trace: "retain-on-failure",
    video: "off",
  },
  webServer: [
    {
      command: "python e2e/start_isolated_backend.py",
      url: "http://127.0.0.1:8101/api/v1/health",
      reuseExistingServer: false,
      timeout: 45_000,
      env: {
        ...process.env,
        ROVANA_E2E_RUNTIME_DIR: E2E_RUNTIME_DIR,
      },
    },
    {
      command: "npx next dev -H 127.0.0.1 -p 3101",
      url: "http://127.0.0.1:3101",
      reuseExistingServer: false,
      timeout: 90_000,
      env: {
        ...process.env,
        NEXT_PUBLIC_API_URL: "http://127.0.0.1:8101/api/v1",
        NEXT_TELEMETRY_DISABLED: "1",
      },
    },
  ],
});
