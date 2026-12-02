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
  path.join(os.tmpdir(), "rovana-phase3c-tests-")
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
        path.join(FRONTEND_ROOT, "src", "components", "driver", "DriverProfilePanel.tsx"),
        path.join(FRONTEND_ROOT, "src", "components", "driver", "VehicleFleetPanel.tsx"),
        path.join(FRONTEND_ROOT, "src", "components", "driver", "PublishTripPanel.tsx"),
        path.join(FRONTEND_ROOT, "src", "components", "driver", "DriverTripsPanel.tsx"),
        path.join(FRONTEND_ROOT, "src", "components", "AdminFleetApprovalPanel.tsx"),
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

  const origResolve = Module._resolveFilename;
  Module._resolveFilename = function (request, parent, isMain, options) {
    if (request === "next/link") return linkStubPath;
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
    const DriverProfileMod = req(
      path.join(TEMP_OUT_DIR, "src", "components", "driver", "DriverProfilePanel.js")
    );
    const VehicleFleetMod = req(
      path.join(TEMP_OUT_DIR, "src", "components", "driver", "VehicleFleetPanel.js")
    );
    const PublishTripMod = req(
      path.join(TEMP_OUT_DIR, "src", "components", "driver", "PublishTripPanel.js")
    );
    const DriverTripsMod = req(
      path.join(TEMP_OUT_DIR, "src", "components", "driver", "DriverTripsPanel.js")
    );
    const AdminFleetMod = req(
      path.join(TEMP_OUT_DIR, "src", "components", "AdminFleetApprovalPanel.js")
    );

    return {
      React,
      renderHtml: ReactDOMServer.renderToStaticMarkup,
      utils,
      apiMod,
      DriverProfilePanel: DriverProfileMod.DriverProfilePanel,
      VehicleFleetPanel: VehicleFleetMod.VehicleFleetPanel,
      PublishTripPanel: PublishTripMod.PublishTripPanel,
      DriverTripsPanel: DriverTripsMod.DriverTripsPanel,
      AdminFleetApprovalPanel: AdminFleetMod.AdminFleetApprovalPanel,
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
  DriverProfilePanel,
  VehicleFleetPanel,
  PublishTripPanel,
  DriverTripsPanel,
  AdminFleetApprovalPanel,
} = compileAndLoadModules();

test.after(() => {
  fs.rmSync(TEMP_OUT_DIR, { recursive: true, force: true });
});

function sampleDriverProfile(overrides = {}) {
  return {
    id: "drv_101",
    license_number: "MH-01-2026-123456",
    license_expiry: "2032-12-31T23:59:00Z",
    experience_years: 6,
    home_city: "Mumbai",
    bio: "Daily South Mumbai to BKC commuter",
    status: "active",
    verification_status: "verified",
    approval_state: "approved",
    verified_at: "2026-11-25T09:00:00Z",
    review_notes: "Manual license verification passed.",
    reviewed_at: "2026-11-25T09:00:00Z",
    rating: 4.9,
    total_trips: 42,
    can_publish_rides: true,
    vehicles_count: 1,
    verified_vehicles_count: 1,
    created_at: "2026-11-25T08:00:00Z",
    updated_at: "2026-11-25T09:00:00Z",
    approval_logs: [
      {
        id: "log_1",
        entity_type: "driver",
        entity_id: "drv_101",
        action: "approve",
        previous_status: "pending",
        new_status: "verified",
        reason: "Manual license verification passed.",
        created_at: "2026-11-25T09:00:00Z",
      },
    ],
    ...overrides,
  };
}

function sampleVehicle(overrides = {}) {
  return {
    id: "veh_101",
    driver_id: "drv_101",
    category: "EV",
    make_model: "Tata Nexon EV",
    plate_number: "MH-01-EV-4321",
    color: "Sage Green",
    fuel_type: "EV",
    total_seat_capacity: 5,
    passenger_seat_capacity: 4,
    luggage_capacity: 3,
    wheelchair_accessible: true,
    status: "active",
    verification_status: "verified",
    is_eligible_for_trips: true,
    verified_at: "2026-11-25T09:10:00Z",
    review_notes: "RC verified.",
    reviewed_at: "2026-11-25T09:10:00Z",
    created_at: "2026-11-25T08:15:00Z",
    updated_at: "2026-11-25T09:10:00Z",
    ...overrides,
  };
}

function sampleLocations() {
  return [
    {
      id: "csmt",
      name: "CSMT Station",
      area: "South Mumbai",
      lat: 18.9398,
      lng: 72.8355,
      zone: "South",
    },
    {
      id: "dadar",
      name: "Dadar TT Circle",
      area: "Central Mumbai",
      lat: 19.0178,
      lng: 72.8478,
      zone: "Central",
    },
    {
      id: "bkc",
      name: "BKC Jio World",
      area: "Bandra East",
      lat: 19.0653,
      lng: 72.868,
      zone: "Western Suburbs",
    },
  ];
}

function sampleDriverTrip(overrides = {}) {
  return {
    id: "trp_driver_501",
    vehicle_id: "veh_101",
    status: "upcoming",
    origin_location_id: "csmt",
    destination_location_id: "bkc",
    origin_name: "CSMT Station",
    destination_name: "BKC Jio World",
    scheduled_departure_at: "2099-06-15T09:00:00Z",
    estimated_arrival_at: "2099-06-15T09:42:00Z",
    started_at: null,
    completed_at: null,
    cancelled_at: null,
    cancellation_reason: null,
    seat_capacity: 3,
    seats_booked: 1,
    available_seats: 2,
    luggage_capacity_units: 2,
    accessibility_available: true,
    driver_notes: "Pickup near Gate 2",
    total_distance_km: 16.4,
    total_duration_min: 42,
    total_pooled_fare_inr: 220,
    vehicle: {
      category: "EV",
      make_model: "Tata Nexon EV",
      color: "Sage Green",
      fuel_type: "EV",
      passenger_seat_capacity: 4,
      luggage_capacity: 3,
      wheelchair_accessible: true,
    },
    stops: [
      {
        id: "stp_w1",
        sequence_order: 1,
        stop_type: "waypoint",
        location_name: "CSMT Station",
        latitude: 18.9398,
        longitude: 72.8355,
        estimated_arrival_at: "2099-06-15T09:00:00Z",
        actual_arrival_at: null,
        status: "pending",
        is_own_stop: false,
      },
      {
        id: "stp_p1",
        sequence_order: 2,
        stop_type: "pickup",
        location_name: "Dadar TT Circle",
        latitude: 19.0178,
        longitude: 72.8478,
        estimated_arrival_at: "2099-06-15T09:20:00Z",
        actual_arrival_at: null,
        status: "pending",
        is_own_stop: false,
      },
    ],
    passengers: [
      {
        label: "Aarav M.",
        seats_allocated: 1,
        status: "confirmed",
        pickup_name: "Dadar TT Circle",
        drop_name: "BKC Jio World",
        is_self: false,
        // Synthetic leak keys to ensure safe projection drops them
        phone: "+91-9999900001",
        email: "passenger-secret@example.com",
      },
    ],
    created_at: "2026-11-25T10:00:00Z",
    updated_at: "2026-11-25T10:00:00Z",
    ...overrides,
  };
}

test("validateDriverProfileForm normalizes license, checks expiry, and rejects invalid inputs", () => {
  const fixedNow = Date.parse("2026-11-25T12:00:00Z");

  const ok = utils.validateDriverProfileForm({
    licenseNumber: "  mh-01 2026 9988 ",
    licenseExpiryDate: "2030-05-20",
    experienceYears: 5,
    homeCity: "Mumbai",
    nowMs: fixedNow,
  });
  assert.equal(ok.valid, true);
  assert.equal(ok.normalizedLicense, "MH-01 2026 9988");
  assert.ok(ok.expiryIso);

  const bad = utils.validateDriverProfileForm({
    licenseNumber: "AB",
    licenseExpiryDate: "2025-01-01",
    experienceYears: 95,
    homeCity: "X",
    nowMs: fixedNow,
  });
  assert.equal(bad.valid, false);
  assert.ok(bad.errors.some((e) => e.includes("5-40")));
  assert.ok(bad.errors.some((e) => e.includes("future")));
  assert.ok(bad.errors.some((e) => e.includes("0 and 80")));
  assert.ok(bad.errors.some((e) => e.includes("2 characters")));
});

test("validateVehicleForm enforces category, plate normalization, and driver-seat exclusion", () => {
  const ok = utils.validateVehicleForm({
    category: "EV",
    makeModel: "Tata Nexon EV",
    plateNumber: "  mh-02-ab 1234 ",
    fuelType: "EV",
    totalSeatCapacity: 5,
    passengerSeatCapacity: 4,
    luggageCapacity: 2,
  });
  assert.equal(ok.valid, true);
  assert.equal(ok.normalizedPlate, "MH-02-AB 1234");

  const badSeats = utils.validateVehicleForm({
    category: "Sedan",
    makeModel: "Honda City",
    plateNumber: "MH-01-CD-5678",
    fuelType: "Petrol",
    totalSeatCapacity: 4,
    passengerSeatCapacity: 4,
    luggageCapacity: 15,
  });
  assert.equal(badSeats.valid, false);
  assert.ok(badSeats.errors.some((e) => e.includes("strictly less than total seats")));
  assert.ok(badSeats.errors.some((e) => e.includes("Luggage capacity")));
});

test("validateDriverPublishTripForm validates route hubs, waypoints, seats, luggage, and accessibility", () => {
  const fixedNow = Date.parse("2026-11-25T10:00:00Z");

  const valid = utils.validateDriverPublishTripForm({
    vehicleId: "veh_101",
    originLocationId: "csmt",
    destinationLocationId: "bkc",
    waypointLocationIds: ["dadar"],
    departureDate: "2026-11-26",
    departureTime: "09:30",
    seatCapacity: 3,
    maxVehiclePassengerSeats: 4,
    luggageCapacityUnits: 2,
    maxVehicleLuggage: 3,
    accessibilityAvailable: true,
    vehicleWheelchairAccessible: true,
    nowMs: fixedNow,
  });
  assert.equal(valid.valid, true);
  assert.ok(valid.departureIso);

  const bad = utils.validateDriverPublishTripForm({
    vehicleId: "",
    originLocationId: "csmt",
    destinationLocationId: "csmt",
    waypointLocationIds: ["csmt", "dadar", "dadar"],
    departureDate: "2026-11-24",
    departureTime: "08:00",
    seatCapacity: 5,
    maxVehiclePassengerSeats: 4,
    luggageCapacityUnits: 5,
    maxVehicleLuggage: 2,
    accessibilityAvailable: true,
    vehicleWheelchairAccessible: false,
    nowMs: fixedNow,
  });
  assert.equal(bad.valid, false);
  assert.ok(bad.errors.some((e) => e.includes("approved, active vehicle")));
  assert.ok(bad.errors.some((e) => e.includes("distinct")));
  assert.ok(bad.errors.some((e) => e.includes("future")));
  assert.ok(bad.errors.some((e) => e.includes("Published passenger seats")));
  assert.ok(bad.errors.some((e) => e.includes("Luggage allowance")));
  assert.ok(bad.errors.some((e) => e.includes("Wheelchair accessibility")));
});

test("Trip editability and safe display projection lock booked route/time and omit PII", () => {
  const upcomingUnbooked = sampleDriverTrip({ status: "upcoming", seats_booked: 0 });
  const upcomingBooked = sampleDriverTrip({ status: "upcoming", seats_booked: 2 });
  const inProgress = sampleDriverTrip({ status: "in_progress", seats_booked: 2 });

  assert.equal(utils.canDriverEditOrCancelTrip(upcomingUnbooked), true);
  assert.equal(utils.canDriverEditOrCancelTrip(upcomingBooked), true);
  assert.equal(utils.canDriverEditOrCancelTrip(inProgress), false);

  assert.equal(utils.canDriverModifyTripRouteOrTime(upcomingUnbooked), true);
  assert.equal(utils.canDriverModifyTripRouteOrTime(upcomingBooked), false);
  assert.equal(utils.canDriverModifyTripRouteOrTime(inProgress), false);

  const safe = utils.projectDriverTripForSafeDisplay(upcomingBooked);
  assert.equal(safe.participants.length, 1);
  assert.equal(safe.participants[0].label, "Aarav M.");
  assert.equal("phone" in safe.participants[0], false);
  assert.equal("email" in safe.participants[0], false);
});

test("DriverProfilePanel SSR covers onboarding, approved state, and rejected resubmit flow", () => {
  const noop = async () => {};

  const onboardingHtml = renderHtml(
    React.createElement(DriverProfilePanel, {
      profile: null,
      onCreateProfile: noop,
      onUpdateProfile: noop,
    })
  );
  assert.ok(onboardingHtml.includes("Driver License Number"));
  assert.ok(onboardingHtml.includes("Mumbai"));
  assert.ok(onboardingHtml.includes("Submit Onboarding Profile"));

  const approvedHtml = renderHtml(
    React.createElement(DriverProfilePanel, {
      profile: sampleDriverProfile(),
      onCreateProfile: noop,
      onUpdateProfile: noop,
    })
  );
  assert.ok(approvedHtml.includes("MH-01-2026-123456"));
  assert.ok(approvedHtml.includes("4.9"));
  assert.ok(approvedHtml.includes("42"));
  assert.ok(approvedHtml.includes("Manual license verification passed."));

  const rejectedHtml = renderHtml(
    React.createElement(DriverProfilePanel, {
      profile: sampleDriverProfile({
        verification_status: "rejected",
        approval_state: "rejected",
        can_publish_rides: false,
        review_notes: "License photo unclear",
      }),
      onCreateProfile: noop,
      onUpdateProfile: noop,
    })
  );
  assert.ok(rejectedHtml.includes("License photo unclear"));
  assert.ok(rejectedHtml.includes("Resubmit"));
});

test("VehicleFleetPanel SSR enforces onboarding prerequisite and renders vehicle verification state", () => {
  const noop = async () => {};

  const blockedHtml = renderHtml(
    React.createElement(VehicleFleetPanel, {
      hasDriverProfile: false,
      vehicles: [],
      onRegisterVehicle: noop,
      onUpdateVehicle: noop,
    })
  );
  assert.ok(blockedHtml.includes("Complete Driver Onboarding First"));

  const fleetHtml = renderHtml(
    React.createElement(VehicleFleetPanel, {
      hasDriverProfile: true,
      vehicles: [
        sampleVehicle(),
        sampleVehicle({
          id: "veh_pending",
          make_model: "Maruti Ertiga",
          plate_number: "MH-04-XY-8899",
          verification_status: "pending",
          is_eligible_for_trips: false,
          wheelchair_accessible: false,
          review_notes: null,
        }),
      ],
      onRegisterVehicle: noop,
      onUpdateVehicle: noop,
    })
  );
  assert.ok(fleetHtml.includes("Tata Nexon EV"));
  assert.ok(fleetHtml.includes("MH-01-EV-4321"));
  assert.ok(fleetHtml.includes("Maruti Ertiga"));
  assert.ok(fleetHtml.includes("MH-04-XY-8899"));
  assert.ok(fleetHtml.includes("Wheelchair"));
});

test("PublishTripPanel SSR gates pending drivers and renders route preview for approved fleet", () => {
  const noop = async () => {};

  const gatedHtml = renderHtml(
    React.createElement(PublishTripPanel, {
      profile: sampleDriverProfile({
        verification_status: "pending",
        approval_state: "pending",
        can_publish_rides: false,
      }),
      vehicles: [
        sampleVehicle({
          verification_status: "pending",
          is_eligible_for_trips: false,
        }),
      ],
      locations: sampleLocations(),
      onPublishTrip: noop,
    })
  );
  assert.ok(gatedHtml.includes("Ride Publishing Locked Until Verification Complete"));
  assert.ok(gatedHtml.includes("not onboarded") || gatedHtml.includes("pending"));

  const readyHtml = renderHtml(
    React.createElement(PublishTripPanel, {
      profile: sampleDriverProfile(),
      vehicles: [sampleVehicle()],
      locations: sampleLocations(),
      onPublishTrip: noop,
    })
  );
  assert.ok(readyHtml.includes("CSMT Station"));
  assert.ok(readyHtml.includes("Publish Shared Ride"));
  assert.ok(readyHtml.includes("Tata Nexon EV"));
  assert.ok(readyHtml.includes("Enable wheelchair accessibility"));
});

test("DriverTripsPanel and AdminFleetApprovalPanel SSR render expected lifecycle states", () => {
  const noop = async () => {};

  const emptyHtml = renderHtml(
    React.createElement(DriverTripsPanel, {
      trips: [],
      onStartTrip: noop,
      onCompleteTrip: noop,
      onCancelTrip: noop,
      busyTripId: null,
    })
  );
  assert.ok(emptyHtml.includes("No published rides found"));

  const upcomingHtml = renderHtml(
    React.createElement(DriverTripsPanel, {
      trips: [sampleDriverTrip()],
      onStartTrip: noop,
      onCompleteTrip: noop,
      onCancelTrip: noop,
      busyTripId: null,
    })
  );
  assert.ok(upcomingHtml.includes("trp_driver_501"));
  assert.ok(upcomingHtml.includes("CSMT Station"));
  assert.ok(upcomingHtml.includes("BKC Jio World"));
  assert.ok(upcomingHtml.includes("1 passenger booking record(s)"));
  assert.ok(upcomingHtml.includes("Start Trip"));
  assert.ok(upcomingHtml.includes("Cancel Trip"));
  assert.equal(upcomingHtml.includes("passenger-secret@example.com"), false);
  assert.equal(upcomingHtml.includes("+91-9999900001"), false);

  const inProgressHtml = renderHtml(
    React.createElement(DriverTripsPanel, {
      trips: [sampleDriverTrip({ id: "trp_live", status: "in_progress" })],
      onStartTrip: noop,
      onCompleteTrip: noop,
      onCancelTrip: noop,
      busyTripId: null,
    })
  );
  assert.ok(inProgressHtml.includes("Complete Trip"));

  const adminShellHtml = renderHtml(React.createElement(AdminFleetApprovalPanel));
  assert.ok(adminShellHtml.includes("Loading") || adminShellHtml.includes("Fleet"));
});

test("API client invokes Phase 3C endpoints cleanly, handles 403/422 errors, and clears auth on 401", async () => {
  const store = new Map([["rovana_token", "phase3c-jwt-token"]]);
  let expiredEvents = 0;

  const origWindow = globalThis.window;
  const origLocalStorage = globalThis.localStorage;
  const origFetch = globalThis.fetch;

  const mockStorage = {
    getItem: (k) => (store.has(k) ? store.get(k) : null),
    setItem: (k, v) => store.set(k, String(v)),
    removeItem: (k) => store.delete(k),
  };

  globalThis.localStorage = mockStorage;
  globalThis.window = {
    dispatchEvent: (evt) => {
      if (evt?.type === "rovana:auth-expired") expiredEvents += 1;
    },
  };

  const calls = [];
  globalThis.fetch = async (url, options = {}) => {
    const u = String(url);
    calls.push({ url: u, method: options.method || "GET", headers: options.headers || {} });

    if (u.endsWith("/drivers") && options.method === "POST") {
      return { ok: true, status: 201, json: async () => sampleDriverProfile({ approval_state: "pending", verification_status: "pending", can_publish_rides: false }) };
    }
    if (u.endsWith("/drivers/me") && (options.method === "GET" || !options.method)) {
      return { ok: true, status: 200, json: async () => sampleDriverProfile() };
    }
    if (u.endsWith("/drivers/me") && options.method === "PATCH") {
      return { ok: true, status: 200, json: async () => sampleDriverProfile({ home_city: "Pune" }) };
    }
    if (u.endsWith("/vehicles") && options.method === "POST") {
      return { ok: true, status: 201, json: async () => sampleVehicle({ verification_status: "pending", is_eligible_for_trips: false }) };
    }
    if (u.endsWith("/vehicles") && (options.method === "GET" || !options.method)) {
      return { ok: true, status: 200, json: async () => [sampleVehicle()] };
    }
    if (u.endsWith("/vehicles/veh_101") && (options.method === "GET" || !options.method)) {
      return { ok: true, status: 200, json: async () => sampleVehicle() };
    }
    if (u.endsWith("/vehicles/veh_101") && options.method === "PATCH") {
      return { ok: true, status: 200, json: async () => sampleVehicle({ color: "Pearl White" }) };
    }
    if (u.endsWith("/admin/fleet/drivers?verification_status=pending")) {
      return { ok: true, status: 200, json: async () => [] };
    }
    if (u.endsWith("/admin/fleet/drivers/drv_101/review")) {
      return { ok: true, status: 200, json: async () => ({ id: "drv_101", driver_display_name: "Rohan S.", approval_state: "approved", verification_status: "verified" }) };
    }
    if (u.endsWith("/admin/fleet/vehicles")) {
      return { ok: true, status: 200, json: async () => [] };
    }
    if (u.endsWith("/admin/fleet/vehicles/veh_101/review")) {
      return { ok: true, status: 200, json: async () => ({ id: "veh_101", driver_id: "drv_101", verification_status: "verified" }) };
    }
    if (u.endsWith("/driver-trips") && options.method === "POST") {
      return { ok: true, status: 201, json: async () => sampleDriverTrip() };
    }
    if (u.includes("/driver-trips?status=upcoming&limit=20")) {
      return { ok: true, status: 200, json: async () => [sampleDriverTrip()] };
    }
    if (u.endsWith("/driver-trips/trp_driver_501") && (options.method === "GET" || !options.method)) {
      return { ok: true, status: 200, json: async () => sampleDriverTrip() };
    }
    if (u.endsWith("/driver-trips/trp_driver_501") && options.method === "PATCH") {
      return { ok: true, status: 200, json: async () => sampleDriverTrip({ driver_notes: "Gate 4" }) };
    }
    if (u.endsWith("/driver-trips/trp_driver_501/cancel")) {
      return { ok: true, status: 200, json: async () => sampleDriverTrip({ status: "cancelled", cancellation_reason: "Weather delay" }) };
    }
    if (u.endsWith("/driver-trips/trp_driver_501/start")) {
      return { ok: true, status: 200, json: async () => sampleDriverTrip({ status: "in_progress" }) };
    }
    if (u.endsWith("/driver-trips/trp_driver_501/complete")) {
      return { ok: true, status: 200, json: async () => sampleDriverTrip({ status: "completed" }) };
    }
    if (u.endsWith("/driver-trips/trp_blocked/cancel")) {
      return { ok: false, status: 403, json: async () => ({ detail: "Driver account must be verified." }) };
    }
    if (u.endsWith("/driver-trips/trp_expired/start")) {
      return { ok: false, status: 401, json: async () => ({ detail: "Session expired" }) };
    }
    return { ok: true, status: 200, json: async () => ({}) };
  };

  try {
    const { api, ApiError } = apiMod;

    // Earlier Phase 3A/3B/legacy methods preserved
    for (const fn of [
      "getMatches",
      "createNormalizedRideRequest",
      "acceptNormalizedMatchOffer",
      "listNormalizedBookings",
      "getNormalizedSharedTrip",
    ]) {
      assert.equal(typeof api[fn], "function");
    }

    const created = await api.createDriverProfile({
      license_number: "MH-01-2026-123456",
      experience_years: 6,
      home_city: "Mumbai",
    });
    assert.equal(created.can_publish_rides, false);
    assert.equal(calls[0].headers.Authorization, "Bearer phase3c-jwt-token");

    const me = await api.getMyDriverProfile();
    assert.equal(me.id, "drv_101");

    const updatedProf = await api.updateMyDriverProfile({ home_city: "Pune" });
    assert.equal(updatedProf.home_city, "Pune");

    const vehNew = await api.registerVehicle({
      category: "EV",
      make_model: "Tata Nexon EV",
      plate_number: "MH-01-EV-4321",
      fuel_type: "EV",
      total_seat_capacity: 5,
      passenger_seat_capacity: 4,
      luggage_capacity: 3,
      wheelchair_accessible: true,
    });
    assert.equal(vehNew.is_eligible_for_trips, false);

    assert.equal((await api.listMyVehicles()).length, 1);
    assert.equal((await api.getMyVehicle("veh_101")).id, "veh_101");
    assert.equal((await api.updateMyVehicle("veh_101", { color: "Pearl White" })).color, "Pearl White");

    await api.adminListDrivers("pending");
    const revDrv = await api.adminReviewDriver("drv_101", { decision: "approve", reason: "Verified" });
    assert.equal(revDrv.approval_state, "approved");

    await api.adminListVehicles();
    const revVeh = await api.adminReviewVehicle("veh_101", { decision: "approve", reason: "Verified" });
    assert.equal(revVeh.verification_status, "verified");

    const published = await api.publishDriverTrip({
      vehicle_id: "veh_101",
      origin_location_id: "csmt",
      destination_location_id: "bkc",
      waypoint_location_ids: ["dadar"],
      scheduled_departure_at: "2099-06-15T09:00:00Z",
      seat_capacity: 3,
      luggage_capacity_units: 2,
      accessibility_available: true,
    });
    assert.equal(published.id, "trp_driver_501");

    const listed = await api.listDriverTrips({ status: "upcoming", limit: 20 });
    assert.equal(listed.length, 1);

    assert.equal((await api.getDriverTrip("trp_driver_501")).seat_capacity, 3);
    assert.equal((await api.updateDriverTrip("trp_driver_501", { driver_notes: "Gate 4" })).driver_notes, "Gate 4");
    assert.equal((await api.startDriverTrip("trp_driver_501")).status, "in_progress");
    assert.equal((await api.completeDriverTrip("trp_driver_501")).status, "completed");
    assert.equal(
      (await api.cancelDriverTrip("trp_driver_501", { reason: "Weather delay" })).status,
      "cancelled"
    );

    // 403 error must preserve token
    await assert.rejects(
      () => api.cancelDriverTrip("trp_blocked", { reason: "Test" }),
      (err) => err instanceof ApiError && err.status === 403
    );
    assert.equal(expiredEvents, 0);
    assert.equal(store.get("rovana_token"), "phase3c-jwt-token");

    // 401 error must clear token & emit expiry
    await assert.rejects(
      () => api.startDriverTrip("trp_expired"),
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

test("Source integration checks verify Driver Hub nav, admin approval wiring, and duplicate locks", () => {
  const navSrc = fs.readFileSync(
    path.join(FRONTEND_ROOT, "src", "components", "Navigation.tsx"),
    "utf8"
  );
  const adminSrc = fs.readFileSync(
    path.join(FRONTEND_ROOT, "src", "app", "admin", "page.tsx"),
    "utf8"
  );
  const driverPageSrc = fs.readFileSync(
    path.join(FRONTEND_ROOT, "src", "app", "driver", "page.tsx"),
    "utf8"
  );
  const driverTripPageSrc = fs.readFileSync(
    path.join(FRONTEND_ROOT, "src", "app", "driver", "trips", "[tripId]", "page.tsx"),
    "utf8"
  );

  assert.ok(navSrc.includes('href: "/driver"'));
  assert.ok(navSrc.includes("Driver Hub"));
  assert.ok(adminSrc.includes("<AdminFleetApprovalPanel />"));
  assert.ok(driverPageSrc.includes("tripActionLockRef"));
  assert.ok(driverPageSrc.includes("err.status === 404"));
  assert.ok(driverTripPageSrc.includes("mutationLockRef"));
});
