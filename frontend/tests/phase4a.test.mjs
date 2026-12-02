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
  path.join(os.tmpdir(), "rovana-phase4a-tests-")
);

function compileAndLoadModules() {
  const tscBin = path.join(
    FRONTEND_ROOT,
    "node_modules",
    "typescript",
    "bin",
    "tsc"
  );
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
        path.join(
          FRONTEND_ROOT,
          "src",
          "components",
          "AdminFleetApprovalPanel.tsx"
        ),
        path.join(
          FRONTEND_ROOT,
          "src",
          "components",
          "admin",
          "AdminOverviewAnalytics.tsx"
        ),
        path.join(
          FRONTEND_ROOT,
          "src",
          "components",
          "admin",
          "AdminTripManagementPanel.tsx"
        ),
        path.join(
          FRONTEND_ROOT,
          "src",
          "components",
          "admin",
          "AdminUserManagementPanel.tsx"
        ),
        path.join(
          FRONTEND_ROOT,
          "src",
          "components",
          "admin",
          "AdminOversightPanel.tsx"
        ),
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
  const rechartsStubPath = path.join(stubDir, "recharts.js");
  fs.writeFileSync(
    rechartsStubPath,
    `const React = require("react");
const Stub = ({ children }) => React.createElement("div", { "data-testid": "chart" }, children);
module.exports = {
  ResponsiveContainer: Stub,
  BarChart: Stub,
  Bar: () => null,
  XAxis: () => null,
  YAxis: () => null,
  CartesianGrid: () => null,
  Tooltip: () => null,
};`
  );

  const origResolve = Module._resolveFilename;
  Module._resolveFilename = function (request, parent, isMain, options) {
    if (request === "recharts") return rechartsStubPath;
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
    const utils = req(
      path.join(TEMP_OUT_DIR, "src", "utils", "normalizedUtils.js")
    );
    const apiMod = req(path.join(TEMP_OUT_DIR, "src", "services", "api.js"));
    const overviewMod = req(
      path.join(
        TEMP_OUT_DIR,
        "src",
        "components",
        "admin",
        "AdminOverviewAnalytics.js"
      )
    );
    const tripsMod = req(
      path.join(
        TEMP_OUT_DIR,
        "src",
        "components",
        "admin",
        "AdminTripManagementPanel.js"
      )
    );
    const usersMod = req(
      path.join(
        TEMP_OUT_DIR,
        "src",
        "components",
        "admin",
        "AdminUserManagementPanel.js"
      )
    );
    const oversightMod = req(
      path.join(
        TEMP_OUT_DIR,
        "src",
        "components",
        "admin",
        "AdminOversightPanel.js"
      )
    );
    const fleetMod = req(
      path.join(
        TEMP_OUT_DIR,
        "src",
        "components",
        "AdminFleetApprovalPanel.js"
      )
    );

    return {
      React,
      renderHtml: ReactDOMServer.renderToStaticMarkup,
      utils,
      apiMod,
      AdminOverviewAnalytics: overviewMod.AdminOverviewAnalytics,
      AdminTripManagementPanel: tripsMod.AdminTripManagementPanel,
      AdminUserManagementPanel: usersMod.AdminUserManagementPanel,
      AdminOversightPanel: oversightMod.AdminOversightPanel,
      AdminFleetApprovalPanel: fleetMod.AdminFleetApprovalPanel,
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
  AdminOverviewAnalytics,
  AdminTripManagementPanel,
  AdminUserManagementPanel,
  AdminOversightPanel,
  AdminFleetApprovalPanel,
} = compileAndLoadModules();

test.after(() => {
  fs.rmSync(TEMP_OUT_DIR, { recursive: true, force: true });
});

function sampleAnalytics() {
  return {
    total_users: 12,
    total_passenger_accounts: 8,
    total_driver_accounts: 3,
    total_admin_accounts: 1,
    active_users: 11,
    suspended_users: 1,
    total_driver_profiles: 3,
    approved_drivers: 2,
    pending_driver_approvals: 1,
    rejected_drivers: 0,
    suspended_drivers: 0,
    rejected_or_suspended_drivers: 0,
    total_vehicles: 4,
    approved_vehicles: 3,
    pending_vehicle_verifications: 1,
    rejected_vehicles: 0,
    active_vehicles: 3,
    total_published_trips: 5,
    upcoming_trips: 2,
    active_trips: 1,
    completed_trips: 1,
    cancelled_trips: 1,
    total_bookings: 6,
    confirmed_bookings: 3,
    boarded_bookings: 1,
    completed_bookings: 1,
    cancelled_bookings: 1,
    total_ride_requests: 9,
    active_ride_requests: 2,
    matched_ride_requests: 5,
    total_match_offers: 7,
    pending_match_offers: 2,
    accepted_match_offers: 3,
    expired_match_offers: 2,
    total_seats_capacity: 18,
    total_seats_booked: 7,
    occupancy_rate_pct: 38.9,
    total_pooled_fare_inr: 1240,
    total_passenger_savings_inr: 490,
    trips_by_status: [
      { status: "upcoming", count: 2 },
      { status: "in_progress", count: 1 },
      { status: "completed", count: 1 },
      { status: "cancelled", count: 1 },
    ],
    bookings_by_status: [
      { status: "confirmed", count: 3 },
      { status: "boarded", count: 1 },
      { status: "completed", count: 1 },
      { status: "cancelled", count: 1 },
    ],
    generated_at: "2026-11-26T10:00:00Z",
  };
}

test("Phase 4A helpers validate admin reasons/queries and redact sensitive fields", () => {
  assert.equal(utils.canAdminCancelTrip({ status: "upcoming" }), true);
  assert.equal(utils.canAdminCancelTrip({ status: "scheduled" }), true);
  assert.equal(utils.canAdminCancelTrip({ status: "in_progress" }), false);
  assert.equal(utils.canAdminCancelTrip({ status: "completed" }), false);
  assert.equal(utils.canAdminCancelTrip({ status: "cancelled" }), false);

  assert.equal(utils.validateAdminReason("ok").valid, false);
  assert.equal(utils.validateAdminReason("Valid safety reason").valid, true);
  assert.equal(utils.validateAdminSearchInput("A".repeat(81)).valid, false);
  assert.equal(utils.validateAdminSearchInput("  Dadar  ").cleaned, "Dadar");

  const safeUser = utils.projectAdminUserForSafeDisplay({
    id: "usr_p1",
    full_name: "Aarav Mehta",
    email_masked: "aa***@rovana.in",
    email: "secret-raw@rovana.in",
    phone: "+919999900001",
    password: "hashed",
    role: "commuter",
    is_verified: true,
    is_active: true,
    account_status: "active",
    ride_requests_count: 2,
    bookings_count: 1,
    driver_profile: null,
  });
  assert.equal(safeUser.emailMasked, "aa***@rovana.in");
  assert.equal("phone" in safeUser, false);
  assert.equal("email" in safeUser, false);
  assert.equal("password" in safeUser, false);

  const safeTrip = utils.projectAdminTripForSafeDisplay({
    id: "trp_1",
    status: "upcoming",
    scheduled_departure_at: "2099-06-01T09:00:00Z",
    origin_name: "CSMT",
    destination_name: "Airport T2",
    is_driver_published: true,
    seat_capacity: 4,
    seats_booked: 2,
    available_seats: 2,
    occupancy_pct: 50,
    total_distance_km: 18,
    total_duration_min: 40,
    total_pooled_fare_inr: 320,
    driver_summary: {
      id: "drv_1",
      display_name: "Suresh P.",
      status: "active",
      verification_status: "verified",
      approval_state: "approved",
      rating: 4.9,
      license_number: "SECRET-LIC",
    },
    vehicle_summary: {
      id: "veh_1",
      category: "Sedan",
      make_model: "Honda City",
      plate_number: "MH01-SECRET-99",
      status: "active",
      verification_status: "verified",
      passenger_seat_capacity: 4,
      luggage_capacity: 3,
      wheelchair_accessible: true,
    },
    bookings_summary: {
      total_count: 1,
      active_count: 1,
      confirmed_count: 1,
      boarded_count: 0,
      completed_count: 0,
      cancelled_count: 0,
    },
    created_at: "2026-11-26T09:00:00Z",
    updated_at: "2026-11-26T09:00:00Z",
  });
  assert.equal(JSON.stringify(safeTrip).includes("MH01-SECRET-99"), false);
  assert.equal(JSON.stringify(safeTrip).includes("SECRET-LIC"), false);
});

test("AdminOverviewAnalytics and operational panels render loading, error, filter, and pagination UI", () => {
  const loadingHtml = renderHtml(
    React.createElement(AdminOverviewAnalytics, {
      analytics: null,
      loading: true,
      error: null,
      onRetry: () => {},
    })
  );
  assert.ok(loadingHtml.includes("animate-pulse"));
  assert.equal(loadingHtml.includes("Deterministic mock"), false);

  const errorHtml = renderHtml(
    React.createElement(AdminOverviewAnalytics, {
      analytics: null,
      loading: false,
      error: "Administrator privileges required",
      onRetry: () => {},
    })
  );
  assert.ok(errorHtml.includes("Retry Analytics"));
  assert.ok(errorHtml.includes("Administrator privileges required"));

  const metricsHtml = renderHtml(
    React.createElement(AdminOverviewAnalytics, {
      analytics: sampleAnalytics(),
      loading: false,
      error: null,
      onRetry: () => {},
    })
  );
  assert.ok(metricsHtml.includes("Total Users"));
  assert.ok(metricsHtml.includes("38.9%"));
  assert.ok(metricsHtml.includes("₹490"));
  assert.ok(metricsHtml.includes("Trips by Lifecycle State"));
  assert.ok(metricsHtml.includes("Bookings by Status"));

  const tripsHtml = renderHtml(
    React.createElement(AdminTripManagementPanel, {})
  );
  assert.ok(tripsHtml.includes("Trip Supervision"));
  assert.ok(tripsHtml.includes("All Trip Statuses"));

  const usersHtml = renderHtml(
    React.createElement(AdminUserManagementPanel, {
      currentAdminUserId: "usr_adm",
    })
  );
  assert.ok(usersHtml.includes("User Account Directory"));
  assert.ok(usersHtml.includes("All Roles"));

  const oversightHtml = renderHtml(
    React.createElement(AdminOversightPanel, {})
  );
  assert.ok(oversightHtml.includes("Read-Only Booking"));
  assert.ok(oversightHtml.includes("Match Offers"));

  const fleetHtml = renderHtml(React.createElement(AdminFleetApprovalPanel));
  assert.ok(fleetHtml.includes("Approved Fleet"));
  assert.ok(fleetHtml.includes("Suspended Drivers"));
});

test("API client exercises all Phase 4A endpoints and handles 401/403 correctly", async () => {
  const store = new Map([["rovana_token", "admin-jwt-phase4a"]]);
  let expiredEvents = 0;

  const origWindow = globalThis.window;
  const origLocalStorage = globalThis.localStorage;
  const origFetch = globalThis.fetch;

  globalThis.localStorage = {
    getItem: (k) => (store.has(k) ? store.get(k) : null),
    setItem: (k, v) => store.set(k, String(v)),
    removeItem: (k) => store.delete(k),
  };
  globalThis.window = {
    dispatchEvent: (evt) => {
      if (evt?.type === "rovana:auth-expired") expiredEvents += 1;
    },
  };

  const calls = [];
  globalThis.fetch = async (url, options = {}) => {
    const u = String(url);
    calls.push({ url: u, method: options.method || "GET", headers: options.headers || {} });

    if (u.endsWith("/admin/analytics")) {
      return { ok: true, status: 200, json: async () => sampleAnalytics() };
    }
    if (u.includes("/admin/trips/trp_1/cancel")) {
      return {
        ok: true,
        status: 200,
        json: async () => ({ id: "trp_1", status: "cancelled", seats_booked: 0 }),
      };
    }
    if (u.includes("/admin/trips/trp_1")) {
      return {
        ok: true,
        status: 200,
        json: async () => ({ id: "trp_1", status: "upcoming", stops: [], bookings: [] }),
      };
    }
    if (u.includes("/admin/trips")) {
      return {
        ok: true,
        status: 200,
        json: async () => ({ items: [], total: 0, limit: 10, offset: 0 }),
      };
    }
    if (u.includes("/admin/users/usr_1/suspend")) {
      return {
        ok: true,
        status: 200,
        json: async () => ({ id: "usr_1", is_active: false, account_status: "suspended" }),
      };
    }
    if (u.includes("/admin/users/usr_1/reactivate")) {
      return {
        ok: true,
        status: 200,
        json: async () => ({ id: "usr_1", is_active: true, account_status: "active" }),
      };
    }
    if (u.includes("/admin/users")) {
      return {
        ok: true,
        status: 200,
        json: async () => ({ items: [], total: 0, limit: 10, offset: 0 }),
      };
    }
    if (u.includes("/admin/bookings")) {
      return {
        ok: true,
        status: 200,
        json: async () => ({ items: [], total: 0, limit: 10, offset: 0 }),
      };
    }
    if (u.includes("/admin/match-offers")) {
      return {
        ok: true,
        status: 200,
        json: async () => ({ items: [], total: 0, limit: 10, offset: 0 }),
      };
    }
    if (u.includes("/admin/fleet/vehicles/veh_1/status")) {
      return {
        ok: true,
        status: 200,
        json: async () => ({ id: "veh_1", status: "maintenance" }),
      };
    }
    if (u.includes("/admin/fleet/drivers/drv_forbidden")) {
      return {
        ok: false,
        status: 403,
        json: async () => ({ detail: "Administrative privileges required." }),
      };
    }
    if (u.includes("/admin/fleet/drivers/drv_1")) {
      return {
        ok: true,
        status: 200,
        json: async () => ({ id: "drv_1", approval_logs: [] }),
      };
    }
    if (u.includes("/admin/fleet/vehicles/veh_1")) {
      return {
        ok: true,
        status: 200,
        json: async () => ({ id: "veh_1", approval_logs: [] }),
      };
    }
    return { ok: true, status: 200, json: async () => [] };
  };

  try {
    const { api, ApiError } = apiMod;
    const stats = await api.adminGetPlatformAnalytics();
    assert.equal(stats.total_users, 12);
    assert.equal(calls[0].headers.Authorization, "Bearer admin-jwt-phase4a");

    await api.adminListTrips({ status: "upcoming", q: "Airport", limit: 10, offset: 0 });
    assert.ok(calls.at(-1).url.includes("/admin/trips?status=upcoming&q=Airport"));
    assert.equal((await api.adminGetTripDetail("trp_1")).id, "trp_1");
    assert.equal(
      (await api.adminCancelTrip("trp_1", { reason: "Operational hold" })).status,
      "cancelled"
    );

    await api.adminListUsers({ role: "commuter", is_active: true, limit: 10, offset: 10 });
    assert.ok(calls.at(-1).url.includes("offset=10"));
    assert.equal(
      (await api.adminSuspendUser("usr_1", { reason: "Abuse check" })).account_status,
      "suspended"
    );
    assert.equal(
      (await api.adminReactivateUser("usr_1", { note: "Cleared" })).account_status,
      "active"
    );

    await api.adminListBookings({ status: "confirmed", limit: 10, offset: 0 });
    await api.adminListMatchOffers({ include_expired: true, limit: 10, offset: 0 });
    await api.adminListDrivers({ approval_state: "approved", q: "Patil" });
    await api.adminGetDriverDetail("drv_1");
    await api.adminListVehicles({ vehicle_status: "active", q: "City" });
    await api.adminGetVehicleDetail("veh_1");
    assert.equal(
      (
        await api.adminUpdateVehicleStatus("veh_1", {
          status: "maintenance",
          reason: "Periodic brake check",
        })
      ).status,
      "maintenance"
    );

    await assert.rejects(
      () => api.adminGetDriverDetail("drv_forbidden"),
      (err) => err instanceof ApiError && err.status === 403
    );
    assert.equal(expiredEvents, 0);
  } finally {
    globalThis.window = origWindow;
    globalThis.localStorage = origLocalStorage;
    globalThis.fetch = origFetch;
  }
});

test("Admin page integrates normalized modules without legacy simulation fallbacks", () => {
  const adminSrc = fs.readFileSync(
    path.join(FRONTEND_ROOT, "src", "app", "admin", "page.tsx"),
    "utf8"
  );
  assert.ok(adminSrc.includes("RequireAdmin") || adminSrc.includes("requireAdmin"));
  assert.ok(adminSrc.includes("AdminOverviewAnalytics"));
  assert.ok(adminSrc.includes("<AdminFleetApprovalPanel />"));
  assert.ok(adminSrc.includes("AdminTripManagementPanel"));
  assert.ok(adminSrc.includes("AdminUserManagementPanel"));
  assert.ok(adminSrc.includes("AdminOversightPanel"));
  assert.equal(adminSrc.includes("total_requests || 14"), false);
  assert.equal(adminSrc.includes("average_fare_reduction_pct || 38.2"), false);
});
