import { expect, test } from "@playwright/test";
import {
  E2E_API_BASE,
  ageTrackingSignal,
  attachBrowserErrorCollector,
  clearTrackingRateLimit,
  createIsolatedUserToken,
  injectAuthenticatedSession,
  interceptExternalNetwork,
} from "./fixtures";

test.describe("Phase 7A — Real-Time Tracking WebSocket, Deviation, Recovery & Network Failures", () => {
  test("Passenger browser receives live WS route progress, deviation alert, recovery, stale ETA suppression, offline reconnect, page reload resync & trip termination", async ({
    browser,
    request,
  }) => {
    const runTag = `${Date.now().toString().slice(-6)}`;
    const adminAuth = createIsolatedUserToken(
      "e2e_admin@example.test",
      "Admin Track",
      "admin"
    );
    const drvAuth = createIsolatedUserToken(
      `e2e_drv_trk_${runTag}@example.test`,
      "Driver Track",
      "driver"
    );
    const paxAuth = createIsolatedUserToken(
      `e2e_pax_trk_${runTag}@example.test`,
      "Passenger Track",
      "commuter"
    );

    // Isolated fixture setup: approved driver + vehicle + published trip + passenger booking + in_progress tracking active
    const drv = await (
      await request.post(`${E2E_API_BASE}/drivers`, {
        headers: { Authorization: `Bearer ${drvAuth.token}` },
        data: {
          license_number: `DL-7AT-${runTag}`,
          license_expiry: new Date(Date.now() + 900 * 86400_000).toISOString(),
          experience_years: 7,
          home_city: "Mumbai",
        },
      })
    ).json();
    const veh = await (
      await request.post(`${E2E_API_BASE}/vehicles`, {
        headers: { Authorization: `Bearer ${drvAuth.token}` },
        data: {
          category: "Sedan",
          make_model: "Honda City Track",
          plate_number: `MH02K${runTag}`,
          color: "White",
          fuel_type: "Petrol",
          total_seat_capacity: 5,
          passenger_seat_capacity: 4,
          luggage_capacity: 3,
          wheelchair_accessible: false,
        },
      })
    ).json();

    await request.post(`${E2E_API_BASE}/admin/fleet/drivers/${drv.id}/review`, {
      headers: { Authorization: `Bearer ${adminAuth.token}` },
      data: { decision: "approve", reason: "Track test DL" },
    });
    await request.post(`${E2E_API_BASE}/admin/fleet/vehicles/${veh.id}/review`, {
      headers: { Authorization: `Bearer ${adminAuth.token}` },
      data: { decision: "approve", reason: "Track test RC" },
    });

    const depAt = new Date(Date.now() + 4 * 3600_000).toISOString();
    const trip = await (
      await request.post(`${E2E_API_BASE}/driver-trips`, {
        headers: { Authorization: `Bearer ${drvAuth.token}` },
        data: {
          vehicle_id: veh.id,
          origin_location_id: "csmt",
          destination_location_id: "airport_t2",
          waypoint_location_ids: ["dadar"],
          scheduled_departure_at: depAt,
          seat_capacity: 4,
        },
      })
    ).json();

    const rr = await (
      await request.post(`${E2E_API_BASE}/ride-requests`, {
        headers: { Authorization: `Bearer ${paxAuth.token}` },
        data: {
          pickup_location_id: "csmt",
          drop_location_id: "airport_t2",
          departure_at: depAt,
          time_window_mins: 30,
          seat_count: 1,
        },
      })
    ).json();
    const run = await (
      await request.post(`${E2E_API_BASE}/match-offers/run`, {
        headers: { Authorization: `Bearer ${paxAuth.token}` },
        data: { request_id: rr.id },
      })
    ).json();
    const off = run.offers.find(
      (o: { offer_type: string }) => o.offer_type === "shared_trip"
    );
    const bk = await (
      await request.post(`${E2E_API_BASE}/match-offers/${off.id}/accept`, {
        headers: { Authorization: `Bearer ${paxAuth.token}` },
      })
    ).json();

    await request.post(`${E2E_API_BASE}/driver-trips/${trip.id}/start`, {
      headers: { Authorization: `Bearer ${drvAuth.token}` },
    });
    await request.post(`${E2E_API_BASE}/trips/${trip.id}/tracking/start`, {
      headers: { Authorization: `Bearer ${drvAuth.token}` },
    });

    // Open passenger browser on /bookings/[bookingId]
    const paxCtx = await browser.newContext();
    await interceptExternalNetwork(paxCtx);
    const paxPage = await paxCtx.newPage();
    const errors = attachBrowserErrorCollector(paxPage);
    await injectAuthenticatedSession(paxPage, paxAuth.token, paxAuth.user);

    await paxPage.goto(`/bookings/${bk.id}`);
    await expect(
      paxPage.getByRole("heading", { name: /Live Vehicle Location/i })
    ).toBeVisible();
    await expect(paxPage.getByText("Connected", { exact: true })).toBeVisible();
    await expect(paxPage.getByText(/Awaiting GPS/i).first()).toBeVisible();

    const baseMs = Date.now() - 38_000;
    const sendGps = async (lat: number, lon: number, offsetS: number) => {
      clearTrackingRateLimit(trip.id);
      const r = await request.post(
        `${E2E_API_BASE}/trips/${trip.id}/tracking/location`,
        {
          headers: { Authorization: `Bearer ${drvAuth.token}` },
          data: {
            latitude: lat,
            longitude: lon,
            accuracy_m: 10.0,
            speed_mps: 11.0,
            recorded_at: new Date(baseMs + offsetS * 1000).toISOString(),
          },
        }
      );
      expect(r.status()).toBe(200);
    };

    // 1. Live GPS Fix -> updates UI in real-time via WebSocket (no reload)
    await sendGps(19.014, 72.8472, 0);
    await expect(paxPage.getByText("Live Signal")).toBeVisible();
    await expect(paxPage.getByRole("progressbar")).toBeVisible();
    await expect(paxPage.getByText(/km left/i)).toBeVisible();
    await expect(paxPage.getByText(/~?\d+ min/i).first()).toBeVisible();

    await sendGps(19.0178, 72.8478, 8);
    await expect(paxPage.getByText(/On Planned Route/i)).toBeVisible();

    // 2. Sustained off-route GPS -> Passenger sees live Deviation warning banner & badge
    await sendGps(19.021, 72.852, 14);
    await sendGps(19.024, 72.8535, 20);
    await sendGps(19.027, 72.855, 27);
    await expect(paxPage.getByText(/Off Route/i).first()).toBeVisible();
    await expect(paxPage.getByText(/off the planned corridor/i)).toBeVisible();

    // 3. Recovery GPS -> transitions cleanly back on route
    await sendGps(19.031, 72.8522, 32);
    await sendGps(19.035, 72.8536, 37);
    await expect(paxPage.getByText(/Back On Route|On Planned Route/i).first()).toBeVisible();

    // 4. Page Refresh resynchronization preserves latest state via snapshot
    await paxPage.reload();
    await expect(paxPage.getByText("Connected", { exact: true })).toBeVisible();
    await expect(paxPage.getByRole("progressbar")).toBeVisible();

    // 5. Network offline interruption -> Honest offline state -> Online recovery & WS reconnect
    await paxCtx.setOffline(true);
    await expect(
      paxPage.getByText(/Disconnected \(Offline\)|Device offline/i).first()
    ).toBeVisible();
    await paxCtx.setOffline(false);
    await expect(paxPage.getByText("Connected", { exact: true })).toBeVisible();

    // 6. Stale GPS signal (> 45s old) suppresses misleading numeric ETA cleanly
    ageTrackingSignal(trip.id, 90);
    await paxPage.reload();
    await expect(paxPage.getByText("Stale Signal", { exact: true })).toBeVisible();
    await expect(paxPage.getByText(/ETA paused \(stale signal\)/i)).toBeVisible();

    // 7. Complete trip -> WS receives termination and UI clears live location & ETA
    await request.post(`${E2E_API_BASE}/driver-trips/${trip.id}/complete`, {
      headers: { Authorization: `Bearer ${drvAuth.token}` },
    });
    await expect(paxPage.getByText("Tracking Stopped").first()).toBeVisible();
    await expect(paxPage.getByText("Trip completed")).toBeVisible();

    // Reload reflects completed trip status cleanly with cleared GPS coordinates
    await paxPage.reload();
    await expect(paxPage.getByText("Trip Ended").first()).toBeVisible();

    expect(errors).toEqual([]);
    await paxCtx.close();
  });

  test("Unauthorized tracking access revokes gracefully & full seat allocation blocks second passenger cleanly", async ({
    browser,
    request,
  }) => {
    const runTag = `${Date.now().toString().slice(-6)}`;
    const adminAuth = createIsolatedUserToken(
      "e2e_admin@example.test",
      "Admin Edge",
      "admin"
    );
    const drvAuth = createIsolatedUserToken(
      `e2e_drv_edge_${runTag}@example.test`,
      "Driver Edge",
      "driver"
    );
    const pax1Auth = createIsolatedUserToken(
      `e2e_pax1_edge_${runTag}@example.test`,
      "Passenger One",
      "commuter"
    );
    const pax2Auth = createIsolatedUserToken(
      `e2e_pax2_edge_${runTag}@example.test`,
      "Passenger Two",
      "commuter"
    );

    const drv = await (
      await request.post(`${E2E_API_BASE}/drivers`, {
        headers: { Authorization: `Bearer ${drvAuth.token}` },
        data: {
          license_number: `DL-EDGE-${runTag}`,
          license_expiry: new Date(Date.now() + 900 * 86400_000).toISOString(),
          experience_years: 4,
          home_city: "Mumbai",
        },
      })
    ).json();
    const veh = await (
      await request.post(`${E2E_API_BASE}/vehicles`, {
        headers: { Authorization: `Bearer ${drvAuth.token}` },
        data: {
          category: "Mini",
          make_model: "Tata Tiago Edge",
          plate_number: `MH03E${runTag}`,
          color: "Blue",
          fuel_type: "Petrol",
          total_seat_capacity: 2,
          passenger_seat_capacity: 1,
          luggage_capacity: 4,
          wheelchair_accessible: false,
        },
      })
    ).json();

    await request.post(`${E2E_API_BASE}/admin/fleet/drivers/${drv.id}/review`, {
      headers: { Authorization: `Bearer ${adminAuth.token}` },
      data: { decision: "approve", reason: "Edge DL ok" },
    });
    await request.post(`${E2E_API_BASE}/admin/fleet/vehicles/${veh.id}/review`, {
      headers: { Authorization: `Bearer ${adminAuth.token}` },
      data: { decision: "approve", reason: "Edge RC ok" },
    });

    const depAt = new Date();
    depAt.setDate(depAt.getDate() + 1);
    depAt.setHours(14, 0, 0, 0);

    const trip = await (
      await request.post(`${E2E_API_BASE}/driver-trips`, {
        headers: { Authorization: `Bearer ${drvAuth.token}` },
        data: {
          vehicle_id: veh.id,
          origin_location_id: "csmt",
          destination_location_id: "airport_t2",
          waypoint_location_ids: ["dadar"],
          scheduled_departure_at: depAt.toISOString(),
          seat_capacity: 1,
        },
      })
    ).json();

    // Both passengers match against the 1-seat trip before booking closes it
    const req1 = await (
      await request.post(`${E2E_API_BASE}/ride-requests`, {
        headers: { Authorization: `Bearer ${pax1Auth.token}` },
        data: {
          pickup_location_id: "csmt",
          drop_location_id: "airport_t2",
          departure_at: depAt.toISOString(),
          time_window_mins: 30,
          seat_count: 1,
        },
      })
    ).json();
    const req2 = await (
      await request.post(`${E2E_API_BASE}/ride-requests`, {
        headers: { Authorization: `Bearer ${pax2Auth.token}` },
        data: {
          pickup_location_id: "csmt",
          drop_location_id: "airport_t2",
          departure_at: depAt.toISOString(),
          time_window_mins: 30,
          seat_count: 1,
        },
      })
    ).json();

    const run1 = await (
      await request.post(`${E2E_API_BASE}/match-offers/run`, {
        headers: { Authorization: `Bearer ${pax1Auth.token}` },
        data: { request_id: req1.id },
      })
    ).json();
    const run2 = await (
      await request.post(`${E2E_API_BASE}/match-offers/run`, {
        headers: { Authorization: `Bearer ${pax2Auth.token}` },
        data: { request_id: req2.id },
      })
    ).json();

    const offer1 = run1.offers.find(
      (o: { offer_type: string; target_trip_id?: string }) => o.offer_type === "shared_trip"
    );
    const offer2 = run2.offers.find(
      (o: { offer_type: string; target_trip_id?: string }) => o.offer_type === "shared_trip"
    );
    expect(offer1).toBeTruthy();
    expect(offer2).toBeTruthy();

    // Second passenger opens /matches while offer2 is still pending, BEFORE first passenger claims the sole seat
    const pax2Ctx = await browser.newContext();
    await interceptExternalNetwork(pax2Ctx);
    const pax2Page = await pax2Ctx.newPage();
    await injectAuthenticatedSession(pax2Page, pax2Auth.token, pax2Auth.user);

    await pax2Page.goto(`/matches?request_id=${req2.id}`);
    const acceptBtn2 = pax2Page.getByRole("button", { name: /^Accept Ride$/i }).first();
    await expect(acceptBtn2).toBeVisible();

    // First passenger accepts the sole available seat first (invalidating competing seat-full offers)
    const acc1 = await request.post(`${E2E_API_BASE}/match-offers/${offer1.id}/accept`, {
      headers: { Authorization: `Bearer ${pax1Auth.token}` },
    });
    expect(acc1.status()).toBe(201);

    // Second passenger now attempts to accept the stale/seat-exhausted offer in the UI -> backend rejects gracefully
    await acceptBtn2.click();
    const confirmDialog = pax2Page.getByRole("dialog", {
      name: /Confirm Shared Ride Booking/i,
    });
    await confirmDialog
      .getByRole("button", { name: /Confirm & Accept Ride/i })
      .click();
    await expect(
      pax2Page.getByRole("alert").filter({ hasText: /capacity|seat|luggage|available|full|expired|invalidated|cancelled|conflict|status/i }).first()
    ).toBeVisible();

    // Non-participant passenger cannot view another trip's detail or tracking
    await pax2Page.goto(`/shared-trips/${trip.id}`);
    await expect(
      pax2Page.getByText(/restricted|denied|not a participant|Unable to load|not authorized/i).first()
    ).toBeVisible();

    await pax2Ctx.close();
  });
});
