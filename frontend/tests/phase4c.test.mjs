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
  path.join(os.tmpdir(), "rovana-phase4c-tests-")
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
        path.join(FRONTEND_ROOT, "src", "components", "RealLeafletMap.tsx"),
        path.join(FRONTEND_ROOT, "src", "components", "BookingDetailView.tsx"),
        path.join(FRONTEND_ROOT, "src", "components", "driver", "PublishTripPanel.tsx"),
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
    const RealLeafletMap = req(
      path.join(TEMP_OUT_DIR, "src", "components", "RealLeafletMap.js")
    ).default;
    const BookingDetailView = req(
      path.join(TEMP_OUT_DIR, "src", "components", "BookingDetailView.js")
    ).BookingDetailView;
    const PublishTripPanel = req(
      path.join(TEMP_OUT_DIR, "src", "components", "driver", "PublishTripPanel.js")
    ).PublishTripPanel;

    return {
      React,
      renderHtml: ReactDOMServer.renderToStaticMarkup,
      utils,
      RealLeafletMap,
      BookingDetailView,
      PublishTripPanel,
    };
  } finally {
    Module._resolveFilename = origResolve;
  }
}

const {
  React,
  renderHtml,
  utils,
  RealLeafletMap,
  BookingDetailView,
  PublishTripPanel,
} = compileAndLoadModules();

test.after(() => {
  fs.rmSync(TEMP_OUT_DIR, { recursive: true, force: true });
});

test("isValidCoordinate validates bounds and rejects NaN, Null Island, and non-numeric inputs", () => {
  assert.equal(utils.isValidCoordinate(18.9401, 72.8347), true);
  assert.equal(utils.isValidCoordinate(-90, 180), true);
  assert.equal(utils.isValidCoordinate(NaN, 72.83), false);
  assert.equal(utils.isValidCoordinate(19.01, Infinity), false);
  assert.equal(utils.isValidCoordinate(91, 72.8), false);
  assert.equal(utils.isValidCoordinate(19.0, -181), false);
  assert.equal(utils.isValidCoordinate(0, 0), false);
  assert.equal(utils.isValidCoordinate("19.0", "72.8"), false);
  assert.equal(utils.isValidCoordinate(null, undefined), false);
});

test("sanitizeRouteStops filters invalid coords, sorts chronologically, and deduplicates overlapping pins", () => {
  const dirtyStops = [
    {
      sequence_order: 3,
      type: "dropoff",
      passenger_id: "self",
      passenger_name: "You",
      location_id: "airport_t2",
      location_name: "Airport T2",
      lat: 19.0974,
      lng: 72.8744,
      estimated_time: "09:45",
      is_user: true,
    },
    {
      sequence_order: 1,
      type: "pickup",
      passenger_id: "self",
      passenger_name: "You",
      location_id: "csmt",
      location_name: "CSMT",
      lat: 18.9401,
      lng: 72.8347,
      estimated_time: "09:00",
      is_user: true,
    },
    // Exact duplicate consecutive/identical marker
    {
      sequence_order: 1,
      type: "pickup",
      passenger_id: "self",
      passenger_name: "You",
      location_id: "csmt",
      location_name: "CSMT Duplicate",
      lat: 18.9401,
      lng: 72.8347,
      estimated_time: "09:00",
      is_user: true,
    },
    // Corrupted coordinate stop -> must be excluded cleanly
    {
      sequence_order: 2,
      type: "pickup",
      passenger_id: "broken",
      passenger_name: "Broken",
      location_id: "bad",
      location_name: "Bad Stop",
      lat: Number.NaN,
      lng: 72.85,
      estimated_time: "09:15",
      is_user: false,
    },
  ];

  const cleaned = utils.sanitizeRouteStops(dirtyStops);
  assert.equal(cleaned.length, 2);
  assert.equal(cleaned[0].location_id, "csmt");
  assert.equal(cleaned[1].location_id, "airport_t2");
  assert.equal(utils.buildOsrmRouteCacheKey(cleaned), "72.83470,18.94010;72.87440,19.09740");

  const directPath = utils.buildDirectCorridorPath(cleaned);
  assert.equal(directPath.length, 9);
  assert.deepEqual(directPath[0], [18.9401, 72.8347]);
  assert.deepEqual(directPath[directPath.length - 1], [19.0974, 72.8744]);
});

