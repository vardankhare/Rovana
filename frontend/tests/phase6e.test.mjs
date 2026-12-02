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
  path.join(os.tmpdir(), "rovana-phase6e-tests-")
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
      PassengerLiveTrackingCard,
      DriverLiveTrackingPanel,
    };
  } finally {
    Module._resolveFilename = origResolve;
  }
}

const loaded = compileAndLoadModules();

test.after(() => {
  fs.rmSync(TEMP_OUT_DIR, { recursive: true, force: true });
});

test("Phase 6E WS state merger updates route_progress across progress, eta, deviation & termination events", () => {
  const { mergeWebSocketEventIntoTrackingState } = loaded.utils;
  const nowIso = new Date().toISOString();

  const state1 = mergeWebSocketEventIntoTrackingState(null, {
    type: "route_progress",
    trip_id: "tr_6e_1",
    trip_status: "in_progress",
    tracking_status: "active",
    is_active: true,
    freshness_status: "live",
    is_stale: false,
    updates_count: 2,
    location: {
      latitude: 19.0178,
      longitude: 72.8478,
      recorded_at: nowIso,
      received_at: nowIso,
    },
    route_progress: {
      total_distance_km: 20.0,
      distance_travelled_km: 8.5,
      remaining_distance_km: 11.5,
      completion_pct: 42.5,
      eta_minutes: 24,
      estimated_arrival_at: nowIso,
      eta_is_live: true,
      eta_source: "live_speed",
      is_stationary: false,
      signal_quality: "good",
      deviation_status: "on_route",
      is_deviated: false,
      distance_from_route_m: 12.0,
      next_stop_name: "Bandra",
      next_stop_distance_km: 4.1,
      next_stop_eta_minutes: 9,
    },
    event_seq: 3,
  });

  assert.equal(state1.route_progress?.completion_pct, 42.5);
  assert.equal(state1.route_progress?.eta_minutes, 24);
  assert.equal(state1.route_progress?.deviation_status, "on_route");

  const stateDev = mergeWebSocketEventIntoTrackingState(state1, {
    type: "route_deviation",
    trip_id: "tr_6e_1",
    trip_status: "in_progress",
    tracking_status: "active",
    is_active: true,
    freshness_status: "live",
    is_stale: false,
    updates_count: 5,
    location: state1.location,
    route_progress: {
      ...state1.route_progress,
      deviation_status: "deviated",
      is_deviated: true,
      distance_from_route_m: 310,
      eta_minutes: 29,
    },
    event_seq: 6,
  });
  assert.equal(stateDev.route_progress?.is_deviated, true);
  assert.equal(stateDev.route_progress?.eta_minutes, 29);

  const terminated = mergeWebSocketEventIntoTrackingState(stateDev, {
    type: "tracking.terminated",
    trip_id: "tr_6e_1",
    trip_status: "completed",
    tracking_status: "stopped",
    is_active: false,
    freshness_status: "inactive",
    is_stale: true,
    updates_count: 5,
    location: null,
    route_progress: null,
    event_seq: 7,
  });
  assert.equal(terminated.location, null);
  assert.equal(terminated.route_progress, null);
});

test("Phase 6E deriveEffectiveRouteProgressDisplay suppresses live ETA on stale/paused signals and formats statuses", () => {
  const { deriveEffectiveRouteProgressDisplay } = loaded.utils;
  const nowIso = new Date().toISOString();

  const liveTracking = {
    trip_id: "tr_6e_2",
    trip_status: "in_progress",
    tracking_status: "active",
    is_active: true,
    freshness_status: "live",
    is_stale: false,
    updates_count: 4,
    recent_points_count: 4,
    retention_policy: "bounded",
    location: {
      latitude: 19.0544,
      longitude: 72.8402,
      recorded_at: nowIso,
      received_at: nowIso,
    },
    route_progress: {
      total_distance_km: 18.0,
      distance_travelled_km: 10.8,
      remaining_distance_km: 7.2,
      completion_pct: 60.0,
      eta_minutes: 15,
      estimated_arrival_at: nowIso,
      eta_is_live: true,
      eta_source: "live_speed",
      is_stationary: false,
      signal_quality: "good",
      deviation_status: "recovered",
      is_deviated: false,
      distance_from_route_m: 18,
      next_stop_name: "Mumbai Airport T2",
      next_stop_distance_km: 7.2,
      next_stop_eta_minutes: 15,
    },
  };

  const liveDisplay = deriveEffectiveRouteProgressDisplay(liveTracking, {
    freshness_status: "live",
    is_stale: false,
  });
  assert.equal(liveDisplay.showLiveEta, true);
  assert.equal(liveDisplay.etaLabel, "~15 min");
  assert.equal(liveDisplay.deviationLabel, "Back On Route");

  const staleDisplay = deriveEffectiveRouteProgressDisplay(liveTracking, {
    freshness_status: "stale",
    is_stale: true,
  });
  assert.equal(staleDisplay.showLiveEta, false);
  assert.equal(staleDisplay.etaMinutes, null);
  assert.equal(staleDisplay.etaLabel, "ETA paused (stale signal)");
  assert.equal(staleDisplay.nextStopEtaLabel, null);
});

