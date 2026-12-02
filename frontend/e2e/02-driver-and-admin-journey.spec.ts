import { expect, test } from "@playwright/test";
import {
  attachBrowserErrorCollector,
  clearTrackingRateLimit,
  createIsolatedUserToken,
  injectAuthenticatedSession,
  interceptExternalNetwork,
} from "./fixtures";

test.describe("Phase 7A — Driver Onboarding, Admin Approval, Fleet Publishing & RBAC", () => {
  test("Non-admin user cannot access /admin while Admin approves pending Driver/Vehicle and Driver completes full trip with simulated GPS", async ({
    browser,
  }) => {
    const runTag = `${Date.now().toString().slice(-6)}`;
    const driverLicense = `MH02-${runTag}`;
    const vehiclePlate = `MH01E${runTag}`;

    const driverAuth = createIsolatedUserToken(
      `e2e_drv_j_${runTag}@example.test`,
      "Rohan Driver",
      "driver"
    );
    const adminAuth = createIsolatedUserToken(
      "e2e_admin@example.test",
      "Admin Inspector",
      "admin"
    );
    const paxAuth = createIsolatedUserToken(
      `e2e_pax_rbac_${runTag}@example.test`,
      "Standard Commuter",
      "commuter"
    );

    // 1. Standard commuter cannot access /admin UI (403 Authorization Required + sidebar link hidden)
    const commuterCtx = await browser.newContext();
    await interceptExternalNetwork(commuterCtx);
    const commuterPage = await commuterCtx.newPage();
    await injectAuthenticatedSession(commuterPage, paxAuth.token, paxAuth.user);
    await commuterPage.goto("/admin");
    await expect(
      commuterPage.getByRole("heading", {
        name: /Administrator Authorization Required/i,
      })
    ).toBeVisible();
    await expect(
      commuterPage
        .getByRole("navigation")
        .getByRole("link", { name: /Admin & Analytics/i })
    ).toHaveCount(0);
    await commuterCtx.close();

    // 2. Driver onboards profile + registers vehicle, encounters approval prerequisite
    const drvCtx = await browser.newContext({
      permissions: ["geolocation"],
      geolocation: { latitude: 19.014, longitude: 72.8472, accuracy: 12 },
    });
    await interceptExternalNetwork(drvCtx);
    const drvPage = await drvCtx.newPage();
    const drvErrors = attachBrowserErrorCollector(drvPage);

    await injectAuthenticatedSession(drvPage, driverAuth.token, driverAuth.user);
    await drvPage.goto("/driver");

    await expect(
      drvPage.getByRole("heading", { name: /Driver Fleet & Ride Publishing/i }).first()
    ).toBeVisible();

    await drvPage.locator("#driver-license-no").fill(driverLicense);
    await drvPage.locator("#driver-license-expiry").fill("2029-12-31");
    await drvPage.locator("#driver-exp-years").fill("5");
    await drvPage.locator("#driver-home-city").fill("Mumbai");
    await drvPage.getByRole("button", { name: /Submit Onboarding Profile/i }).click();

    // Creating a profile persists pending state and auto-advances driver to Vehicles Fleet tab
    await expect(drvPage.getByText(/^pending$/i).first()).toBeVisible();
    await expect(
      drvPage.getByRole("tab", { name: /Vehicles Fleet/i })
    ).toHaveAttribute("aria-selected", "true");

    // Register vehicle on Vehicles Fleet tab; once registered, fleet counter updates to 1 (0 of 1 eligible)
    await drvPage.locator("#veh-make-model").fill("Tata Nexon EV");
    await drvPage.locator("#veh-plate").fill(vehiclePlate);
    await drvPage.getByRole("button", { name: /Register Vehicle/i }).click();
    await expect(
      drvPage.getByRole("tab", { name: /Vehicles Fleet \(1\)/i })
    ).toBeVisible();
    await expect(drvPage.getByText(/0 of 1 eligible/i)).toBeVisible();

    // Check Publish Shared Ride tab enforces admin approval prerequisite gate before admin approves
    await drvPage.getByRole("tab", { name: /Publish Shared Ride/i }).click();
    await expect(
      drvPage.getByRole("heading", {
        name: /Ride Publishing Locked Until Verification Complete/i,
      })
    ).toBeVisible();

    // 3. Admin signs in -> verifies Overview Analytics -> opens Fleet Approvals -> approves Driver & Vehicle -> checks Trips/Bookings
    const admCtx = await browser.newContext();
    await interceptExternalNetwork(admCtx);
    const admPage = await admCtx.newPage();
    const admErrors = attachBrowserErrorCollector(admPage);
    await injectAuthenticatedSession(admPage, adminAuth.token, adminAuth.user);
    await admPage.goto("/admin");

    await expect(
      admPage.getByRole("heading", { name: /Admin Operations Dashboard/i })
    ).toBeVisible();
    await expect(
      admPage.getByText(/Pending Driver|Normalized Platform/i).first()
    ).toBeVisible();

    await admPage.getByRole("button", { name: /Fleet Approvals/i }).click();
    await expect(admPage.getByText(driverLicense)).toBeVisible();

    // Approve driver profile and wait for server acknowledgement before verifying vehicle (actionLockRef guard)
    const approveDriverBtn = admPage.getByRole("button", { name: /^Approve Driver$/i }).first();
    await expect(approveDriverBtn).toBeVisible();
    await approveDriverBtn.click();
    await expect(admPage.getByText(/Driver .* updated/i)).toBeVisible();

    const verifyVehBtn = admPage.getByRole("button", { name: /^Verify Vehicle$/i }).first();
    await expect(verifyVehBtn).toBeVisible();
    await verifyVehBtn.click();
    await expect(admPage.getByText(new RegExp(`Vehicle ${vehiclePlate} updated`, "i"))).toBeVisible();

    // Verify Trips, Bookings Oversight & Tracking Health tabs are accessible
    await admPage.getByRole("button", { name: /Trip Management/i }).click();
    await expect(admPage.getByRole("button", { name: /Bookings & Offers/i })).toBeVisible();
    await admPage.getByRole("button", { name: /Bookings & Offers/i }).click();
    await admPage.getByRole("button", { name: /Tracking Health/i }).click();
    await expect(admPage.getByText(/Tracking/i).first()).toBeVisible();
    await admCtx.close();

    // 4. Approved driver reloads /driver -> publishes trip -> manages -> starts trip -> simulates GPS -> completes trip
    await drvPage.reload();
    await drvPage.getByRole("tab", { name: /Publish Shared Ride/i }).click();
    await expect(
      drvPage.getByRole("heading", { name: /Publish a Shared Ride/i })
    ).toBeVisible();

    const dep = new Date();
    dep.setDate(dep.getDate() + 1);
    dep.setHours(11, 0, 0, 0);
    const pad2 = (n: number) => String(n).padStart(2, "0");
    await drvPage.locator("#pub-origin").selectOption("csmt");
    await drvPage.locator("#pub-dest").selectOption("airport_t2");
    await drvPage.locator("#pub-waypoint").selectOption("dadar");
    await drvPage
      .locator("#pub-date")
      .fill(`${dep.getFullYear()}-${pad2(dep.getMonth() + 1)}-${pad2(dep.getDate())}`);
    await drvPage
      .locator("#pub-time")
      .fill(`${pad2(dep.getHours())}:${pad2(dep.getMinutes())}`);

    await drvPage.getByRole("button", { name: /Publish Shared Ride/i }).click();
    await expect(drvPage.getByText(/published|CSMT/i).first()).toBeVisible();

    // Open My Published Rides & enter Trip Management page
    await drvPage.getByRole("tab", { name: /My Published Rides/i }).click();
    const manageLink = drvPage.getByRole("link", { name: /Inspect \/ Edit/i }).first();
    await expect(manageLink).toBeVisible();
    await manageLink.click();

    await drvPage.waitForURL(/\/driver\/trips\//);
    const tripUrl = drvPage.url();
    const tripId = decodeURIComponent(tripUrl.split("/driver/trips/")[1].split("?")[0]);

    // Start Trip via Driver UI
    await drvPage.getByRole("button", { name: /Start Trip/i }).click();
    await expect(
      drvPage.getByRole("heading", { name: /Live GPS Tracking Control/i })
    ).toBeVisible();

    // Activate browser GPS tracking -> geolocation (19.014, 72.8472) uploads automatically!
    await drvPage.getByRole("button", { name: /Start Live GPS/i }).click();
    await expect(drvPage.getByText(/Confirmed Fix: 19\.0140, 72\.8472/i)).toBeVisible();
    await expect(drvPage.getByText(/Progress:/i)).toBeVisible();

    // Push a second simulated device position along Dadar after passing client 3s & backend 2s anti-flood intervals
    await drvPage.waitForTimeout(3200);
    clearTrackingRateLimit(tripId);
    await drvCtx.setGeolocation({ latitude: 19.0178, longitude: 72.8478, accuracy: 10 });
    await drvPage.waitForTimeout(300);
    const retryGpsBtn = drvPage.getByRole("button", { name: /^Retry GPS$/i });
    const connectGpsBtn = drvPage.getByRole("button", {
      name: /^Connect Device GPS$/i,
    });
    if (await retryGpsBtn.isVisible().catch(() => false)) {
      await retryGpsBtn.click();
    } else if (await connectGpsBtn.isVisible().catch(() => false)) {
      await connectGpsBtn.click();
    }
    await expect(drvPage.getByText(/Confirmed Fix: 19\.0178, 72\.8478/i)).toBeVisible();

    // Complete Trip via Driver UI -> stops GPS tracking cleanly
    await drvPage.getByRole("button", { name: /Complete Trip/i }).click();
    await expect(
      drvPage.getByText(/Live tracking is unavailable because this trip is completed/i)
    ).toBeVisible();

    expect(drvErrors).toEqual([]);
    expect(admErrors).toEqual([]);
    await drvCtx.close();
  });
});
