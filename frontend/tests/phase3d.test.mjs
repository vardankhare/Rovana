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
  path.join(os.tmpdir(), "rovana-phase3d-tests-")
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
        path.join(FRONTEND_ROOT, "src", "components", "BookingDetailView.tsx"),
        path.join(FRONTEND_ROOT, "src", "components", "Navigation.tsx"),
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

  const navStubPath = path.join(stubDir, "next-navigation.js");
  fs.writeFileSync(
    navStubPath,
    `module.exports = { usePathname: () => "/driver" };`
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

  const authStubPath = path.join(stubDir, "auth-stub.js");
  fs.writeFileSync(
    authStubPath,
    `let current = { user: null, isAuthenticated: false, isLoading: false, logout: () => {}, login: () => {} };
module.exports.__setAuthState = (next) => { current = { ...current, ...next }; };
module.exports.useAuth = () => current;`
  );

  const origResolve = Module._resolveFilename;
  Module._resolveFilename = function (request, parent, isMain, options) {
    if (request === "next/link") return linkStubPath;
    if (request === "next/navigation") return navStubPath;
    if (request === "./SchematicRouteMap" || request === "@/components/SchematicRouteMap") {
      return mapStubPath;
    }
    if (request === "@/context/AuthContext") {
      return authStubPath;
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
    const authStub = req(authStubPath);
    const utils = req(path.join(TEMP_OUT_DIR, "src", "utils", "normalizedUtils.js"));
    const apiMod = req(path.join(TEMP_OUT_DIR, "src", "services", "api.js"));
    const BookingDetailMod = req(
      path.join(TEMP_OUT_DIR, "src", "components", "BookingDetailView.js")
    );
    const NavMod = req(path.join(TEMP_OUT_DIR, "src", "components", "Navigation.js"));

    return {
      React,
      renderHtml: ReactDOMServer.renderToStaticMarkup,
      authStub,
      utils,
      apiMod,
      BookingDetailView: BookingDetailMod.BookingDetailView,
      Navigation: NavMod.Navigation,
    };
  } finally {
    Module._resolveFilename = origResolve;
  }
}

const {
  React,
  renderHtml,
  authStub,
  utils,
  apiMod,
  BookingDetailView,
  Navigation,
} = compileAndLoadModules();

test.after(() => {
  fs.rmSync(TEMP_OUT_DIR, { recursive: true, force: true });
});

test("Navigation enforces role-based admin link visibility across sidebar and mobile nav", () => {
  authStub.__setAuthState({ isAuthenticated: false, user: null });
  const anonHtml = renderHtml(React.createElement(Navigation));
  assert.ok(anonHtml.includes('href="/driver"'));
  assert.equal(anonHtml.includes('href="/admin"'), false);

  authStub.__setAuthState({
    isAuthenticated: true,
    user: { id: "u_comm", email: "c@rovana.in", full_name: "Priya", role: "commuter" },
  });
  const commuterHtml = renderHtml(React.createElement(Navigation));
  assert.ok(commuterHtml.includes("Driver Hub"));
  assert.equal(commuterHtml.includes("Admin &amp; Analytics"), false);
  assert.equal(commuterHtml.includes("Live Judge Dashboard"), false);

  authStub.__setAuthState({
    isAuthenticated: true,
    user: { id: "u_drv", email: "d@rovana.in", full_name: "Suresh", role: "driver" },
  });
  const driverHtml = renderHtml(React.createElement(Navigation));
  assert.equal(driverHtml.includes('href="/admin"'), false);

  authStub.__setAuthState({
    isAuthenticated: true,
    user: { id: "u_adm", email: "a@rovana.in", full_name: "Asha", role: "admin" },
  });
  const adminHtml = renderHtml(React.createElement(Navigation));
  assert.ok(adminHtml.includes("Admin &amp; Analytics"));
  assert.ok(adminHtml.includes("Live Judge Dashboard"));
  assert.ok(adminHtml.includes('href="/admin"'));
});

test("Driver waypoint stops render as route hubs rather than co-passenger stops on maps and booking timelines", () => {
  const stops = [
    {
      id: "stp_w1",
      sequence_order: 1,
      stop_type: "waypoint",
      location_name: "CSMT Station",
      latitude: 18.9398,
      longitude: 72.8355,
      estimated_arrival_at: "2099-06-01T09:00:00Z",
      status: "pending",
      is_own_stop: false,
    },
    {
      id: "stp_p1",
      sequence_order: 2,
      stop_type: "pickup",
      location_name: "Dadar TT",
      latitude: 19.0178,
      longitude: 72.8478,
      estimated_arrival_at: "2099-06-01T09:15:00Z",
      status: "pending",
      is_own_stop: true,
    },
    {
      id: "stp_co",
      sequence_order: 3,
      stop_type: "pickup",
      location_name: "Bandra",
      latitude: 19.0544,
      longitude: 72.8402,
      estimated_arrival_at: "2099-06-01T09:28:00Z",
      status: "pending",
      is_own_stop: false,
    },
  ];

  const mapped = utils.getActiveRouteStopsForMap(stops);
  assert.equal(mapped[0].passenger_name, "Driver Route Hub");
  assert.equal(mapped[1].passenger_name, "You");
  assert.equal(mapped[2].passenger_name, "Co-passenger");

  const booking = {
    id: "bkg_e2e_1",
    trip_id: "trp_e2e_1",
    ride_request_id: "req_e2e_1",
    match_offer_id: "off_e2e_1",
    status: "confirmed",
    seats_allocated: 1,
    solo_fare_inr: 340,
    pooled_fare_inr: 210,
    savings_amount_inr: 130,
    savings_pct: 38.2,
    cancellation_reason: null,
    cancelled_at: null,
    completed_at: null,
    created_at: "2026-11-25T10:00:00Z",
    updated_at: "2026-11-25T10:00:00Z",
    trip: {
      id: "trp_e2e_1",
      status: "upcoming",
      scheduled_departure_at: "2099-06-01T09:00:00Z",
      estimated_arrival_at: "2099-06-01T09:45:00Z",
      seat_capacity: 4,
      seats_booked: 2,
      available_seats: 2,
      total_distance_km: 16.5,
      total_duration_min: 45,
      total_pooled_fare_inr: 390,
      origin_name: "CSMT Station",
      destination_name: "Airport T2",
      vehicle: {
        category: "SUV",
        make_model: "Maruti Ertiga",
        color: "White",
        fuel_type: "CNG",
        passenger_seat_capacity: 5,
        luggage_capacity: 4,
        wheelchair_accessible: true,
      },
      driver: {
        display_name: "Suresh D.",
        rating: 4.9,
        total_trips: 12,
      },
    },
    stops,
  };

  const detailHtml = renderHtml(
    React.createElement(BookingDetailView, {
      booking,
      onRefresh: () => {},
      onRequestCancel: () => {},
    })
  );
  assert.ok(detailHtml.includes("Driver corridor hub"));
  assert.ok(detailHtml.includes("Your stop"));
  assert.ok(detailHtml.includes("Co-passenger stop"));
});

test("End-to-end API workflow chains driver -> admin -> passenger -> booking -> cancel -> trip lifecycle", async () => {
  const store = new Map([["rovana_token", "e2e-jwt-token"]]);
  const origWindow = globalThis.window;
  const origLocalStorage = globalThis.localStorage;
  const origFetch = globalThis.fetch;

  globalThis.localStorage = {
    getItem: (k) => store.get(k) ?? null,
    setItem: (k, v) => store.set(k, String(v)),
    removeItem: (k) => store.delete(k),
  };
  globalThis.window = {
    dispatchEvent: () => {},
  };

  const trace = [];
  globalThis.fetch = async (url, init = {}) => {
    const endpoint = String(url);
    const method = init.method || "GET";
    trace.push({ endpoint, method, body: init.body ? JSON.parse(init.body) : null });

    if (endpoint.endsWith("/drivers") && method === "POST") {
      return { ok: true, status: 201, json: async () => ({ id: "drv_e2e", approval_state: "pending", can_publish_rides: false }) };
    }
    if (endpoint.endsWith("/vehicles") && method === "POST") {
      return { ok: true, status: 201, json: async () => ({ id: "veh_e2e", verification_status: "pending", is_eligible_for_trips: false }) };
    }
    if (endpoint.endsWith("/admin/fleet/drivers/drv_e2e/review")) {
      return { ok: true, status: 200, json: async () => ({ id: "drv_e2e", approval_state: "approved" }) };
    }
    if (endpoint.endsWith("/admin/fleet/vehicles/veh_e2e/review")) {
      return { ok: true, status: 200, json: async () => ({ id: "veh_e2e", verification_status: "verified" }) };
    }
    if (endpoint.endsWith("/driver-trips") && method === "POST") {
      return { ok: true, status: 201, json: async () => ({ id: "trp_e2e", status: "upcoming", seats_booked: 0 }) };
    }
    if (endpoint.endsWith("/ride-requests") && method === "POST") {
      return { ok: true, status: 201, json: async () => ({ id: "req_e2e", status: "active" }) };
    }
    if (endpoint.endsWith("/match-offers/run") && method === "POST") {
      return { ok: true, status: 200, json: async () => ({ request_id: "req_e2e", offers_count: 1, expired_stale_count: 0, offers: [{ id: "off_e2e", status: "pending" }] }) };
    }
    if (endpoint.endsWith("/match-offers/off_e2e/accept") && method === "POST") {
      return { ok: true, status: 201, json: async () => ({ id: "bkg_e2e", trip_id: "trp_e2e", status: "confirmed", seats_allocated: 2 }) };
    }
    if (endpoint.endsWith("/bookings/bkg_e2e/cancel") && method === "POST") {
      return { ok: true, status: 200, json: async () => ({ id: "bkg_e2e", trip_id: "trp_e2e", status: "cancelled", seats_allocated: 2 }) };
    }
    if (endpoint.endsWith("/driver-trips/trp_e2e") && method === "PATCH") {
      return { ok: true, status: 200, json: async () => ({ id: "trp_e2e", driver_notes: null }) };
    }
    if (endpoint.endsWith("/driver-trips/trp_e2e/start") && method === "POST") {
      return { ok: true, status: 200, json: async () => ({ id: "trp_e2e", status: "in_progress" }) };
    }
    if (endpoint.endsWith("/driver-trips/trp_e2e/complete") && method === "POST") {
      return { ok: true, status: 200, json: async () => ({ id: "trp_e2e", status: "completed" }) };
    }
    return { ok: true, status: 200, json: async () => ({}) };
  };

  try {
    const { api } = apiMod;
    await api.createDriverProfile({ license_number: "MH01-E2E", experience_years: 4, home_city: "Mumbai" });
    await api.registerVehicle({
      category: "SUV",
      make_model: "Ertiga",
      plate_number: "MH01-1234",
      fuel_type: "CNG",
      total_seat_capacity: 7,
      passenger_seat_capacity: 5,
      luggage_capacity: 4,
      wheelchair_accessible: true,
    });
    await api.adminReviewDriver("drv_e2e", { decision: "approve", reason: "OK" });
    await api.adminReviewVehicle("veh_e2e", { decision: "approve", reason: "OK" });
    const trp = await api.publishDriverTrip({
      vehicle_id: "veh_e2e",
      origin_location_id: "csmt",
      destination_location_id: "airport_t2",
      waypoint_location_ids: ["dadar"],
      scheduled_departure_at: "2099-06-01T09:00:00Z",
      seat_capacity: 4,
    });
    assert.equal(trp.id, "trp_e2e");

    const req = await api.createNormalizedRideRequest({
      pickup_location_id: "dadar",
      drop_location_id: "airport_t2",
      departure_at: "2099-06-01T09:00:00Z",
      time_window_mins: 30,
      seat_count: 2,
      max_detour_km: 6.0,
      luggage_tier: "cabin",
      accessibility_needed: true,
    });
    const matched = await api.runNormalizedMatching({ request_id: req.id });
    assert.equal(matched.offers.length, 1);

    const bkg = await api.acceptNormalizedMatchOffer(matched.offers[0].id);
    assert.equal(bkg.status, "confirmed");
    const cancelled = await api.cancelNormalizedBooking(bkg.id, { reason: "Change of plans" });
    assert.equal(cancelled.status, "cancelled");

    const cleared = await api.updateDriverTrip(trp.id, { driver_notes: null });
    assert.equal(cleared.driver_notes, null);
    assert.equal(trace.find((t) => t.method === "PATCH").body.driver_notes, null);

    assert.equal((await api.startDriverTrip(trp.id)).status, "in_progress");
    assert.equal((await api.completeDriverTrip(trp.id)).status, "completed");
    assert.equal(trace.length, 12);
  } finally {
    globalThis.window = origWindow;
    globalThis.localStorage = origLocalStorage;
    globalThis.fetch = origFetch;
  }
});

test("Source consistency checks verify error propagation on driver page and accepted filter on matches", () => {
  const driverPageSrc = fs.readFileSync(
    path.join(FRONTEND_ROOT, "src", "app", "driver", "page.tsx"),
    "utf8"
  );
  const matchesSrc = fs.readFileSync(
    path.join(FRONTEND_ROOT, "src", "app", "matches", "page.tsx"),
    "utf8"
  );
  const sharedSrc = fs.readFileSync(
    path.join(FRONTEND_ROOT, "src", "app", "shared-trips", "[tripId]", "page.tsx"),
    "utf8"
  );

  assert.equal(driverPageSrc.includes("listMyVehicles().catch(() => [])"), false);
  assert.equal(driverPageSrc.includes("listDriverTrips({ limit: 50 }).catch(() => [])"), false);
  assert.ok(matchesSrc.includes('"accepted"'));
  assert.ok(sharedSrc.includes("Driver corridor hub"));
});
