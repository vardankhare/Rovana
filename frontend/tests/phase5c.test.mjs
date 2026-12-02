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
  path.join(os.tmpdir(), "rovana-phase5c-tests-")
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
        path.join(FRONTEND_ROOT, "src", "utils", "useTripTrackingWebSocket.ts"),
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
    const RealLeafletMap = req(
      path.join(TEMP_OUT_DIR, "src", "components", "RealLeafletMap.js")
    ).default;
    const PassengerLiveTrackingCard = req(
      path.join(TEMP_OUT_DIR, "src", "components", "PassengerLiveTrackingCard.js")
    ).PassengerLiveTrackingCard;

    return {
      React,
      renderHtml: ReactDOMServer.renderToStaticMarkup,
      utils,
      RealLeafletMap,
      PassengerLiveTrackingCard,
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
  PassengerLiveTrackingCard,
} = compileAndLoadModules();

test.after(() => {
  fs.rmSync(TEMP_OUT_DIR, { recursive: true, force: true });
});

test("PassengerLiveTrackingCard renders distinct lifecycle, stale, stopped, and trip-ended labels cleanly", () => {
  const awaitingHtml = renderHtml(
    React.createElement(PassengerLiveTrackingCard, {
      tripId: "tr_c1",
      tripStatus: "in_progress",
      canViewLiveTracking: true,
      initialTracking: {
        trip_id: "tr_c1",
        trip_status: "in_progress",
        tracking_status: "active",
        is_active: true,
        freshness_status: "awaiting_signal",
        is_stale: true,
        updates_count: 0,
        recent_points_count: 0,
        retention_policy: "bounded",
      },
    })
  );
  assert.ok(awaitingHtml.includes("Awaiting GPS"));
  assert.ok(!awaitingHtml.includes("Live Signal"));

  const pausedHtml = renderHtml(
    React.createElement(PassengerLiveTrackingCard, {
      tripId: "tr_c1",
      tripStatus: "in_progress",
      canViewLiveTracking: true,
      initialTracking: {
        trip_id: "tr_c1",
        trip_status: "in_progress",
        tracking_status: "paused",
        is_active: false,
        freshness_status: "paused",
        is_stale: true,
        updates_count: 2,
        recent_points_count: 2,
        retention_policy: "bounded",
      },
    })
  );
  assert.ok(pausedHtml.includes("Paused"));

  const stoppedHtml = renderHtml(
    React.createElement(PassengerLiveTrackingCard, {
      tripId: "tr_c1",
      tripStatus: "in_progress",
      canViewLiveTracking: true,
      initialTracking: {
        trip_id: "tr_c1",
        trip_status: "in_progress",
        tracking_status: "stopped",
        is_active: false,
        freshness_status: "inactive",
        is_stale: true,
        updates_count: 2,
        recent_points_count: 0,
        retention_policy: "bounded",
      },
    })
  );
  assert.ok(stoppedHtml.includes("Tracking Stopped"));

  const endedHtml = renderHtml(
    React.createElement(PassengerLiveTrackingCard, {
      tripId: "tr_c1",
      tripStatus: "completed",
      canViewLiveTracking: true,
    })
  );
  assert.ok(endedHtml.includes("Trip Ended"));
  assert.ok(endedHtml.includes("Historical live GPS coordinates have been cleared"));
});

test("Full WebSocket lifecycle merge preserves server authority and strips coordinates on stop/termination", () => {
  const t0 = "2026-11-26T09:00:00Z";
  let state = null;

  state = utils.mergeWebSocketEventIntoTrackingState(state, {
    type: "tracking.snapshot",
    trip_id: "tr_flow",
    trip_status: "in_progress",
    tracking_status: "not_started",
    is_active: false,
    freshness_status: "inactive",
    is_stale: true,
    updates_count: 0,
    location: null,
    event_seq: 1,
  });
  assert.equal(utils.sanitizeLiveLocationForMap(state), null);

  state = utils.mergeWebSocketEventIntoTrackingState(state, {
    type: "tracking.location",
    trip_id: "tr_flow",
    trip_status: "in_progress",
    tracking_status: "active",
    is_active: true,
    freshness_status: "live",
    is_stale: false,
    updates_count: 1,
    location: {
      latitude: 19.0178,
      longitude: 72.8478,
      recorded_at: t0,
      received_at: t0,
    },
    event_seq: 2,
  });
  assert.ok(utils.sanitizeLiveLocationForMap(state));

  // Even if an anomalous terminated packet carries residual location fields, merge clears coordinates
  state = utils.mergeWebSocketEventIntoTrackingState(state, {
    type: "tracking.terminated",
    trip_id: "tr_flow",
    trip_status: "in_progress",
    tracking_status: "stopped",
    is_active: false,
    freshness_status: "inactive",
    is_stale: true,
    updates_count: 1,
    location: {
      latitude: 19.0178,
      longitude: 72.8478,
      recorded_at: t0,
      received_at: t0,
    },
    event_seq: 3,
  });
  assert.equal(state.location, null);
  assert.equal(utils.sanitizeLiveLocationForMap(state), null);
});

test("Frontend failure recovery guards: duplicate watcher cleanup, offline pause, and auth-expired teardown", () => {
  const drvSrc = fs.readFileSync(
    path.join(FRONTEND_ROOT, "src", "components", "driver", "DriverLiveTrackingPanel.tsx"),
    "utf8"
  );
  const wsHookSrc = fs.readFileSync(
    path.join(FRONTEND_ROOT, "src", "utils", "useTripTrackingWebSocket.ts"),
    "utf8"
  );
  const mapSrc = fs.readFileSync(
    path.join(FRONTEND_ROOT, "src", "components", "RealLeafletMap.tsx"),
    "utf8"
  );

  // Driver panel prevents duplicate geolocation watchers and pauses on offline
  assert.ok(drvSrc.includes("if (watchIdRef.current !== null)"));
  assert.ok(drvSrc.includes("optedInWatchRef"));
  assert.ok(drvSrc.includes('window.addEventListener("offline"'));
  assert.ok(drvSrc.includes('window.addEventListener("online"'));

  // WS hook listens for global auth expiry and shuts down reconnect loop
  assert.ok(wsHookSrc.includes('window.addEventListener("rovana:auth-expired"'));
  assert.ok(wsHookSrc.includes("terminalLockRef.current = true"));

  // Map clears live GPS marker on teardown and keys updates on scalar coordinates
  assert.ok(mapSrc.includes("liveGpsMarkerRef.current"));
  assert.ok(mapSrc.includes("[mapReady, liveLat, liveLng, liveSpeedMps]"));

  // Map never renders Live GPS pin for invalid Null Island coordinate
  const nullIslandMap = renderHtml(
    React.createElement(RealLeafletMap, {
      stops: [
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
      ],
      liveLocation: {
        latitude: 0,
        longitude: 0,
        recorded_at: "2026-11-26T09:00:00Z",
        received_at: "2026-11-26T09:00:01Z",
      },
    })
  );
  assert.ok(!nullIslandMap.includes("Live GPS"));
});
