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
  path.join(os.tmpdir(), "rovana-phase3a-tests-")
);

function compileAndLoadFrontendModules() {
  const tscBin = path.join(FRONTEND_ROOT, "node_modules", "typescript", "bin", "tsc");
  const tempTsConfig = path.join(TEMP_OUT_DIR, "tsconfig.test.json");
  fs.writeFileSync(
    tempTsConfig,
    JSON.stringify({
      compilerOptions: {
        target: "ES2020",
        module: "commonjs",
        moduleResolution: "node",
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
      ],
    })
  );

  execFileSync(process.execPath, [tscBin, "-p", tempTsConfig], {
    cwd: FRONTEND_ROOT,
    stdio: "pipe",
  });

  const origResolve = Module._resolveFilename;
  Module._resolveFilename = function (request, parent, isMain, options) {
    if (request.startsWith("@/")) {
      const mapped = path.join(TEMP_OUT_DIR, "src", request.slice(2));
      return origResolve.call(this, mapped, parent, isMain, options);
    }
    return origResolve.call(this, request, parent, isMain, options);
  };

  try {
    const req = createRequire(import.meta.url);
    const utils = req(path.join(TEMP_OUT_DIR, "src", "utils", "normalizedUtils.js"));
    const apiMod = req(path.join(TEMP_OUT_DIR, "src", "services", "api.js"));
    return { utils, apiMod };
  } finally {
    Module._resolveFilename = origResolve;
  }
}

const { utils, apiMod } = compileAndLoadFrontendModules();

test.after(() => {
  fs.rmSync(TEMP_OUT_DIR, { recursive: true, force: true });
});

test("validateRideRequestForm rejects identical hubs and past timestamps", () => {
  const sameHub = utils.validateRideRequestForm({
    pickupLocationId: "csmt",
    dropLocationId: "CSMT",
    departureDate: "2099-05-01",
    departureTime: "10:00",
    timeWindowMins: 20,
    seatCount: 1,
    maxDetourKm: 4.0,
    luggageTier: "cabin",
    nowMs: Date.parse("2026-11-25T10:00:00Z"),
  });
  assert.equal(sameHub.valid, false);
  assert.ok(sameHub.errors.some((e) => e.includes("distinct") || e.includes("different")));

  const pastDeparture = utils.validateRideRequestForm({
    pickupLocationId: "csmt",
    dropLocationId: "bkc",
    departureDate: "2026-11-25",
    departureTime: "09:00",
    timeWindowMins: 20,
    seatCount: 1,
    maxDetourKm: 4.0,
    luggageTier: "cabin",
    nowMs: Date.parse("2026-11-25T12:00:00Z"),
  });
  assert.equal(pastDeparture.valid, false);
  assert.ok(pastDeparture.errors.some((e) => e.includes("past")));
});

test("validateRideRequestForm enforces seat, detour, window, luggage bounds and emits UTC ISO", () => {
  const invalid = utils.validateRideRequestForm({
    pickupLocationId: "csmt",
    dropLocationId: "bkc",
    departureDate: "2099-05-01",
    departureTime: "14:30",
    timeWindowMins: 2,
    seatCount: 7,
    maxDetourKm: 40,
    luggageTier: "oversized",
    nowMs: Date.parse("2026-11-25T10:00:00Z"),
  });
  assert.equal(invalid.valid, false);
  assert.equal(invalid.errors.length, 4);

  const defaults = utils.getDefaultDepartureDateAndTime(
    Date.parse("2026-11-25T10:07:00Z")
  );
  const ok = utils.validateRideRequestForm({
    pickupLocationId: "csmt",
    dropLocationId: "bkc",
    departureDate: defaults.date,
    departureTime: defaults.time,
    timeWindowMins: 20,
    seatCount: 2,
    maxDetourKm: 4.5,
    luggageTier: "small",
    nowMs: Date.parse("2026-11-25T10:07:00Z"),
  });
  assert.equal(ok.valid, true);
  assert.ok(ok.departureIso && ok.departureIso.endsWith("Z"));
});

