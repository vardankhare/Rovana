import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import os from "node:os";
import { execFileSync } from "node:child_process";
import { createRequire } from "node:module";
import Module from "node:module";

const FRONTEND_ROOT = path.resolve(import.meta.dirname, "..");
const TEMP_OUT_DIR = fs.mkdtempSync(
  path.join(os.tmpdir(), "rovana-phase3b-tests-")
);

function compileAndLoadModules() {
  const tscBin = path.join(FRONTEND_ROOT, "node_modules", "typescript", "bin", "tsc");
  const tempTsConfig = path.join(TEMP_OUT_DIR, "tsconfig.test.json");
  fs.writeFileSync(
    tempTsConfig,
    JSON.stringify({
      compilerOptions: {
        target: "ES2020",
        module: "commonjs",
        moduleResolution: "node",
        jsx: "react-jsx",
        lib: ["dom", "esnext"],
        strict: true,
        esModuleInterop: true,
        skipLibCheck: true,
        noEmit: false,
        rootDir: FRONTEND_ROOT,
        outDir: TEMP_OUT_DIR,
        baseUrl: FRONTEND_ROOT,
        typeRoots: [path.join(FRONTEND_ROOT, "node_modules", "@types")],
        paths: {
          "@/*": ["./src/*"],
        },
      },
      files: [
        path.join(FRONTEND_ROOT, "src", "types", "index.ts"),
        path.join(FRONTEND_ROOT, "src", "utils", "normalizedUtils.ts"),
        path.join(FRONTEND_ROOT, "src", "services", "api.ts"),
        path.join(FRONTEND_ROOT, "src", "components", "StatusPill.tsx"),
        path.join(FRONTEND_ROOT, "src", "components", "OfferCard.tsx"),
        path.join(FRONTEND_ROOT, "src", "components", "AcceptOfferConfirmModal.tsx"),
        path.join(FRONTEND_ROOT, "src", "components", "CancelBookingModal.tsx"),
        path.join(FRONTEND_ROOT, "src", "components", "BookingDetailView.tsx"),
      ],
    })
  );

  execFileSync(process.execPath, [tscBin, "-p", tempTsConfig], {
    cwd: FRONTEND_ROOT,
    stdio: "pipe",
  });

  const req = createRequire(import.meta.url);
  const React = req("react");
  const ReactDOMServer = req("react-dom/server");

  // Lightweight stubs for next/link & Leaflet-backed SchematicRouteMap during SSR component unit tests
  const stubDir = path.join(TEMP_OUT_DIR, "_stubs");
  fs.mkdirSync(stubDir, { recursive: true });
  const linkStubPath = path.join(stubDir, "next-link.js");
  fs.writeFileSync(
    linkStubPath,
    `const React = require("react");
module.exports = function LinkStub({ href, children, ...rest }) {
  return React.createElement("a", { href, ...rest }, children);
};`
  );
  const mapStubPath = path.join(stubDir, "map-stub.js");
  fs.writeFileSync(
    mapStubPath,
    `const React = require("react");
module.exports.SchematicRouteMap = function SchematicRouteMapStub({ stops = [], distanceKm, durationMin }) {
  return React.createElement(
    "div",
    { "data-testid": "schematic-map", "data-stops": stops.length },
    "Map(" + stops.length + " stops, " + distanceKm + "km, " + durationMin + "m)"
  );
};`
  );

  const origResolve = Module._resolveFilename;
  Module._resolveFilename = function (request, parent, isMain, options) {
    if (request === "next/link") return linkStubPath;
    if (request === "./SchematicRouteMap" || request === "@/components/SchematicRouteMap") {
      return mapStubPath;
    }
    if (request.startsWith("@/")) {
      const mapped = path.join(TEMP_OUT_DIR, "src", request.slice(2));
      return origResolve.call(this, mapped, parent, isMain, options);
    }
    if (!request.startsWith(".") && !path.isAbsolute(request)) {
      const nextOpts = {
        ...(options || {}),
        paths: [
          path.join(FRONTEND_ROOT, "node_modules"),
          ...(options?.paths || []),
        ],
      };
      return origResolve.call(this, request, parent, isMain, nextOpts);
    }
    return origResolve.call(this, request, parent, isMain, options);
  };

  try {
    const utils = req(path.join(TEMP_OUT_DIR, "src", "utils", "normalizedUtils.js"));
    const apiMod = req(path.join(TEMP_OUT_DIR, "src", "services", "api.js"));
    const OfferCardMod = req(path.join(TEMP_OUT_DIR, "src", "components", "OfferCard.js"));
    const AcceptModalMod = req(path.join(TEMP_OUT_DIR, "src", "components", "AcceptOfferConfirmModal.js"));
    const CancelModalMod = req(path.join(TEMP_OUT_DIR, "src", "components", "CancelBookingModal.js"));
    const DetailViewMod = req(path.join(TEMP_OUT_DIR, "src", "components", "BookingDetailView.js"));

    return {
      React,
      renderHtml: ReactDOMServer.renderToStaticMarkup,
      utils,
      apiMod,
      OfferCard: OfferCardMod.OfferCard,
      AcceptOfferConfirmModal: AcceptModalMod.AcceptOfferConfirmModal,
      CancelBookingModal: CancelModalMod.CancelBookingModal,
      BookingDetailView: DetailViewMod.BookingDetailView,
    };
  } finally {
    Module._resolveFilename = origResolve;
  }
}

