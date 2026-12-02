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
  path.join(os.tmpdir(), "rovana-phase5d-tests-")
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
        path.join(FRONTEND_ROOT, "src", "components", "admin", "AdminTrackingHealthPanel.tsx"),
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
    const AdminTrackingHealthPanel = req(
      path.join(TEMP_OUT_DIR, "src", "components", "admin", "AdminTrackingHealthPanel.js")
    ).AdminTrackingHealthPanel;

    return {
      React,
      renderHtml: ReactDOMServer.renderToStaticMarkup,
      utils,
      apiMod,
      AdminTrackingHealthPanel,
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
  AdminTrackingHealthPanel,
} = compileAndLoadModules();

test.after(() => {
  fs.rmSync(TEMP_OUT_DIR, { recursive: true, force: true });
});

test("classifyTrackingError & getTrackingHealthBadgeConfig classify all failure modes safely", () => {
  assert.equal(utils.classifyTrackingError({ geoErrorCode: 1 }).category, "gps_permission_failure");
  assert.equal(utils.classifyTrackingError({ geoErrorCode: 3 }).category, "gps_timeout");
  assert.equal(utils.classifyTrackingError({ status: 401 }).category, "auth_failure");
  assert.equal(utils.classifyTrackingError({ status: 403 }).category, "authorization_failure");
  assert.equal(utils.classifyTrackingError({ status: 429 }).category, "rate_limited");
  assert.equal(
    utils.classifyTrackingError({ status: 422, message: "GPS speed_mps must be finite" }).category,
    "invalid_speed"
  );
  assert.equal(
    utils.classifyTrackingError({ status: 422, message: "GPS accuracy_m must be finite" }).category,
    "invalid_accuracy"
  );
  assert.equal(
    utils.classifyTrackingError({ status: 422, message: "GPS heading_deg must be finite" }).category,
    "invalid_heading"
  );
  assert.equal(
    utils.classifyTrackingError({ status: 400, message: "implausible coordinate jump" }).category,
    "gps_jump_rejected"
  );
  assert.equal(
    utils.classifyTrackingError({ status: 400, message: "Duplicate location timestamp" }).category,
    "duplicate_update"
  );
  assert.equal(
    utils.classifyTrackingError({ status: 409 }).category,
    "lifecycle_rejected"
  );

  assert.equal(utils.getTrackingHealthBadgeConfig("healthy", false).label, "Healthy");
  assert.equal(utils.getTrackingHealthBadgeConfig("warning", false).label, "Warning");
  assert.equal(utils.getTrackingHealthBadgeConfig("degraded", false).label, "Degraded");
  assert.equal(utils.getTrackingHealthBadgeConfig(null, true).label, "Unavailable");
});

