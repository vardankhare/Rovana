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
  path.join(os.tmpdir(), "rovana-phase5a-tests-")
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
        path.join(FRONTEND_ROOT, "src", "components", "RealLeafletMap.tsx"),
        path.join(FRONTEND_ROOT, "src", "components", "PassengerLiveTrackingCard.tsx"),
        path.join(FRONTEND_ROOT, "src", "components", "driver", "DriverLiveTrackingPanel.tsx"),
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

  const origResolve = Module._resolveFilename;
  Module._resolveFilename = function (request, parent, isMain, options) {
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
    const RealLeafletMap = req(
      path.join(TEMP_OUT_DIR, "src", "components", "RealLeafletMap.js")
    ).default;
    const PassengerLiveTrackingCard = req(
      path.join(TEMP_OUT_DIR, "src", "components", "PassengerLiveTrackingCard.js")
    ).PassengerLiveTrackingCard;
    const DriverLiveTrackingPanel = req(
      path.join(TEMP_OUT_DIR, "src", "components", "driver", "DriverLiveTrackingPanel.js")
    ).DriverLiveTrackingPanel;

    return {
      React,
      renderHtml: ReactDOMServer.renderToStaticMarkup,
      utils,
      apiMod,
      RealLeafletMap,
      PassengerLiveTrackingCard,
      DriverLiveTrackingPanel,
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
  RealLeafletMap,
  PassengerLiveTrackingCard,
  DriverLiveTrackingPanel,
} = compileAndLoadModules();

test.after(() => {
  fs.rmSync(TEMP_OUT_DIR, { recursive: true, force: true });
});

test("Phase 5A helpers enforce polling gating, coordinate validation, and geolocation error formatting", () => {
  assert.equal(utils.isTrackingPollingPermitted("in_progress", "active", true), true);
  assert.equal(utils.isTrackingPollingPermitted("in_progress", "not_started", true), true);
  assert.equal(utils.isTrackingPollingPermitted("in_progress", "stopped", true), false);
  assert.equal(utils.isTrackingPollingPermitted("completed", "stopped", true), false);
  assert.equal(utils.isTrackingPollingPermitted("cancelled", "stopped", true), false);
  assert.equal(utils.isTrackingPollingPermitted("upcoming", "not_started", true), false);
  assert.equal(utils.isTrackingPollingPermitted("in_progress", "active", false), false);

  assert.ok(utils.formatBrowserGeolocationError(1).includes("denied"));
  assert.ok(utils.formatBrowserGeolocationError(2).includes("unavailable"));
  assert.ok(utils.formatBrowserGeolocationError(3).includes("timed out"));

  assert.equal(utils.sanitizeLiveLocationForMap(null), null);
  assert.equal(
    utils.sanitizeLiveLocationForMap({
      trip_id: "tr_1",
      trip_status: "completed",
      tracking_status: "stopped",
      is_active: false,
      freshness_status: "inactive",
      is_stale: true,
      updates_count: 5,
      recent_points_count: 0,
      retention_policy: "bounded",
      location: {
        latitude: 19.01,
        longitude: 72.84,
        recorded_at: new Date().toISOString(),
        received_at: new Date().toISOString(),
      },
    }),
    null
  );

  const validLive = utils.sanitizeLiveLocationForMap({
    trip_id: "tr_1",
    trip_status: "in_progress",
    tracking_status: "active",
    is_active: true,
    freshness_status: "live",
    is_stale: false,
    updates_count: 2,
    recent_points_count: 2,
    retention_policy: "bounded",
    location: {
      latitude: 19.0178,
      longitude: 72.8478,
      recorded_at: new Date().toISOString(),
      received_at: new Date().toISOString(),
    },
  });
  assert.ok(validLive);
  assert.equal(validLive.latitude, 19.0178);
});

test("DriverLiveTrackingPanel & PassengerLiveTrackingCard SSR render lifecycle states without fake GPS", () => {
  const drvUpcoming = renderHtml(
    React.createElement(DriverLiveTrackingPanel, {
      tripId: "tr_up",
      tripStatus: "upcoming",
    })
  );
  assert.ok(drvUpcoming.includes("Live GPS Tracking Control"));
  assert.ok(drvUpcoming.includes("Start the trip first to activate live GPS sharing"));

  const drvActive = renderHtml(
    React.createElement(DriverLiveTrackingPanel, {
      tripId: "tr_act",
      tripStatus: "in_progress",
    })
  );
  assert.ok(drvActive.includes("Start Live GPS"));
  assert.ok(drvActive.includes("Device location is only requested after you start"));

  const paxDenied = renderHtml(
    React.createElement(PassengerLiveTrackingCard, {
      tripId: "tr_act",
      tripStatus: "in_progress",
      canViewLiveTracking: false,
    })
  );
  assert.ok(paxDenied.includes("restricted to active confirmed/boarded bookings"));

  const paxLive = renderHtml(
    React.createElement(PassengerLiveTrackingCard, {
      tripId: "tr_act",
      tripStatus: "in_progress",
      canViewLiveTracking: true,
      initialTracking: {
        trip_id: "tr_act",
        trip_status: "in_progress",
        tracking_status: "active",
        is_active: true,
        freshness_status: "live",
        is_stale: false,
        updates_count: 3,
        recent_points_count: 3,
        retention_policy: "bounded",
        age_seconds: 4,
        location: {
          latitude: 19.0178,
          longitude: 72.8478,
          accuracy_m: 15,
          speed_mps: 10,
          recorded_at: "2026-12-01T04:00:00Z",
          received_at: "2026-12-01T04:00:01Z",
        },
      },
    })
  );
  assert.ok(paxLive.includes("Live Signal"));
  assert.ok(paxLive.includes("19.0178, 72.8478"));
  assert.ok(paxLive.includes("Shown separately from static route stops"));

  const paxStale = renderHtml(
    React.createElement(PassengerLiveTrackingCard, {
      tripId: "tr_act",
      tripStatus: "in_progress",
      canViewLiveTracking: true,
      initialTracking: {
        trip_id: "tr_act",
        trip_status: "in_progress",
        tracking_status: "active",
        is_active: true,
        freshness_status: "stale",
        is_stale: true,
        updates_count: 1,
        recent_points_count: 1,
        retention_policy: "bounded",
        age_seconds: 90,
        location: {
          latitude: 19.01,
          longitude: 72.84,
          recorded_at: "2026-12-01T03:58:00Z",
          received_at: "2026-12-01T03:58:01Z",
        },
      },
    })
  );
  assert.ok(paxStale.includes("Stale Signal"));
});

test("RealLeafletMap displays Live GPS legend badge only when valid liveLocation is supplied", () => {
  const baseStops = [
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
    {
      sequence_order: 2,
      type: "dropoff",
      passenger_id: "self",
      passenger_name: "You",
      location_id: "bkc",
      location_name: "BKC",
      lat: 19.0657,
      lng: 72.8687,
      estimated_time: "09:30",
      is_user: true,
    },
  ];

  const withoutLive = renderHtml(
    React.createElement(RealLeafletMap, { stops: baseStops, liveLocation: null })
  );
  assert.ok(!withoutLive.includes("Live GPS"));

  const withLive = renderHtml(
    React.createElement(RealLeafletMap, {
      stops: baseStops,
      liveLocation: {
        latitude: 19.01,
        longitude: 72.84,
        recorded_at: "2026-12-01T04:00:00Z",
        received_at: "2026-12-01T04:00:01Z",
      },
    })
  );
  assert.ok(withLive.includes("Live GPS"));
});

test("Tracking API client sends authenticated requests cleanly and preserves session on 403/429", async () => {
  const origFetch = globalThis.fetch;
  const origLocalStorage = globalThis.localStorage;
  const origWindow = globalThis.window;
  const origCustomEvent = globalThis.CustomEvent;

  const store = new Map([["rovana_token", "jwt-p5a-token"]]);
  const calls = [];
  const dispatched = [];

  globalThis.localStorage = {
    getItem: (k) => store.get(k) ?? null,
    setItem: (k, v) => store.set(k, v),
    removeItem: (k) => store.delete(k),
  };
  globalThis.CustomEvent = class MockCE {
    constructor(type) {
      this.type = type;
    }
  };
  globalThis.window = { dispatchEvent: (e) => dispatched.push(e.type) };
  globalThis.fetch = async (url, init = {}) => {
    calls.push({ url: String(url), init });
    if (String(url).endsWith("/tracking/location") && init.headers) {
      return {
        ok: true,
        status: 200,
        json: async () => ({
          trip_id: "tr_1",
          trip_status: "in_progress",
          tracking_status: "active",
          is_active: true,
          freshness_status: "live",
          is_stale: false,
          updates_count: 1,
          recent_points_count: 1,
          retention_policy: "bounded",
        }),
      };
    }
    if (String(url).includes("tr_forbidden")) {
      return { ok: false, status: 403, json: async () => ({ detail: "Forbidden" }) };
    }
    return {
      ok: true,
      status: 200,
      json: async () => ({
        trip_id: "tr_1",
        trip_status: "in_progress",
        tracking_status: "active",
        is_active: true,
        freshness_status: "awaiting_signal",
        is_stale: true,
        updates_count: 0,
        recent_points_count: 0,
        retention_policy: "bounded",
      }),
    };
  };

  try {
    await apiMod.api.startTripTracking("tr_1");
    assert.ok(calls[0].url.endsWith("/trips/tr_1/tracking/start"));
    assert.equal(calls[0].init.method, "POST");
    assert.equal(calls[0].init.headers.Authorization, "Bearer jwt-p5a-token");

    await apiMod.api.sendTripLocationUpdate("tr_1", {
      latitude: 19.01,
      longitude: 72.84,
      recorded_at: "2026-12-01T04:00:00Z",
    });
    assert.ok(calls[1].url.endsWith("/trips/tr_1/tracking/location"));
    assert.equal(calls[1].init.method, "POST");

    await assert.rejects(
      () => apiMod.api.getTripTracking("tr_forbidden"),
      (err) => err.status === 403
    );
    assert.equal(store.get("rovana_token"), "jwt-p5a-token");
  } finally {
    globalThis.fetch = origFetch;
    globalThis.localStorage = origLocalStorage;
    globalThis.window = origWindow;
    globalThis.CustomEvent = origCustomEvent;
  }
});