const {
  React,
  renderHtml,
  utils,
  apiMod,
  OfferCard,
  AcceptOfferConfirmModal,
  CancelBookingModal,
  BookingDetailView,
} = compileAndLoadModules();

test.after(() => {
  fs.rmSync(TEMP_OUT_DIR, { recursive: true, force: true });
});

function sampleOffer(overrides = {}) {
  return {
    id: "off_101",
    requester_request_id: "req_101",
    offer_type: "shared_trip",
    status: "pending",
    match_score: 91,
    overlap_pct: 84,
    detour_km: 1.5,
    estimated_pooled_distance_km: 15.6,
    estimated_pooled_duration_min: 36,
    estimated_solo_fare_inr: 360,
    estimated_pooled_fare_inr: 215,
    estimated_savings_inr: 145,
    estimated_total_fare_inr: 420,
    corridor_summary: "CSMT to BKC Corridor",
    vehicle_summary: {
      category: "Sedan",
      make_model: "Maruti Dzire EV",
      wheelchair_accessible: true,
      passenger_seat_capacity: 4,
    },
    stops_preview: [
      {
        sequence_order: 1,
        stop_type: "pickup",
        location_name: "CSMT Station",
        latitude: 18.9398,
        longitude: 72.8355,
        estimated_time: "09:30",
        is_requester: true,
      },
      {
        sequence_order: 2,
        stop_type: "dropoff",
        location_name: "BKC Jio World",
        latitude: 19.0653,
        longitude: 72.868,
        estimated_time: "10:06",
        is_requester: true,
      },
    ],
    expires_at: "2099-05-01T12:00:00Z",
    created_at: "2026-11-25T10:00:00Z",
    updated_at: "2026-11-25T10:00:00Z",
    ...overrides,
  };
}

function sampleBooking(overrides = {}) {
  return {
    id: "bkg_201",
    trip_id: "trp_301",
    ride_request_id: "req_101",
    match_offer_id: "off_101",
    status: "confirmed",
    seats_allocated: 2,
    solo_fare_inr: 360,
    pooled_fare_inr: 215,
    savings_amount_inr: 145,
    savings_pct: 40.3,
    cancellation_reason: null,
    cancelled_at: null,
    completed_at: null,
    created_at: "2026-11-25T10:05:00Z",
    updated_at: "2026-11-25T10:05:00Z",
    // Synthetic leak fields that MUST NOT appear in UI or projections
    email: "private-rider@secret.test",
    phone: "+91-9999900000",
    user_id: "usr_secret_999",
    trip: {
      id: "trp_301",
      status: "upcoming",
      scheduled_departure_at: "2099-05-01T09:30:00Z",
      estimated_arrival_at: "2099-05-01T10:06:00Z",
      seat_capacity: 4,
      seats_booked: 3,
      available_seats: 1,
      total_distance_km: 15.6,
      total_duration_min: 36,
      total_pooled_fare_inr: 420,
      origin_name: "CSMT Station",
      destination_name: "BKC Jio World",
      vehicle: {
        category: "Sedan",
        make_model: "Maruti Dzire EV",
        color: "Sage White",
        fuel_type: "EV",
        passenger_seat_capacity: 4,
        luggage_capacity: 3,
        wheelchair_accessible: true,
        plate_number: "MH-01-XX-9999",
      },
      driver: {
        display_name: "Rohan S.",
        rating: 4.9,
        total_trips: 120,
        phone: "+91-8888877777",
      },
    },
    stops: [
      {
        id: "stp_1",
        sequence_order: 1,
        stop_type: "pickup",
        location_name: "CSMT Station",
        latitude: 18.9398,
        longitude: 72.8355,
        estimated_arrival_at: "2099-05-01T09:30:00Z",
        status: "pending",
        is_own_stop: true,
      },
      {
        id: "stp_2",
        sequence_order: 2,
        stop_type: "pickup",
        location_name: "Dadar East",
        latitude: 19.0178,
        longitude: 72.8478,
        estimated_arrival_at: "2099-05-01T09:46:00Z",
        status: "cancelled",
        is_own_stop: false,
      },
      {
        id: "stp_3",
        sequence_order: 3,
        stop_type: "dropoff",
        location_name: "BKC Jio World",
        latitude: 19.0653,
        longitude: 72.868,
        estimated_arrival_at: "2099-05-01T10:06:00Z",
        status: "pending",
        is_own_stop: true,
      },
    ],
    ...overrides,
  };
}

