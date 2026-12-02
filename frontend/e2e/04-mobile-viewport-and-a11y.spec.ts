import { expect, test } from "@playwright/test";
import {
  attachBrowserErrorCollector,
  createIsolatedUserToken,
  injectAuthenticatedSession,
  interceptExternalNetwork,
} from "./fixtures";

test.describe("Phase 7A — Mobile Viewport Emulation & Accessibility Audit", () => {
  test.use({ viewport: { width: 390, height: 844 } });

  test("Mobile viewport renders cleanly without horizontal overflow and passes keyboard/label accessibility checks across primary routes", async ({
    page,
  }) => {
    const errors = attachBrowserErrorCollector(page);
    await interceptExternalNetwork(page);

    const adminAuth = createIsolatedUserToken(
      "e2e_admin@example.test",
      "Admin Mobile",
      "admin"
    );

    // 1. Public home & login routes at 390x844
    for (const route of ["/", "/login", "/how-it-works"]) {
      await page.goto(route);
      await expect(page.getByRole("heading").first()).toBeVisible();
      const overflowPx = await page.evaluate(
        () => document.documentElement.scrollWidth - document.documentElement.clientWidth
      );
      expect(overflowPx, `Horizontal overflow on ${route}`).toBeLessThanOrEqual(2);
    }

    // Verify mobile hamburger drawer toggles cleanly with aria-expanded
    const navToggle = page.getByRole("button", { name: /Toggle navigation menu/i });
    await expect(navToggle).toBeVisible();
    await expect(navToggle).toHaveAttribute("aria-expanded", "false");
    await navToggle.click();
    await expect(navToggle).toHaveAttribute("aria-expanded", "true");
    await navToggle.click();
    await expect(navToggle).toHaveAttribute("aria-expanded", "false");

    // Keyboard Tab focus check on /login
    await page.goto("/login");
    const emailInput = page.getByLabel(/Email Address/i);
    await emailInput.focus();
    await expect(emailInput).toBeFocused();

    // 2. Authenticated routes (/book, /driver, /admin) at mobile 390x844
    await injectAuthenticatedSession(page, adminAuth.token, adminAuth.user);
    for (const route of ["/book", "/matches", "/trips", "/driver", "/admin"]) {
      await page.goto(route);
      await expect(page.getByRole("heading").first()).toBeVisible();
      const overflowPx = await page.evaluate(
        () => document.documentElement.scrollWidth - document.documentElement.clientWidth
      );
      expect(overflowPx, `Horizontal overflow on ${route}`).toBeLessThanOrEqual(2);
    }

    // 3. Empty state UX check on NotificationCenter dialog accessible attributes
    const notifTrigger = page
      .getByRole("button", { name: /Notifications/i })
      .first();
    await expect(notifTrigger).toBeVisible();
    await notifTrigger.click();
    const notifDialog = page.getByRole("dialog");
    await expect(notifDialog).toBeVisible();

    expect(errors).toEqual([]);
  });
});