test("estimateCorridorPreview computes real coordinate geometry and rejects same point", () => {
  const csmt = { id: "csmt", name: "CSMT", lat: 18.9398, lng: 72.8355, category: "Station" };
  const bkc = { id: "bkc", name: "BKC", lat: 19.0653, lng: 72.868, category: "Business" };

  assert.equal(utils.estimateCorridorPreview(csmt, csmt), null);

  const preview = utils.estimateCorridorPreview(csmt, bkc);
  assert.ok(preview);
  assert.ok(preview.distanceKm > 10 && preview.distanceKm < 30);
  assert.ok(preview.estimatedDurationMin >= 15);
  assert.ok(preview.estimatedPooledMinInr < preview.estimatedSoloFareInr);
});

test("offer expiry, map stop conversion, and privacy projection handle real schemas", () => {
  const nowMs = Date.parse("2026-11-25T12:00:00Z");
  const expiredOffer = {
    id: "off_exp",
    requester_request_id: "req_1",
    offer_type: "peer_request",
    status: "pending",
    match_score: 88,
    overlap_pct: 79.5,
    detour_km: 1.8,
    estimated_pooled_distance_km: 14.2,
    estimated_pooled_duration_min: 34,
    estimated_solo_fare_inr: 340,
    estimated_pooled_fare_inr: 210,
    estimated_savings_inr: 130,
    estimated_total_fare_inr: 410,
    corridor_summary: "CSMT to BKC",
    vehicle_summary: null,
    stops_preview: [
      {
        sequence_order: 1,
        stop_type: "pickup",
        location_name: "CSMT Hub",
        latitude: 18.9398,
        longitude: 72.8355,
        estimated_time: "09:30",
        is_requester: true,
      },
      {
        sequence_order: 2,
        stop_type: "dropoff",
        location_name: "BKC Jio",
        latitude: 19.0653,
        longitude: 72.868,
        estimated_time: "10:04",
        is_requester: false,
      },
    ],
    expires_at: "2026-11-25T11:55:00Z",
    created_at: "2026-11-25T11:30:00Z",
    updated_at: "2026-11-25T11:30:00Z",
    secret_email_should_not_leak: "hidden@example.com",
  };

  assert.equal(utils.isOfferExpired(expiredOffer, nowMs), true);
  assert.equal(utils.getEffectiveOfferStatus(expiredOffer, nowMs), "expired");
  assert.equal(utils.formatOfferExpiry(expiredOffer.expires_at, nowMs), "Expired");

  const projected = utils.projectOfferForSafeDisplay(expiredOffer, nowMs);
  assert.equal(projected.effectiveStatus, "expired");
  assert.equal(projected.vehicleSummary, null);
  assert.equal("secret_email_should_not_leak" in projected, false);

  const stop0 = utils.mapStopPreviewToMapPoint(expiredOffer.stops_preview[0], 0, 2);
  const stop1 = utils.mapStopPreviewToMapPoint(expiredOffer.stops_preview[1], 1, 2);
  assert.equal(stop0.passenger_name, "You");
  assert.equal(stop1.passenger_name, "Co-rider");
  assert.equal(stop0.lat, 18.9398);
});

test("formatApiErrorMessage flattens FastAPI Pydantic validation lists", () => {
  const formatted = utils.formatApiErrorMessage(
    [
      { loc: ["body", "departure_at"], msg: "Input should be a valid datetime" },
      { loc: ["body", "seat_count"], msg: "Input should be <= 6" },
    ],
    422
  );
  assert.equal(
    formatted,
    "departure_at: Input should be a valid datetime; seat_count: Input should be <= 6"
  );
});

