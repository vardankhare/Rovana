import { expect, test } from "@playwright/test";
import {
  E2E_API_BASE,
  attachBrowserErrorCollector,
  createIsolatedUserToken,
  injectAuthenticatedSession,
  interceptExternalNetwork,
  setIsolatedOtp,
} from "./fixtures";

test.describe("Phase 7A — Authentication & Passenger E2E Journey", () => {
  test("Passenger navigates unauthenticated guard -> real OTP login -> ride request -> match -> accept booking -> live tracking card -> cancel booking -> logout", async ({
    page,
    request,
  }) => {
    const errors = attachBrowserErrorCollector(page);
    await interceptExternalNetwork(page);

    const runTag = `${Date.now().toString().slice(-6)}`;

    // Prepare a pre-approved isolated driver + published trip via isolated E2E backend API
    const adminAuth = createIsolatedUserToken(
      "e2e_admin@example.test",
      "E2E Admin",
      "admin"
    );
    const drvAuth = createIsolatedUserToken(
      `e2e_drv_${runTag}@example.test`,
      "E2E Driver One",
      "driver"
    );

    const drvRes = await request.post(`${E2E_API_BASE}/drivers`, {
      headers: { Authorization: `Bearer ${drvAuth.token}` },
      data: {
        license_number: `DL-E2E-${runTag}`,
        license_expiry: new Date(Date.now() + 900 * 86400_000).toISOString(),
        experience_years: 6,
        home_city: "Mumbai",
      },
    });
    expect(drvRes.status()).toBe(201);
    const drvId = (await drvRes.json()).id as string;

    const vehRes = await request.post(`${E2E_API_BASE}/vehicles`, {
      headers: { Authorization: `Bearer ${drvAuth.token}` },
      data: {
        category: "Sedan",
        make_model: "Maruti Ciaz E2E",
        plate_number: `MH01T${runTag}`,
        color: "Silver",
        fuel_type: "Petrol",
        total_seat_capacity: 5,
        passenger_seat_capacity: 4,
        luggage_capacity: 3,
        wheelchair_accessible: false,
      },
    });
    expect(vehRes.status()).toBe(201);
    const vehId = (await vehRes.json()).id as string;

    await request.post(`${E2E_API_BASE}/admin/fleet/drivers/${drvId}/review`, {
      headers: { Authorization: `Bearer ${adminAuth.token}` },
      data: { decision: "approve", reason: "Verified E2E DL" },
    });
    await request.post(`${E2E_API_BASE}/admin/fleet/vehicles/${vehId}/review`, {
      headers: { Authorization: `Bearer ${adminAuth.token}` },
      data: { decision: "approve", reason: "Verified E2E RC" },
    });

    // Deterministic tomorrow 10:00 local time so driver & passenger share identical future departure cleanly
    const depDate = new Date();
    depDate.setDate(depDate.getDate() + 1);
    depDate.setHours(10, 0, 0, 0);
    const pad2 = (n: number) => String(n).padStart(2, "0");
    const localDateStr = `${depDate.getFullYear()}-${pad2(depDate.getMonth() + 1)}-${pad2(
      depDate.getDate()
    )}`;
    const localTimeStr = `${pad2(depDate.getHours())}:${pad2(depDate.getMinutes())}`;

    const pubRes = await request.post(`${E2E_API_BASE}/driver-trips`, {
      headers: { Authorization: `Bearer ${drvAuth.token}` },
      data: {
        vehicle_id: vehId,
        origin_location_id: "csmt",
        destination_location_id: "airport_t2",
        waypoint_location_ids: ["dadar"],
        scheduled_departure_at: depDate.toISOString(),
        seat_capacity: 4,
      },
    });
    expect(pubRes.status()).toBe(201);
    const publishedTripId = (await pubRes.json()).id as string;

    // 1. Open home page, inspect heading & click protected Book route before login -> sees AuthGuard gate
    await page.goto("/");
    await expect(
      page.getByRole("heading", { level: 1 })
    ).toBeVisible();

    await page.goto("/trips");
    await expect(
      page.getByRole("heading", { name: /Sign In to View/i })
    ).toBeVisible();

    // 2. Navigate to /login and complete real 2-step OTP auth via UI + isolated DB OTP helper
    const paxEmail = `e2e_pax_${runTag}@example.test`;
    await page.goto("/login");
    await page.getByLabel(/Email Address/i).fill(paxEmail);
    await page.getByRole("button", { name: /Send Verification Code/i }).click();

    await expect(
      page.getByRole("textbox", { name: "Verification digit 1 of 6" })
    ).toBeVisible();

    // Set known OTP on the isolated test DB record created by /auth/send-code
    setIsolatedOtp(paxEmail, "424242");
    for (let i = 0; i < 6; i++) {
      await page
        .getByRole("textbox", { name: `Verification digit ${i + 1} of 6` })
        .fill(i % 2 === 0 ? "4" : "2");
    }
    await page.getByRole("button", { name: /Verify & Sign In/i }).click();

    // Redirects to authenticated view; navigate to /book
    await page.waitForURL((u) => !u.pathname.startsWith("/login"));
    await page.goto("/book");
    await expect(
      page.getByRole("heading", { name: /Request a Shared Ride/i })
    ).toBeVisible();

    // 3. Submit normalized ride request CSMT -> Airport T2 matching driver trip departure
    await page.locator("#pickup-hub").selectOption("csmt");
    await page.locator("#dropoff-hub").selectOption("airport_t2");
    await page.locator('input[type="date"]').first().fill(localDateStr);
    await page.locator('input[type="time"]').first().fill(localTimeStr);
    await page.getByRole("button", { name: /Submit Ride Request/i }).click();

    // 4. Wait for creation status banner, click Find Database Matches & proceed to /matches
    const findMatchesBtn = page.getByRole("button", {
      name: /Find Database Matches/i,
    });
    await expect(findMatchesBtn).toBeVisible();
    await findMatchesBtn.click();
    await page.waitForURL(/\/matches/);

    // Trigger match run if needed or inspect auto-loaded offers
    const acceptOfferBtn = page
      .getByRole("button", { name: /^Accept Ride$/i })
      .first();
    if (!(await acceptOfferBtn.isVisible().catch(() => false))) {
      await page.getByRole("button", { name: /Run Database Matching|Find Matches/i }).first().click();
    }
    await expect(acceptOfferBtn).toBeVisible();
    await acceptOfferBtn.click();

    const confirmDialog = page.getByRole("dialog", {
      name: /Confirm Shared Ride Booking/i,
    });
    await expect(confirmDialog).toBeVisible();
    await confirmDialog
      .getByRole("button", { name: /Confirm & Accept Ride/i })
      .click();

    // 5. Navigates or opens booking detail -> inspect confirmation, live tracking card & shared trip
    await expect(page.getByText(/Booking Confirmed|Shared Trip/i).first()).toBeVisible();
    await page.goto("/trips");
    const viewDetailsLink = page
      .getByRole("link", { name: /Booking Details/i })
      .first();
    await expect(viewDetailsLink).toBeVisible();
    await viewDetailsLink.click();

    await page.waitForURL(/\/bookings\//);
    await expect(
      page.getByRole("heading", { name: /Live Vehicle Location/i })
    ).toBeVisible();
    await expect(
      page.getByText(/once your driver starts the trip/i)
    ).toBeVisible();

    // Navigate to Shared Trip view and confirm trip status & back link
    await page.getByRole("link", { name: /View Shared Trip/i }).click();
    await page.waitForURL(new RegExp(`/shared-trips/${publishedTripId}`));
    await expect(
      page.getByRole("heading", { name: /Live Vehicle Location/i })
    ).toBeVisible();

    // 6. Return to booking details and cancel permitted upcoming booking cleanly
    await page.goto("/trips");
    const cancelBtn = page.getByRole("button", { name: /Cancel Booking/i }).first();
    await expect(cancelBtn).toBeVisible();
    await cancelBtn.click();

    const cancelDialog = page.getByRole("dialog");
    await expect(cancelDialog).toBeVisible();
    await cancelDialog.getByRole("button", { name: /Confirm Cancellation/i }).click();
    await expect(page.getByText(/cancelled/i).first()).toBeVisible();

    // 7. Logout clears session cleanly & blocks protected routes again
    await page.getByRole("button", { name: /Sign Out/i }).first().click();
    await page.goto("/book");
    await expect(
      page.getByRole("heading", { name: /Sign In to/i })
    ).toBeVisible();

    expect(errors).toEqual([]);
  });

  test("Invalid authentication token in storage clears session gracefully without loop", async ({
    page,
  }) => {
    await interceptExternalNetwork(page);
    await injectAuthenticatedSession(page, "invalid.jwt.token", {
      id: "usr_fake",
      email: "fake@example.test",
      full_name: "Fake User",
      role: "commuter",
      is_verified: true,
      is_active: true,
    });
    await page.goto("/trips");
    await expect(
      page.getByRole("heading", { name: /Sign In to View/i })
    ).toBeVisible();
  });
});