test("computeMultiLegCorridorPreview and buildDriverPreviewStops compute multi-leg route cleanly", () => {
  const csmt = { id: "csmt", name: "CSMT", category: "Station", lat: 18.9401, lng: 72.8347, address: "Fort" };
  const dadar = { id: "dadar", name: "Dadar", category: "Station", lat: 19.0178, lng: 72.8478, address: "Dadar" };
  const bkc = { id: "bkc", name: "BKC", category: "Business", lat: 19.0657, lng: 72.8687, address: "BKC" };

  const direct = utils.computeMultiLegCorridorPreview([csmt, bkc]);
  const viaDadar = utils.computeMultiLegCorridorPreview([csmt, dadar, bkc]);
  assert.ok(direct && viaDadar);
  assert.equal(direct.legCount, 1);
  assert.equal(viaDadar.legCount, 2);
  assert.ok(viaDadar.distanceKm >= direct.distanceKm);

  const driverStops = utils.buildDriverPreviewStops(csmt, bkc, dadar, "09:00");
  assert.equal(driverStops.length, 3);
  assert.equal(driverStops[0].stop_role, "origin");
  assert.equal(driverStops[1].stop_role, "waypoint");
  assert.equal(driverStops[1].passenger_name, "Driver Route Hub");
  assert.equal(driverStops[2].stop_role, "destination");

  // Same origin/destination produces no fake stops
  assert.deepEqual(utils.buildDriverPreviewStops(csmt, csmt, dadar), []);
});

test("Passenger route projection & summarizePassengerRouteEndpoints handle active/cancelled/invalid stops", () => {
  const stops = [
    {
      id: "st_1",
      sequence_order: 2,
      stop_type: "pickup",
      location_name: "Dadar Junction",
      latitude: 19.0178,
      longitude: 72.8478,
      estimated_arrival_at: "2026-12-01T04:00:00Z",
      status: "upcoming",
      is_own_stop: true,
    },
    {
      id: "st_wp",
      sequence_order: 1,
      stop_type: "waypoint",
      location_name: "CSMT Origin Hub",
      latitude: 18.9401,
      longitude: 72.8347,
      estimated_arrival_at: "2026-12-01T03:30:00Z",
      status: "upcoming",
      is_own_stop: false,
    },
    {
      id: "st_cancel",
      sequence_order: 3,
      stop_type: "dropoff",
      location_name: "Cancelled Co-rider Stop",
      latitude: 19.0544,
      longitude: 72.8402,
      estimated_arrival_at: null,
      status: "cancelled",
      is_own_stop: false,
    },
    {
      id: "st_drop",
      sequence_order: 4,
      stop_type: "dropoff",
      location_name: "Airport T2",
      latitude: 19.0974,
      longitude: 72.8744,
      estimated_arrival_at: "2026-12-01T04:30:00Z",
      status: "upcoming",
      is_own_stop: true,
    },
  ];

  const endpoints = utils.summarizePassengerRouteEndpoints(stops);
  assert.equal(endpoints.pickupName, "Dadar Junction");
  assert.equal(endpoints.dropoffName, "Airport T2");
  assert.equal(endpoints.activeWaypointCount, 1);
  assert.equal(endpoints.coPassengerStopsCount, 0);

  const mapStops = utils.getActiveRouteStopsForMap(stops);
  assert.equal(mapStops.length, 3);
  assert.equal(mapStops[0].passenger_name, "Driver Route Hub");
  assert.equal(mapStops[1].is_user, true);
  assert.equal(mapStops[2].location_name, "Airport T2");
});

test("RealLeafletMap renders honest empty state without fake stops & renders valid routes safely", () => {
  const htmlEmpty = renderHtml(
    React.createElement(RealLeafletMap, { stops: [], distanceKm: 10, durationMin: 20 })
  );
  assert.ok(htmlEmpty.includes("Route Map Coordinates Unavailable"));
  assert.ok(!htmlEmpty.includes("CSMT"));

  const htmlInvalid = renderHtml(
    React.createElement(RealLeafletMap, {
      stops: [
        {
          sequence_order: 1,
          type: "pickup",
          passenger_id: "self",
          passenger_name: "You",
          location_id: "bad",
          location_name: "Zero Point",
          lat: 0,
          lng: 0,
          estimated_time: "09:00",
          is_user: true,
        },
      ],
    })
  );
  assert.ok(htmlInvalid.includes("Route Map Coordinates Unavailable"));

  const htmlValid = renderHtml(
    React.createElement(RealLeafletMap, {
      stops: [
        {
          sequence_order: 1,
          type: "pickup",
          stop_role: "origin",
          passenger_id: "self",
          passenger_name: "You",
          location_id: "csmt",
          location_name: "CSMT",
          lat: 18.9401,
          lng: 72.8347,
          estimated_time: "09:00",
          is_user: true,
        },
        {
          sequence_order: 2,
          type: "dropoff",
          stop_role: "destination",
          passenger_id: "self",
          passenger_name: "You",
          location_id: "bkc",
          location_name: "BKC",
          lat: 19.0657,
          lng: 72.8687,
          estimated_time: "09:30",
          is_user: true,
        },
      ],
      distanceKm: 16.5,
      durationMin: 38,
    })
  );
  assert.ok(htmlValid.includes("16.5 km"));
  assert.ok(htmlValid.includes("2 Stops"));
  assert.ok(htmlValid.includes("Driver Hub"));
  assert.ok(htmlValid.includes("OpenStreetMap") || htmlValid.includes("Esri"));
});