test("AdminTrackingHealthPanel SSR covers loading, error/unauthorized, empty, healthy, warning, and degraded states", () => {
  const loadingHtml = renderHtml(
    React.createElement(AdminTrackingHealthPanel, { initialLoading: true })
  );
  assert.ok(loadingHtml.includes("Tracking Health Loading"));

  const unauthHtml = renderHtml(
    React.createElement(AdminTrackingHealthPanel, {
      initialError: "Administrative privileges required to access this resource.",
    })
  );
  assert.ok(unauthHtml.includes("Tracking Health Unavailable"));
  assert.ok(unauthHtml.includes("Unavailable"));
  assert.ok(unauthHtml.includes("Retry Health Check"));
  assert.ok(!unauthHtml.includes("Healthy"));

  const emptyHealthyHtml = renderHtml(
    React.createElement(AdminTrackingHealthPanel, {
      initialHealth: {
        overall_status: "healthy",
        generated_at: new Date().toISOString(),
        freshness_threshold_seconds: 45,
        in_progress_trips_count: 0,
        active_sessions_count: 0,
        paused_sessions_count: 0,
        not_started_sessions_count: 0,
        stopped_sessions_total: 4,
        live_sessions_count: 0,
        stale_sessions_count: 0,
        awaiting_gps_sessions_count: 0,
        total_active_ws_connections: 0,
        active_ws_trip_channels: 0,
        sessions_with_subscribers_count: 0,
        sessions_without_subscribers_count: 0,
        recent_gps_rejections_count: 0,
        recent_ws_rejections_count: 0,
        recent_ws_broadcast_failures_count: 0,
        recent_cleanup_failures_count: 0,
        gps_rejection_reasons: [],
        ws_rejection_reasons: [],
        active_session_channels: [],
        recent_events: [],
        event_buffer_size: 0,
        event_buffer_capacity: 120,
        single_process_note: "Single FastAPI process metrics.",
      },
    })
  );
  assert.ok(emptyHealthyHtml.includes("Healthy"));
  assert.ok(emptyHealthyHtml.includes("No trips are currently in progress"));
  assert.ok(emptyHealthyHtml.includes("No recent GPS ingestion rejections recorded"));

  const degradedHtml = renderHtml(
    React.createElement(AdminTrackingHealthPanel, {
      initialHealth: {
        overall_status: "degraded",
        generated_at: "2026-11-26T08:00:00Z",
        freshness_threshold_seconds: 45,
        in_progress_trips_count: 2,
        active_sessions_count: 2,
        paused_sessions_count: 0,
        not_started_sessions_count: 0,
        stopped_sessions_total: 1,
        live_sessions_count: 1,
        stale_sessions_count: 1,
        awaiting_gps_sessions_count: 0,
        total_active_ws_connections: 3,
        active_ws_trip_channels: 2,
        sessions_with_subscribers_count: 2,
        sessions_without_subscribers_count: 0,
        recent_gps_rejections_count: 2,
        recent_ws_rejections_count: 1,
        recent_ws_broadcast_failures_count: 0,
        recent_cleanup_failures_count: 1,
        gps_rejection_reasons: [{ reason_code: "invalid_speed", count: 2 }],
        ws_rejection_reasons: [{ reason_code: "auth_failure", count: 1 }],
        active_session_channels: [
          {
            trip_id: "trip...aa1122",
            trip_status: "in_progress",
            tracking_status: "active",
            freshness_status: "stale",
            age_seconds: 80,
            subscriber_count: 2,
            updates_count: 5,
          },
        ],
        recent_events: [
          {
            event_name: "tracking_cleanup_failed",
            category: "cleanup",
            severity: "error",
            reason_code: "cleanup_failure",
            trip_ref: "trip...aa1122",
            participant_role: "system",
            detail_summary: "Cleanup error simulated.",
            occurred_at: "2026-11-26T08:00:00Z",
          },
        ],
        event_buffer_size: 1,
        event_buffer_capacity: 120,
        single_process_note: "Single FastAPI process metrics.",
      },
    })
  );
  assert.ok(degradedHtml.includes("Degraded"));
  assert.ok(degradedHtml.includes("Cleanup warnings detected"));
  assert.ok(degradedHtml.includes("invalid_speed"));
  assert.ok(degradedHtml.includes("auth_failure"));
  assert.ok(degradedHtml.includes("trip...aa1122"));
  assert.ok(degradedHtml.includes("Snapshot Stale"));
});

test("Admin API client invokes GET /admin/tracking/health safely and admin page mounts tab", async () => {
  const origFetch = globalThis.fetch;
  const origLS = globalThis.localStorage;
  const origWindow = globalThis.window;
  const store = new Map([["rovana_token", "adm-5d-token"]]);
  const calls = [];

  globalThis.window = globalThis;
  globalThis.localStorage = {
    getItem: (k) => store.get(k) ?? null,
    setItem: (k, v) => store.set(k, v),
    removeItem: (k) => store.delete(k),
  };
  globalThis.fetch = async (url, init = {}) => {
    calls.push({ url: String(url), init });
    return {
      ok: true,
      status: 200,
      json: async () => ({
        overall_status: "healthy",
        generated_at: new Date().toISOString(),
        freshness_threshold_seconds: 45,
        in_progress_trips_count: 0,
        active_sessions_count: 0,
        paused_sessions_count: 0,
        not_started_sessions_count: 0,
        stopped_sessions_total: 0,
        live_sessions_count: 0,
        stale_sessions_count: 0,
        awaiting_gps_sessions_count: 0,
        total_active_ws_connections: 0,
        active_ws_trip_channels: 0,
        sessions_with_subscribers_count: 0,
        sessions_without_subscribers_count: 0,
        recent_gps_rejections_count: 0,
        recent_ws_rejections_count: 0,
        recent_ws_broadcast_failures_count: 0,
        recent_cleanup_failures_count: 0,
        gps_rejection_reasons: [],
        ws_rejection_reasons: [],
        active_session_channels: [],
        recent_events: [],
        event_buffer_size: 0,
        event_buffer_capacity: 120,
        single_process_note: "Single process.",
      }),
    };
  };

  try {
    const res = await apiMod.api.adminGetTrackingHealth();
    assert.equal(res.overall_status, "healthy");
    assert.ok(calls[0].url.endsWith("/admin/tracking/health"));
    assert.equal(calls[0].init.headers.Authorization, "Bearer adm-5d-token");

    const adminPageSrc = fs.readFileSync(
      path.join(FRONTEND_ROOT, "src", "app", "admin", "page.tsx"),
      "utf8"
    );
    assert.ok(adminPageSrc.includes("AdminTrackingHealthPanel"));
    assert.ok(adminPageSrc.includes("Tracking Health"));
  } finally {
    globalThis.fetch = origFetch;
    globalThis.localStorage = origLS;
    if (origWindow === undefined) {
      delete globalThis.window;
    } else {
      globalThis.window = origWindow;
    }
  }
});