test("normalized API client injects Bearer auth, hits normalized routes, handles 401/422, and preserves legacy methods", async () => {
  const origWindow = globalThis.window;
  const origLocalStorage = globalThis.localStorage;
  const origFetch = globalThis.fetch;

  const store = new Map([
    ["rovana_token", "test-jwt-token"],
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
  globalThis.fetch = async (url, init = {}) => {
    calls.push({ url: String(url), method: init.method || "GET", headers: init.headers, body: init.body });

    if (String(url).includes("/ride-requests") && init.method === "POST") {
      return {
        ok: true,
        status: 201,
        json: async () => ({ id: "req_new", status: "active" }),
      };
    }
    if (String(url).includes("/match-offers/off_1/invalidate")) {
      return {
        ok: true,
        status: 200,
        json: async () => ({ id: "off_1", status: "rejected" }),
      };
    }
    if (String(url).includes("/match-offers/unauth")) {
      return {
        ok: false,
        status: 401,
        json: async () => ({ detail: "Invalid or expired JWT" }),
      };
    }
    return {
      ok: true,
      status: 200,
      json: async () => [],
    };
  };

  try {
    const { api, ApiError } = apiMod;

    // Verify all legacy methods remain exported
    for (const methodName of [
      "getLocations",
      "createTripRequest",
      "runMatching",
      "getMatches",
      "acceptMatch",
      "getTrips",
      "sendAuthCode",
      "verifyAuthCode",
      "getCurrentUser",
    ]) {
      assert.equal(typeof api[methodName], "function");
    }

    const created = await api.createNormalizedRideRequest({
      pickup_location_id: "csmt",
      drop_location_id: "bkc",
      departure_at: "2099-05-01T10:00:00Z",
      time_window_mins: 20,
      seat_count: 1,
      max_detour_km: 4.0,
      luggage_tier: "cabin",
      accessibility_needed: false,
    });
    assert.equal(created.id, "req_new");
    assert.equal(calls[0].headers.Authorization, "Bearer test-jwt-token");
    assert.ok(calls[0].url.endsWith("/ride-requests"));

    await api.listNormalizedRideRequests({ status: "active", limit: 10 });
    assert.ok(calls[1].url.includes("/ride-requests?status=active&limit=10"));

    await api.getNormalizedRideRequest("req_new");
    assert.ok(calls[2].url.endsWith("/ride-requests/req_new"));

    await api.runNormalizedMatching({ request_id: "req_new", max_results: 5 });
    assert.ok(calls[3].url.endsWith("/match-offers/run"));

    await api.listNormalizedMatchOffers({ request_id: "req_new", include_expired: true });
    assert.ok(calls[4].url.includes("/match-offers?request_id=req_new&include_expired=true"));

    const invalidated = await api.invalidateNormalizedMatchOffer("off_1", { reason: "test" });
    assert.equal(invalidated.status, "rejected");

    await assert.rejects(
      () => api.getNormalizedMatchOffer("unauth"),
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

test("Phase 3A UI files stay within scope (no Phase 3B booking accept/cancel calls or legacy mock matches)", () => {
  const matchesSource = fs.readFileSync(
    path.join(FRONTEND_ROOT, "src", "app", "matches", "page.tsx"),
    "utf8"
  );
  const offerCardSource = fs.readFileSync(
    path.join(FRONTEND_ROOT, "src", "components", "OfferCard.tsx"),
    "utf8"
  );
  const offerModalSource = fs.readFileSync(
    path.join(FRONTEND_ROOT, "src", "components", "OfferDetailsModal.tsx"),
    "utf8"
  );

  for (const src of [matchesSource, offerCardSource, offerModalSource]) {
    assert.equal(src.includes("acceptMatch"), false);
    assert.equal(src.includes("/accept"), false);
    assert.equal(src.includes("custom_request"), false);
    assert.equal(src.includes("runMatching("), false);
    assert.equal(src.includes("vehicle_plate"), false);
  }
});
