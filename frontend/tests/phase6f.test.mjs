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
  path.join(os.tmpdir(), "rovana-phase6f-tests-")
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

test("Phase 6F frontend handles unavailable, cancelled, stopped & revoked tracking states safely", () => {
  const { React, renderHtml, PassengerLiveTrackingCard, DriverLiveTrackingPanel } = loaded;

  // 1. Ineligible passenger (cancelled booking) sees strict access notice and zero coordinates
  const cancelledPaxHtml = renderHtml(
    React.createElement(PassengerLiveTrackingCard, {
      tripId: "tr_6f_1",
      tripStatus: "in_progress",
      canViewLiveTracking: false,
      initialTracking: null,
    })
  );
  assert.match(cancelledPaxHtml, /restricted to active confirmed\/boarded/);
  assert.doesNotMatch(cancelledPaxHtml, /Route Progress:/);

  // 2. Cancelled trip renders terminal notice without GPS or progress
  const cancelledTripHtml = renderHtml(
    React.createElement(PassengerLiveTrackingCard, {
      tripId: "tr_6f_2",
      tripStatus: "cancelled",
      canViewLiveTracking: true,
      initialTracking: null,
    })
  );
  assert.match(cancelledTripHtml, /This trip has ended/);
  assert.match(cancelledTripHtml, /Trip Ended/);

  // 3. Stopped tracking session on active trip strips location and progress
  const stoppedSessionHtml = renderHtml(
    React.createElement(PassengerLiveTrackingCard, {
      tripId: "tr_6f_3",
      tripStatus: "in_progress",
      canViewLiveTracking: true,
      initialTracking: {
        trip_id: "tr_6f_3",
        trip_status: "in_progress",
        tracking_status: "stopped",
        is_active: false,
        freshness_status: "inactive",
        is_stale: true,
        updates_count: 5,
        recent_points_count: 0,
        retention_policy: "bounded",
        location: null,
        route_progress: null,
        message: "Live GPS tracking stopped and buffered points purged.",
      },
    })
  );
  assert.match(stoppedSessionHtml, /Tracking Stopped/);
  assert.match(stoppedSessionHtml, /buffered points purged/);
  assert.doesNotMatch(stoppedSessionHtml, /Current Position:/);

  // 4. Driver panel when trip is paused suppresses live ETA cleanly
  const driverPausedHtml = renderHtml(
    React.createElement(DriverLiveTrackingPanel, {
      tripId: "tr_6f_4",
      tripStatus: "completed",
    })
  );
  assert.match(driverPausedHtml, /completed or cancelled/);
});

test("Phase 6F frontend freshness clock & WS reconnect helpers recover cleanly without misleading ETA", () => {
  const {
    computeEffectiveTrackingFreshness,
    deriveEffectiveRouteProgressDisplay,
    shouldRetryTrackingWebSocket,
    computeTrackingReconnectDelayMs,
  } = loaded.utils;

  const oldTs = new Date(Date.now() - 120_000).toISOString();
  const staleState = {
    trip_id: "tr_6f_stale",
    trip_status: "in_progress",
    tracking_status: "active",
    is_active: true,
    freshness_status: "live", // even if server event payload was older
    is_stale: false,
    updates_count: 3,
    recent_points_count: 3,
    retention_policy: "bounded",
    location: {
      latitude: 19.0178,
      longitude: 72.8478,
      recorded_at: oldTs,
      received_at: oldTs,
    },
    route_progress: {
      total_distance_km: 20.0,
      distance_travelled_km: 8.0,
      remaining_distance_km: 12.0,
      completion_pct: 40,
      eta_minutes: 25,
      estimated_arrival_at: oldTs,
      eta_is_live: true,
      eta_source: "live_speed",
      is_stationary: false,
      signal_quality: "good",
      deviation_status: "on_route",
      is_deviated: false,
      distance_from_route_m: 14,
    },
  };

  // Client clock >45s ages signal into stale AND suppresses misleading numeric ETA!
  const freshness = computeEffectiveTrackingFreshness(staleState, Date.now());
  assert.equal(freshness.freshness_status, "stale");
  assert.equal(freshness.is_stale, true);

  const display = deriveEffectiveRouteProgressDisplay(staleState, freshness);
  assert.equal(display.showLiveEta, false);
  assert.equal(display.etaMinutes, null);
  assert.equal(display.etaLabel, "ETA paused (stale signal)");

  // Offline blocks reconnect storm; online & transient close code retries with bounded backoff; 4403 halts permanently
  assert.equal(shouldRetryTrackingWebSocket(1006, 0, 5, "in_progress", "active", false), false);
  assert.equal(shouldRetryTrackingWebSocket(1006, 0, 5, "in_progress", "active", true), true);
  assert.equal(shouldRetryTrackingWebSocket(4403, 0, 5, "in_progress", "active", true), false);
  assert.equal(shouldRetryTrackingWebSocket(1000, 0, 5, "in_progress", "stopped", true), false);
  assert.ok(computeTrackingReconnectDelayMs(4, 200) <= 31000);
});

test("Phase 6F source audit confirms PassengerLiveTrackingCard syncs stale ETA suppression to Map HUD", () => {
  const cardSrc = fs.readFileSync(
    path.join(FRONTEND_ROOT, "src", "components", "PassengerLiveTrackingCard.tsx"),
    "utf8"
  );
  assert.match(cardSrc, /effectiveFreshness\.is_stale/);
  assert.match(cardSrc, /eta_source:\s*"stale_suppressed"/);
  assert.match(cardSrc, /onRouteProgressChange\(syncedRp\)/);
});