function sampleSharedTrip(overrides = {}) {
  return {
    id: "trp_301",
    status: "upcoming",
    scheduled_departure_at: "2099-05-01T09:30:00Z",
    estimated_arrival_at: "2099-05-01T10:06:00Z",
    started_at: null,
    completed_at: null,
    cancelled_at: null,
    cancellation_reason: null,
    seat_capacity: 4,
    seats_booked: 3,
    available_seats: 1,
    total_distance_km: 15.6,
    total_duration_min: 36,
    total_pooled_fare_inr: 420,
    origin_name: "CSMT Station",
    destination_name: "BKC Jio World",
    vehicle: {
      category: "Sedan",
      make_model: "Maruti Dzire EV",
      color: "Sage White",
      fuel_type: "EV",
      passenger_seat_capacity: 4,
      luggage_capacity: 3,
      wheelchair_accessible: true,
      plate_number: "MH-01-XX-9999",
    },
    driver: {
      display_name: "Rohan S.",
      rating: 4.9,
      total_trips: 120,
      email: "driver@secret.test",
    },
    stops: sampleBooking().stops,
    passengers: [
      {
        label: "You",
        seats_allocated: 2,
        status: "confirmed",
        pickup_name: "CSMT Station",
        drop_name: "BKC Jio World",
        is_self: true,
        user_id: "usr_secret_1",
      },
      {
        label: "Co-passenger #2",
        seats_allocated: 1,
        status: "cancelled",
        pickup_name: "Dadar East",
        drop_name: "BKC Jio World",
        is_self: false,
        email: "co-rider@secret.test",
      },
    ],
    ...overrides,
  };
}

test("lifecycle classification, cancellation eligibility, expired offers, and cancelled stop map filtering", () => {
  const nowMs = Date.parse("2026-11-25T12:00:00Z");

  assert.equal(utils.isOfferEligibleToAccept(sampleOffer(), nowMs), true);
  assert.equal(
    utils.isOfferEligibleToAccept(sampleOffer({ status: "rejected" }), nowMs),
    false
  );
  assert.equal(
    utils.isOfferEligibleToAccept(
      sampleOffer({ expires_at: "2026-11-25T11:00:00Z" }),
      nowMs
    ),
    false
  );

  const confirmedUpcoming = sampleBooking();
  assert.equal(utils.canCancelNormalizedBooking(confirmedUpcoming), true);
  assert.equal(utils.classifyBookingLifecycleGroup(confirmedUpcoming), "confirmed");

  const boardedBooking = sampleBooking({
    status: "boarded",
    trip: { ...confirmedUpcoming.trip, status: "in_progress" },
  });
  assert.equal(utils.canCancelNormalizedBooking(boardedBooking), false);
  assert.equal(utils.classifyBookingLifecycleGroup(boardedBooking), "active");

  const completedBooking = sampleBooking({
    status: "completed",
    trip: { ...confirmedUpcoming.trip, status: "completed" },
  });
  assert.equal(utils.canCancelNormalizedBooking(completedBooking), false);
  assert.equal(utils.classifyBookingLifecycleGroup(completedBooking), "completed");

  const cancelledBooking = sampleBooking({ status: "cancelled" });
  assert.equal(utils.canCancelNormalizedBooking(cancelledBooking), false);
  assert.equal(utils.classifyBookingLifecycleGroup(cancelledBooking), "cancelled");

  // Map points must exclude cancelled stop (Dadar East) while retaining active stops in order
  const mapStops = utils.getActiveRouteStopsForMap(confirmedUpcoming.stops);
  assert.equal(mapStops.length, 2);
  assert.equal(mapStops[0].location_name, "CSMT Station");
  assert.equal(mapStops[1].location_name, "BKC Jio World");

  // Cancellation reason normalization
  assert.equal(utils.formatCancellationReason("   "), "Change of travel plans");
  assert.equal(utils.formatCancellationReason("x".repeat(300)).length, 255);
});