test("Phase 6E SSR rendering for PassengerLiveTrackingCard and DriverLiveTrackingPanel covers live progress, deviation & stale safety", () => {
  const { React, renderHtml, PassengerLiveTrackingCard, DriverLiveTrackingPanel } = loaded;
  const recentIso = new Date(Date.now() - 5000).toISOString();
  const staleIso = new Date(Date.now() - 90000).toISOString();

  // 1. Live active route progress + deviation warning
  const devHtml = renderHtml(
    React.createElement(PassengerLiveTrackingCard, {
      tripId: "tr_6e_ui_1",
      tripStatus: "in_progress",
      canViewLiveTracking: true,
      initialTracking: {
        trip_id: "tr_6e_ui_1",
        trip_status: "in_progress",
        tracking_status: "active",
        is_active: true,
        freshness_status: "live",
        is_stale: false,
        updates_count: 6,
        recent_points_count: 6,
        retention_policy: "bounded",
        location: {
          latitude: 19.0301,
          longitude: 72.8580,
          accuracy_m: 12,
          speed_mps: 9,
          recorded_at: recentIso,
          received_at: recentIso,
        },
        route_progress: {
          total_distance_km: 20.0,
          distance_travelled_km: 9.0,
          remaining_distance_km: 11.4,
          completion_pct: 45,
          eta_minutes: 22,
          estimated_arrival_at: recentIso,
          eta_is_live: true,
          eta_source: "live_speed",
          is_stationary: false,
          signal_quality: "good",
          deviation_status: "deviated",
          is_deviated: true,
          distance_from_route_m: 280,
          next_stop_name: "Bandra Hub",
          next_stop_distance_km: 3.4,
          next_stop_eta_minutes: 7,
        },
      },
    })
  );
  assert.match(devHtml, /Route Progress: 45%/);
  assert.match(devHtml, /11\.4 km left/);
  assert.match(devHtml, /~22 min/);
  assert.match(devHtml, /Off Route \(280m\)/);
  assert.match(devHtml, /off the planned corridor/);

  // 2. Stale signal hides numeric live ETA
  const staleHtml = renderHtml(
    React.createElement(PassengerLiveTrackingCard, {
      tripId: "tr_6e_ui_2",
      tripStatus: "in_progress",
      canViewLiveTracking: true,
      initialTracking: {
        trip_id: "tr_6e_ui_2",
        trip_status: "in_progress",
        tracking_status: "active",
        is_active: true,
        freshness_status: "stale",
        is_stale: true,
        updates_count: 3,
        recent_points_count: 3,
        retention_policy: "bounded",
        location: {
          latitude: 19.0178,
          longitude: 72.8478,
          recorded_at: staleIso,
          received_at: staleIso,
        },
        route_progress: {
          total_distance_km: 20.0,
          distance_travelled_km: 8.0,
          remaining_distance_km: 12.0,
          completion_pct: 40,
          eta_minutes: null,
          estimated_arrival_at: null,
          eta_is_live: false,
          eta_source: "stale_suppressed",
          is_stationary: false,
          signal_quality: "good",
          deviation_status: "on_route",
          is_deviated: false,
          distance_from_route_m: 15,
        },
      },
    })
  );
  assert.match(staleHtml, /ETA paused \(stale signal\)/);
  assert.match(staleHtml, /40%/);

  // 3. Completed trip omits coordinates and route progress safely
  const completedHtml = renderHtml(
    React.createElement(PassengerLiveTrackingCard, {
      tripId: "tr_6e_ui_done",
      tripStatus: "completed",
      canViewLiveTracking: true,
      initialTracking: null,
    })
  );
  assert.match(completedHtml, /This trip has ended/);
  assert.doesNotMatch(completedHtml, /Route Progress:/);

  // 4. DriverLiveTrackingPanel renders cleanly without DOM globals crash
  const driverHtml = renderHtml(
    React.createElement(DriverLiveTrackingPanel, {
      tripId: "tr_6e_ui_1",
      tripStatus: "in_progress",
    })
  );
  assert.match(driverHtml, /Live GPS Tracking Control/);
});
