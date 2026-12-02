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
  path.join(os.tmpdir(), "rovana-phase5b-tests-")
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
    const apiMod = req(path.join(TEMP_OUT_DIR, "src", "services", "api.js"));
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
  PassengerLiveTrackingCard,
  DriverLiveTrackingPanel,
} = compileAndLoadModules();

test.after(() => {
  fs.rmSync(TEMP_OUT_DIR, { recursive: true, force: true });
});

test("WebSocket URL builder avoids query-string token leakage and converts http/https cleanly", () => {
  const wsUrl = utils.buildTripTrackingWebSocketUrl(
    "http://127.0.0.1:8000/api/v1/",
    "trip/abc 1"
  );
  assert.equal(
    wsUrl,
    "ws://127.0.0.1:8000/api/v1/trips/trip%2Fabc%201/tracking/ws"
  );
  assert.ok(!wsUrl.includes("?"));
  assert.ok(!wsUrl.includes("token"));

  const wssUrl = utils.buildTripTrackingWebSocketUrl(
    "https://api.rovana.example/api/v1",
    "tr_99"
  );
  assert.equal(wssUrl, "wss://api.rovana.example/api/v1/trips/tr_99/tracking/ws");
  assert.ok(apiMod.getTrackingWebSocketUrl("tr_99").endsWith("/trips/tr_99/tracking/ws"));
});

test("WebSocket gating, bounded reconnection backoff, and authorization termination behave safely", () => {
  // Permitted strictly for in-progress non-stopped trip with auth token & visible tab
  assert.equal(
    utils.isTrackingWebSocketPermitted("in_progress", "active", true, true, true),
    true
  );
  assert.equal(
    utils.isTrackingWebSocketPermitted("in_progress", "not_started", true, true, true),
    true
  );
  assert.equal(
    utils.isTrackingWebSocketPermitted("in_progress", "stopped", true, true, true),
    false
  );
  assert.equal(
    utils.isTrackingWebSocketPermitted("completed", "stopped", true, true, true),
    false
  );
  assert.equal(
    utils.isTrackingWebSocketPermitted("in_progress", "active", false, true, true),
    false
  );
  assert.equal(
    utils.isTrackingWebSocketPermitted("in_progress", "active", true, false, true),
    false
  );
  assert.equal(
    utils.isTrackingWebSocketPermitted("in_progress", "active", true, true, false),
    false
  );

  // Unexpected network drops (1006) retry with bounded exponential backoff
  assert.equal(
    utils.shouldRetryTrackingWebSocket(1006, 0, 5, "in_progress", "active", true),
    true
  );
  assert.equal(
    utils.shouldRetryTrackingWebSocket(1006, 4, 5, "in_progress", "active", true),
    true
  );
  assert.equal(
    utils.shouldRetryTrackingWebSocket(1006, 5, 5, "in_progress", "active", true),
    false
  );

  // Never reconnect after normal termination, invalid state, rate limit, or auth revocation
  for (const terminalCode of [1000, 4401, 4403, 4404, 4409, 4429]) {
    assert.equal(
      utils.shouldRetryTrackingWebSocket(
        terminalCode,
        0,
        5,
        "in_progress",
        "active",
        true
      ),
      false,
      `Expected no reconnect for close code ${terminalCode}`
    );
  }
  assert.equal(
    utils.shouldRetryTrackingWebSocket(1006, 0, 5, "completed", "stopped", true),
    false
  );
  assert.equal(
    utils.shouldRetryTrackingWebSocket(1006, 0, 5, "in_progress", "active", false),
    false
  );

  assert.equal(utils.computeTrackingReconnectDelayMs(0, 0), 1500);
  assert.equal(utils.computeTrackingReconnectDelayMs(1, 0), 3000);
  assert.equal(utils.computeTrackingReconnectDelayMs(2, 250), 6250);
  assert.equal(utils.computeTrackingReconnectDelayMs(10, 5000), 31000);
});

test("Client freshness check never keeps aged GPS coordinates labelled live", () => {
  const baseMs = Date.parse("2026-12-01T04:00:00Z");
  const state = {
    trip_id: "tr_1",
    trip_status: "in_progress",
    tracking_status: "active",
    is_active: true,
    freshness_status: "live",
    is_stale: false,
    updates_count: 4,
    recent_points_count: 4,
    retention_policy: "bounded",
    location: {
      latitude: 19.0178,
      longitude: 72.8478,
      recorded_at: "2026-12-01T04:00:00Z",
      received_at: "2026-12-01T04:00:01Z",
    },
  };

  // Fresh at +10s
  const fresh = utils.computeEffectiveTrackingFreshness(state, baseMs + 10_000);
  assert.equal(fresh.freshness_status, "live");
  assert.equal(fresh.is_stale, false);
  assert.equal(fresh.age_seconds, 10);

  // Stale once > 45s passes without newer GPS frame
  const stale = utils.computeEffectiveTrackingFreshness(state, baseMs + 60_000);
  assert.equal(stale.freshness_status, "stale");
  assert.equal(stale.is_stale, true);
  assert.equal(stale.age_seconds, 60);

  // Merge WS termination clears coordinates cleanly
  const mergedTerm = utils.mergeWebSocketEventIntoTrackingState(state, {
    type: "tracking.terminated",
    trip_id: "tr_1",
    trip_status: "completed",
    tracking_status: "stopped",
    is_active: false,
    freshness_status: "inactive",
    is_stale: true,
    updates_count: 4,
    location: null,
    message: "Trip completed",
    event_seq: 5,
  });
  assert.equal(mergedTerm.tracking_status, "stopped");
  assert.equal(mergedTerm.location, null);
});

test("PassengerLiveTrackingCard & DriverLiveTrackingPanel render WebSocket states cleanly without polling", () => {
  const passengerSrc = fs.readFileSync(
    path.join(FRONTEND_ROOT, "src", "components", "PassengerLiveTrackingCard.tsx"),
    "utf8"
  );
  assert.ok(
    !passengerSrc.includes("POLL_INTERVAL_MS"),
    "PassengerLiveTrackingCard should replace 8s polling with WebSocket push"
  );
  assert.ok(passengerSrc.includes("useTripTrackingWebSocket"));

  const nowIso = new Date().toISOString();
  const paxHtml = renderHtml(
    React.createElement(PassengerLiveTrackingCard, {
      tripId: "tr_ws_1",
      tripStatus: "in_progress",
      canViewLiveTracking: true,
      initialTracking: {
        trip_id: "tr_ws_1",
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
          recorded_at: nowIso,
          received_at: nowIso,
        },
      },
    })
  );
  assert.ok(paxHtml.includes("Live Signal"));
  assert.ok(paxHtml.includes("19.0178, 72.8478"));

  const drvHtml = renderHtml(
    React.createElement(DriverLiveTrackingPanel, {
      tripId: "tr_ws_1",
      tripStatus: "in_progress",
    })
  );
  assert.ok(drvHtml.includes("Live GPS Tracking Control"));
  assert.ok(drvHtml.includes("Start Live GPS"));
});