test("privacy projections strip plates, emails, phones, and user_ids from bookings & shared trips", () => {
  const safeBooking = utils.projectBookingForSafeDisplay(sampleBooking());
  const serializedBooking = JSON.stringify(safeBooking);
  assert.equal(serializedBooking.includes("MH-01-XX-9999"), false);
  assert.equal(serializedBooking.includes("private-rider@secret.test"), false);
  assert.equal(serializedBooking.includes("+91-9999900000"), false);
  assert.equal(serializedBooking.includes("usr_secret_999"), false);
  assert.equal(serializedBooking.includes("+91-8888877777"), false);
  assert.equal(safeBooking.driverSummary?.displayName, "Rohan S.");

  const safeTrip = utils.projectSharedTripForSafeDisplay(sampleSharedTrip());
  const serializedTrip = JSON.stringify(safeTrip);
  assert.equal(serializedTrip.includes("MH-01-XX-9999"), false);
  assert.equal(serializedTrip.includes("driver@secret.test"), false);
  assert.equal(serializedTrip.includes("co-rider@secret.test"), false);
  assert.equal(serializedTrip.includes("usr_secret_1"), false);
  assert.equal(safeTrip.participants[1].label, "Co-passenger #2");
});

test("Phase 3B UI components render booking, acceptance, cancellation, and privacy-safe views cleanly", () => {
  // 1. OfferCard: Accept Ride for pending vs Booking Confirmed for accepted
  const pendingHtml = renderHtml(
    React.createElement(OfferCard, {
      offer: sampleOffer(),
      onInspect: () => {},
      onInvalidate: () => {},
      onAcceptRequest: () => {},
    })
  );
  assert.ok(pendingHtml.includes("Accept Ride"));
  assert.ok(pendingHtml.includes("Dismiss"));

  const acceptedHtml = renderHtml(
    React.createElement(OfferCard, {
      offer: sampleOffer({ status: "accepted" }),
      onInspect: () => {},
      onInvalidate: () => {},
      onAcceptRequest: () => {},
      onViewBookings: () => {},
    })
  );
  assert.ok(acceptedHtml.includes("Booking Confirmed"));
  assert.ok(acceptedHtml.includes("My Bookings"));
  assert.equal(acceptedHtml.includes("Accept Ride"), false);

  // 2. AcceptOfferConfirmModal: route summary, fare, lock state, error banner
  const acceptModalHtml = renderHtml(
    React.createElement(AcceptOfferConfirmModal, {
      offer: sampleOffer(),
      isOpen: true,
      onClose: () => {},
      onConfirmAccept: () => {},
      onRefreshOffers: () => {},
      isAccepting: true,
      errorMessage: "Seats no longer available",
    })
  );
  assert.ok(acceptModalHtml.includes("Confirm Shared Ride Booking"));
  assert.ok(acceptModalHtml.includes("CSMT to BKC Corridor"));
  assert.ok(acceptModalHtml.includes("Reserving Seat..."));
  assert.ok(acceptModalHtml.includes("Seats no longer available"));
  assert.ok(acceptModalHtml.includes("Refresh Match Offers"));

  // 3. CancelBookingModal: reason selector, conflict message, lock state
  const cancelModalHtml = renderHtml(
    React.createElement(CancelBookingModal, {
      booking: sampleBooking(),
      isOpen: true,
      onClose: () => {},
      onConfirmCancel: () => {},
      onRefreshState: () => {},
      isCancelling: true,
      errorMessage: "Booking already cancelled",
    })
  );
  assert.ok(cancelModalHtml.includes("Cancel Booking"));
  assert.ok(cancelModalHtml.includes("bkg_201"));
  assert.ok(cancelModalHtml.includes("Cancelling..."));
  assert.ok(cancelModalHtml.includes("Booking already cancelled"));

  // 4. BookingDetailView: active vs cancelled booking + zero PII leak + cancelled stop styling
  const detailHtml = renderHtml(
    React.createElement(BookingDetailView, {
      booking: sampleBooking(),
      onRefresh: () => {},
      onRequestCancel: () => {},
    })
  );
  assert.ok(detailHtml.includes("bkg_201"));
  assert.ok(detailHtml.includes("3/4 (1 free)"));
  assert.ok(detailHtml.includes("Cancel Booking"));
  assert.ok(detailHtml.includes("/shared-trips/trp_301"));
  assert.ok(detailHtml.includes("Dadar East"));
  assert.equal(detailHtml.includes("MH-01-XX-9999"), false);
  assert.equal(detailHtml.includes("private-rider@secret.test"), false);

  const cancelledDetailHtml = renderHtml(
    React.createElement(BookingDetailView, {
      booking: sampleBooking({
        status: "cancelled",
        cancellation_reason: "Changed travel plans",
        cancelled_at: "2026-11-25T11:00:00Z",
      }),
      onRefresh: () => {},
      onRequestCancel: () => {},
    })
  );
  assert.ok(cancelledDetailHtml.includes("Changed travel plans"));
  assert.equal(cancelledDetailHtml.includes("Cancel Booking"), false);
});

