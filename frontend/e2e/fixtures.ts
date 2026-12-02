import { execFileSync } from "node:child_process";
import os from "node:os";
import path from "node:path";
import type { BrowserContext, Page } from "@playwright/test";

export const E2E_API_BASE = "http://127.0.0.1:8101/api/v1";
export const E2E_RUNTIME_DIR =
  process.env.ROVANA_E2E_RUNTIME_DIR ||
  path.join(os.tmpdir(), "rovana_e2e_browser_runtime");

const DB_HELPER_PATH = path.resolve(__dirname, "e2e_db_helper.py");

// Minimal 1x1 transparent PNG so map tiles never hit public external CDNs in tests
const TRANSPARENT_PNG = Buffer.from(
  "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII=",
  "base64"
);

export function runDbHelper(command: string, ...args: string[]): string {
  return execFileSync("python", [DB_HELPER_PATH, command, ...args], {
    env: {
      ...process.env,
      ROVANA_E2E_RUNTIME_DIR: E2E_RUNTIME_DIR,
    },
    encoding: "utf8",
  }).trim();
}

export function createIsolatedUserToken(
  email: string,
  fullName: string,
  role: "commuter" | "driver" | "admin" = "commuter"
): { token: string; user: Record<string, unknown> } {
  const raw = runDbHelper("create-user-token", email, fullName, role);
  return JSON.parse(raw) as { token: string; user: Record<string, unknown> };
}

export function setIsolatedOtp(email: string, code: string): void {
  runDbHelper("set-otp", email, code);
}

export function clearTrackingRateLimit(tripId: string): void {
  runDbHelper("clear-rate-limit", tripId);
}

export function ageTrackingSignal(tripId: string, seconds: number): void {
  runDbHelper("age-signal", tripId, String(seconds));
}

export async function interceptExternalNetwork(
  pageOrContext: Page | BrowserContext
): Promise<void> {
  await pageOrContext.route("**/*", async (route) => {
    const url = route.request().url();
    // Strictly permit local E2E servers; intercept external tile/OSRM/image CDNs
    if (
      url.startsWith("http://127.0.0.1:3101") ||
      url.startsWith("http://127.0.0.1:8101") ||
      url.startsWith("http://localhost:3101") ||
      url.startsWith("http://localhost:8101") ||
      url.startsWith("ws://127.0.0.1:8101") ||
      url.startsWith("data:") ||
      url.startsWith("blob:")
    ) {
      await route.continue();
      return;
    }

    if (url.includes("router.project-osrm.org")) {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          code: "Ok",
          routes: [
            {
              geometry: {
                type: "LineString",
                coordinates: [
                  [72.8347, 18.9401],
                  [72.8478, 19.0178],
                  [72.8744, 19.0974],
                ],
              },
            },
          ],
        }),
      });
      return;
    }

    if (
      url.includes("arcgisonline.com") ||
      url.includes("openstreetmap.fr") ||
      url.includes("unsplash.com") ||
      url.endsWith(".png") ||
      url.endsWith(".jpg")
    ) {
      await route.fulfill({
        status: 200,
        contentType: "image/png",
        body: TRANSPARENT_PNG,
      });
      return;
    }

    await route.abort("blockedbyclient");
  });
}

export function attachBrowserErrorCollector(page: Page): string[] {
  const errors: string[] = [];
  page.on("pageerror", (err) => {
    errors.push(`pageerror: ${err.message}`);
  });
  page.on("console", (msg) => {
    if (msg.type() === "error") {
      const txt = msg.text();
      // Expected offline/401/403 network tests can log HTTP fetch errors cleanly
      if (!txt.includes("Failed to load resource")) {
        errors.push(`console.error: ${txt}`);
      }
    }
  });
  return errors;
}

export async function injectAuthenticatedSession(
  page: Page,
  token: string,
  user: Record<string, unknown>
): Promise<void> {
  await page.addInitScript(
    ([tok, usrJson]) => {
      window.localStorage.setItem("rovana_token", tok);
      window.localStorage.setItem("rovana_user", usrJson);
    },
    [token, JSON.stringify(user)]
  );
}