test("BookingDetailView & PublishTripPanel SSR render Phase 4C route pickup/drop & multi-stop sequence", () => {
  const bookingHtml = renderHtml(
    React.createElement(BookingDetailView, {
      booking: {
        id: "bk_4c_1",
        trip_id: "tr_4c_1",
        ride_request_id: "rr_4c_1",
        match_offer_id: "mo_4c_1",
        status: "confirmed",
        seats_allocated: 1,
        solo_fare_inr: 280,
        pooled_fare_inr: 170,
        savings_amount_inr: 110,
        savings_pct: 39.3,
        booked_at: "2026-12-01T02:00:00Z",
        cancelled_at: null,
        cancellation_reason: null,
        trip: {
          id: "tr_4c_1",
          status: "upcoming",
          origin_name: "CSMT",
          destination_name: "Airport T2",
          scheduled_departure_at: "2026-12-01T03:30:00Z",
          estimated_arrival_at: "2026-12-01T04:30:00Z",
          seat_capacity: 4,
          seats_booked: 1,
          available_seats: 3,
          total_distance_km: 18.2,
          total_duration_min: 44,
          total_pooled_fare_inr: 170,
          vehicle: {
            category: "Sedan",
            make_model: "Honda City",
            color: "White",
            fuel_type: "Hybrid",
            passenger_seat_capacity: 4,
            luggage_capacity: 3,
            wheelchair_accessible: false,
          },
          driver: {
            display_name: "Rajesh S.",
            rating: 4.9,
            total_trips: 42,
          },
        },
        stops: [
          {
            id: "s1",
            sequence_order: 1,
            stop_type: "pickup",
            location_name: "Dadar Junction",
            latitude: 19.0178,
            longitude: 72.8478,
            estimated_arrival_at: "2026-12-01T03:50:00Z",
            status: "upcoming",
            is_own_stop: true,
          },
          {
            id: "s2",
            sequence_order: 2,
            stop_type: "dropoff",
            location_name: "Airport T2",
            latitude: 19.0974,
            longitude: 72.8744,
            estimated_arrival_at: "2026-12-01T04:30:00Z",
            status: "upcoming",
            is_own_stop: true,
          },
        ],
      },
      onRefresh: () => {},
      onRequestCancel: () => {},
    })
  );
  assert.ok(bookingHtml.includes("Your Pickup Point"));
  assert.ok(bookingHtml.includes("Your Drop-off Point"));
  assert.ok(bookingHtml.includes("Dadar Junction"));
  assert.ok(bookingHtml.includes("Airport T2"));

  const pubHtml = renderHtml(
    React.createElement(PublishTripPanel, {
      profile: {
        id: "drv_1",
        user_id: "usr_1",
        license_number: "MH01-2020-001",
        license_expiry: null,
        experience_years: 5,
        home_city: "Mumbai",
        bio: null,
        status: "active",
        verification_status: "verified",
        approval_state: "approved",
        can_publish_rides: true,
        rating: 4.8,
        total_trips: 10,
        review_notes: null,
        reviewed_at: null,
        created_at: "2026-12-01T00:00:00Z",
        updated_at: "2026-12-01T00:00:00Z",
        approval_logs: [],
      },
      vehicles: [
        {
          id: "veh_1",
          driver_id: "drv_1",
          category: "Sedan",
          make_model: "Honda City",
          plate_number: "MH01AB1234",
          color: "White",
          fuel_type: "Hybrid",
          total_seat_capacity: 5,
          passenger_seat_capacity: 4,
          luggage_capacity: 3,
          wheelchair_accessible: false,
          status: "active",
          verification_status: "verified",
          is_eligible_for_trips: true,
          verified_at: null,
          review_notes: null,
          reviewed_at: null,
          created_at: "2026-12-01T00:00:00Z",
          approval_logs: [],
        },
      ],
      locations: [
        { id: "csmt", name: "CSMT", category: "Station", lat: 18.9401, lng: 72.8347, address: "Fort" },
        { id: "bkc", name: "BKC", category: "Business", lat: 19.0657, lng: 72.8687, address: "BKC" },
      ],
      onPublishTrip: async () => {},
      renderRouteMap: ({ stops }) =>
        React.createElement("div", { "data-testid": "driver-preview-map" }, `Map(${stops.length})`),
    })
  );
  assert.ok(pubHtml.includes("Planned Stop Sequence"));
  assert.ok(pubHtml.includes('data-testid="driver-preview-map"'));
});

test("RealLeafletMap source verifies abort, resize cleanup, cache, XSS escaping, and non-thrashing animation loop", () => {
  const src = fs.readFileSync(
    path.join(FRONTEND_ROOT, "src", "components", "RealLeafletMap.tsx"),
    "utf8"
  );
  assert.ok(src.includes("AbortController"));
  assert.ok(src.includes("ResizeObserver"));
  assert.ok(src.includes("OSRM_ROUTE_CACHE"));
  assert.ok(src.includes("escapeMapHtml"));
  assert.ok(src.includes("mapInstanceRef.current.remove()"));
  assert.ok(!src.includes("[isSimulating, routeCoordinates, simProgress]") && !src.includes("simProgress]"));
});