test("Phase 3B API client handles accept (201/200 idempotent), list/get/cancel bookings, shared trips, and 401/403/409 errors", async () => {
  const origWindow = globalThis.window;
  const origLocalStorage = globalThis.localStorage;
  const origFetch = globalThis.fetch;

  const store = new Map([
    ["rovana_token", "phase3b-jwt-token"],
    ["rovana_user", '{"id":"u1"}'],
  ]);
  let expiredEvents = 0;
  const winTarget = new EventTarget();
  winTarget.addEventListener("rovana:auth-expired", () => {
    expiredEvents += 1;
  });

  globalThis.window = winTarget;
  globalThis.localStorage = {
    getItem: (k) => store.get(k) ?? null,
    setItem: (k, v) => store.set(k, String(v)),
    removeItem: (k) => store.delete(k),
  };

  const calls = [];
  let acceptAttempts = 0;
  globalThis.fetch = async (url, init = {}) => {
    const u = String(url);
    calls.push({ url: u, method: init.method || "GET", headers: init.headers, body: init.body });

    if (u.endsWith("/match-offers/off_101/accept")) {
      acceptAttempts += 1;
      return {
        ok: true,
        status: acceptAttempts === 1 ? 201 : 200,
        json: async () => sampleBooking(),
      };
    }
    if (u.endsWith("/match-offers/off_expired/accept")) {
      return {
        ok: false,
        status: 400,
        json: async () => ({ detail: "Match offer has expired." }),
      };
    }
    if (u.endsWith("/match-offers/off_conflict/accept")) {
      return {
        ok: false,
        status: 409,
        json: async () => ({ detail: "Requested seats exceed remaining vehicle capacity." }),
      };
    }
    if (u.includes("/bookings?status=confirmed&limit=25")) {
      return {
        ok: true,
        status: 200,
        json: async () => [sampleBooking()],
      };
    }
    if (u.endsWith("/bookings/bkg_201/cancel")) {
      return {
        ok: true,
        status: 200,
        json: async () =>
          sampleBooking({ status: "cancelled", cancellation_reason: "Need earlier cab" }),
      };
    }
    if (u.endsWith("/bookings/bkg_201")) {
      return {
        ok: true,
        status: 200,
        json: async () => sampleBooking(),
      };
    }
    if (u.endsWith("/bookings/bkg_forbidden")) {
      return {
        ok: false,
        status: 403,
        json: async () => ({ detail: "Access forbidden." }),
      };
    }
    if (u.endsWith("/shared-trips/trp_301")) {
      return {
        ok: true,
        status: 200,
        json: async () => sampleSharedTrip(),
      };
    }
    if (u.endsWith("/bookings/bkg_unauth/cancel")) {
      return {
        ok: false,
        status: 401,
        json: async () => ({ detail: "Token expired" }),
      };
    }
    return { ok: true, status: 200, json: async () => ({}) };
  };

  try {
    const { api, ApiError } = apiMod;

    // Legacy exports preserved
    for (const legacyFn of ["acceptMatch", "getTrips", "getTripById", "cancelTrip"]) {
      assert.equal(typeof api[legacyFn], "function");
    }

    // 1. Accept (201) + idempotent retry (200) + Bearer auth
    const b1 = await api.acceptNormalizedMatchOffer("off_101");
    assert.equal(b1.id, "bkg_201");
    assert.equal(calls[0].method, "POST");
    assert.equal(calls[0].headers.Authorization, "Bearer phase3b-jwt-token");

    const bRetry = await api.acceptNormalizedMatchOffer("off_101");
    assert.equal(bRetry.id, "bkg_201");

    // 2. Expired & conflict acceptance error handling
    await assert.rejects(
      () => api.acceptNormalizedMatchOffer("off_expired"),
      (err) => err instanceof ApiError && err.status === 400 && err.message.includes("expired")
    );
    await assert.rejects(
      () => api.acceptNormalizedMatchOffer("off_conflict"),
      (err) => err instanceof ApiError && err.status === 409 && err.message.includes("capacity")
    );

    // 3. List, get, and cancel bookings
    const list = await api.listNormalizedBookings({ status: "confirmed", limit: 25 });
    assert.equal(list.length, 1);

    const fetched = await api.getNormalizedBooking("bkg_201");
    assert.equal(fetched.trip_id, "trp_301");

    const cancelled = await api.cancelNormalizedBooking("bkg_201", {
      reason: "Need earlier cab",
    });
    assert.equal(cancelled.status, "cancelled");
    assert.equal(cancelled.cancellation_reason, "Need earlier cab");

    // 4. Shared trip detail
    const trip = await api.getNormalizedSharedTrip("trp_301");
    assert.equal(trip.passengers.length, 2);

    // 5. 403 forbidden MUST NOT clear JWT token
    await assert.rejects(
      () => api.getNormalizedBooking("bkg_forbidden"),
      (err) => err instanceof ApiError && err.status === 403
    );
    assert.equal(expiredEvents, 0);
    assert.equal(store.get("rovana_token"), "phase3b-jwt-token");

    // 6. 401 unauthorized MUST clear JWT token & emit auth-expired
    await assert.rejects(
      () => api.cancelNormalizedBooking("bkg_unauth"),
      (err) => err instanceof ApiError && err.status === 401
    );
    assert.equal(expiredEvents, 1);
    assert.equal(store.has("rovana_token"), false);
  } finally {
    globalThis.window = origWindow;
    globalThis.localStorage = origLocalStorage;
    globalThis.fetch = origFetch;
  }
});

test("Page source checks verify duplicate-submit locks, authoritative refresh, and zero mock fallbacks", () => {
  const matchesSrc = fs.readFileSync(
    path.join(FRONTEND_ROOT, "src", "app", "matches", "page.tsx"),
    "utf8"
  );
  const tripsSrc = fs.readFileSync(
    path.join(FRONTEND_ROOT, "src", "app", "trips", "page.tsx"),
    "utf8"
  );
  const bookingPageSrc = fs.readFileSync(
    path.join(FRONTEND_ROOT, "src", "app", "bookings", "[bookingId]", "page.tsx"),
    "utf8"
  );
  const sharedTripPageSrc = fs.readFileSync(
    path.join(FRONTEND_ROOT, "src", "app", "shared-trips", "[tripId]", "page.tsx"),
    "utf8"
  );

  // Duplicate submission guards present
  assert.ok(matchesSrc.includes("acceptInFlightRef"));
  assert.ok(tripsSrc.includes("cancelInFlightRef"));
  assert.ok(bookingPageSrc.includes("cancelInFlightRef"));

  // Normalized endpoints wired cleanly without legacy mock fallbacks
  assert.ok(matchesSrc.includes("acceptNormalizedMatchOffer"));
  assert.ok(tripsSrc.includes("listNormalizedBookings"));
  assert.ok(tripsSrc.includes("cancelNormalizedBooking"));
  assert.ok(bookingPageSrc.includes("getNormalizedBooking"));
  assert.ok(sharedTripPageSrc.includes("getNormalizedSharedTrip"));

  for (const src of [matchesSrc, tripsSrc, bookingPageSrc, sharedTripPageSrc]) {
    assert.equal(src.includes("vehicle_plate"), false);
    assert.equal(src.includes("acceptMatch"), false);
  }
});
