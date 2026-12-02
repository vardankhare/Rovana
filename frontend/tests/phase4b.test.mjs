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
  path.join(os.tmpdir(), "rovana-phase4b-tests-")
);

let currentAuthState = {
  user: {
    id: "usr_p4b_comm",
    full_name: "Priya Kulkarni",
    email: "priya@rovana.local",
    role: "commuter",
  },
  isAuthenticated: true,
  isLoading: false,
  logout: () => {},
};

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
        path.join(FRONTEND_ROOT, "src", "components", "NotificationCenter.tsx"),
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
    `module.exports = { usePathname: () => "/matches" };`
  );

  const authStubPath = path.join(stubDir, "auth-context.js");
  fs.writeFileSync(
    authStubPath,
    `module.exports.useAuth = function useAuth() {
  return globalThis.__ROVANA_PHASE4B_AUTH__;
};`
  );
  globalThis.__ROVANA_PHASE4B_AUTH__ = currentAuthState;

  const origResolve = Module._resolveFilename;
  Module._resolveFilename = function (request, parent, isMain, options) {
    if (request === "next/link") return linkStubPath;
    if (request === "next/navigation") return navStubPath;
    if (request === "@/context/AuthContext") return authStubPath;
    if (request.startsWith("@/")) {
      const compiledTarget = path.join(TEMP_OUT_DIR, "src", request.slice(2));
      return origResolve.call(this, compiledTarget, parent, isMain, options);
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
    const NotificationCenter = req(
      path.join(TEMP_OUT_DIR, "src", "components", "NotificationCenter.js")
    ).default;
    const navMod = req(
      path.join(TEMP_OUT_DIR, "src", "components", "Navigation.js")
    );
    const Navigation = navMod.Navigation || navMod.default;

    return { React, ReactDOMServer, utils, apiMod, NotificationCenter, Navigation };
  } finally {
    Module._resolveFilename = origResolve;
  }
}

const { React, ReactDOMServer, utils, apiMod, NotificationCenter, Navigation } =
  compileAndLoadModules();

test.after(() => {
  fs.rmSync(TEMP_OUT_DIR, { recursive: true, force: true });
});

test("resolveNotificationHref maps allowlisted internal routes and rejects unsafe/admin-restricted targets", () => {
  assert.equal(
    utils.resolveNotificationHref(
      {
        related_entity_type: "match_offer",
        related_entity_id: "mo_123",
        event_key: "match_offer_available",
        category: "match",
      },
      "commuter"
    ),
    "/matches"
  );

  assert.equal(
    utils.resolveNotificationHref(
      {
        related_entity_type: "booking",
        related_entity_id: "bk_abc_1",
        event_key: "booking_confirmed",
        category: "booking",
      },
      "commuter"
    ),
    "/bookings/bk_abc_1"
  );

  assert.equal(
    utils.resolveNotificationHref(
      {
        related_entity_type: "shared_trip",
        related_entity_id: "tr_shared_9",
        event_key: "trip_started",
        category: "trip",
      },
      "commuter"
    ),
    "/shared-trips/tr_shared_9"
  );

  assert.equal(
    utils.resolveNotificationHref(
      {
        related_entity_type: "driver_trip",
        related_entity_id: "tr_drv_4",
        event_key: "driver_new_booking",
        category: "driver_fleet",
      },
      "driver"
    ),
    "/driver/trips/tr_drv_4"
  );

  // Admin review links are strictly gated to admins
  assert.equal(
    utils.resolveNotificationHref(
      {
        related_entity_type: "driver_profile",
        related_entity_id: "drv_1",
        event_key: "admin_driver_review_needed",
        category: "admin_ops",
      },
      "admin"
    ),
    "/admin"
  );
  assert.equal(
    utils.resolveNotificationHref(
      {
        related_entity_type: "driver_profile",
        related_entity_id: "drv_1",
        event_key: "admin_driver_review_needed",
        category: "admin_ops",
      },
      "commuter"
    ),
    null
  );
  assert.equal(
    utils.resolveNotificationHref(
      {
        related_entity_type: "admin_fleet",
        related_entity_id: "veh_2",
        event_key: "admin_vehicle_review_needed",
        category: "admin_ops",
      },
      "driver"
    ),
    null
  );

  // Traversal / injection IDs fall back safely without interpolating raw path segments
  assert.equal(
    utils.resolveNotificationHref(
      {
        related_entity_type: "booking",
        related_entity_id: "../admin/users",
        event_key: "booking_confirmed",
        category: "booking",
      },
      "commuter"
    ),
    "/trips"
  );
  assert.equal(
    utils.resolveNotificationHref(
      {
        related_entity_type: "external_url",
        related_entity_id: "https://evil.example",
        event_key: "custom",
        category: "account",
      },
      "commuter"
    ),
    null
  );
});

test("projectNotificationForSafeDisplay strips accidental PII, plates, and external links", () => {
  const projected = utils.projectNotificationForSafeDisplay(
    {
      id: "ntf_safe_1",
      category: "booking",
      event_key: "booking_confirmed",
      title: "Booking update from test@example.com",
      message:
        "Contact +919820012345 or vehicle MH01AB1234 via https://phish.example/login",
      related_entity_type: "booking",
      related_entity_id: "bk_77",
      metadata: { seat_count: 1 },
      is_read: false,
      created_at: new Date().toISOString(),
    },
    "commuter"
  );

  assert.equal(projected.categoryLabel, "Booking");
  assert.equal(projected.href, "/bookings/bk_77");
  assert.ok(!projected.title.includes("test@example.com"));
  assert.ok(!projected.message.includes("9820012345"));
  assert.ok(!projected.message.includes("MH01AB1234"));
  assert.ok(!projected.message.includes("https://"));
});

test("NotificationCenter SSR renders unauthenticated null, closed badge, open dialog, empty & error states", () => {
  // 1. Unauthenticated -> null
  globalThis.__ROVANA_PHASE4B_AUTH__ = {
    user: null,
    isAuthenticated: false,
    isLoading: false,
    logout: () => {},
  };
  const htmlUnauth = ReactDOMServer.renderToStaticMarkup(
    React.createElement(NotificationCenter, { initialUnreadCount: 4, initialOpen: true })
  );
  assert.equal(htmlUnauth, "");

  // 2. Authenticated closed -> badge shown, dialog absent
  globalThis.__ROVANA_PHASE4B_AUTH__ = {
    user: {
      id: "usr_p1",
      full_name: "Priya Kulkarni",
      email: "priya@rovana.local",
      role: "commuter",
    },
    isAuthenticated: true,
    isLoading: false,
    logout: () => {},
  };
  const htmlClosed = ReactDOMServer.renderToStaticMarkup(
    React.createElement(NotificationCenter, { initialUnreadCount: 3, initialOpen: false })
  );
  assert.ok(htmlClosed.includes('aria-label="Open notifications"'));
  assert.ok(htmlClosed.includes(">3<"));
  assert.ok(!htmlClosed.includes('role="dialog"'));

  // 3. Open drawer with mixed notifications (respects admin role gating for links)
  const htmlOpenCommuter = ReactDOMServer.renderToStaticMarkup(
    React.createElement(NotificationCenter, {
      initialOpen: true,
      initialUnreadCount: 1,
      initialNotifications: [
        {
          id: "ntf_1",
          category: "booking",
          event_key: "booking_confirmed",
          title: "Seat Confirmed",
          message: "Your seat from CSMT to Airport T2 is confirmed.",
          related_entity_type: "booking",
          related_entity_id: "bk_901",
          metadata: {},
          is_read: false,
          created_at: new Date().toISOString(),
        },
        {
          id: "ntf_admin",
          category: "admin_ops",
          event_key: "admin_driver_review_needed",
          title: "Driver Review",
          message: "Review queued driver profile.",
          related_entity_type: "driver_profile",
          related_entity_id: "drv_99",
          metadata: {},
          is_read: true,
          created_at: new Date().toISOString(),
        },
      ],
    })
  );
  assert.ok(htmlOpenCommuter.includes('role="dialog"'));
  assert.ok(htmlOpenCommuter.includes("Mark all read"));
  assert.ok(htmlOpenCommuter.includes('href="/bookings/bk_901"'));
  assert.ok(!htmlOpenCommuter.includes('href="/admin"'));

  // 4. Empty & error states
  const htmlEmptyError = ReactDOMServer.renderToStaticMarkup(
    React.createElement(NotificationCenter, {
      initialOpen: true,
      initialUnreadCount: 0,
      initialNotifications: [],
      initialError: "Network timeout",
    })
  );
  assert.ok(htmlEmptyError.includes('role="alert"'));
  assert.ok(htmlEmptyError.includes("Network timeout"));
  assert.ok(htmlEmptyError.includes("You are all caught up"));
});

test("Navigation shows NotificationCenter triggers only for authenticated users", () => {
  globalThis.__ROVANA_PHASE4B_AUTH__ = {
    user: null,
    isAuthenticated: false,
    isLoading: false,
    logout: () => {},
  };
  const navLoggedOut = ReactDOMServer.renderToStaticMarkup(
    React.createElement(Navigation)
  );
  assert.ok(!navLoggedOut.includes("Open notifications"));

  globalThis.__ROVANA_PHASE4B_AUTH__ = {
    user: {
      id: "usr_p1",
      full_name: "Priya Kulkarni",
      email: "priya@rovana.local",
      role: "commuter",
    },
    isAuthenticated: true,
    isLoading: false,
    logout: () => {},
  };
  const navLoggedIn = ReactDOMServer.renderToStaticMarkup(
    React.createElement(Navigation)
  );
  assert.ok(navLoggedIn.includes('aria-label="Open notifications"'));
});

test("Notifications API client builds authenticated requests, emits refresh events on mutations, and handles 401/403", async () => {
  const origFetch = globalThis.fetch;
  const origWindow = globalThis.window;
  const origLocalStorage = globalThis.localStorage;
  const origCustomEvent = globalThis.CustomEvent;

  const store = new Map([["rovana_token", "jwt-p4b-token"]]);
  const calls = [];
  const dispatched = [];

  globalThis.localStorage = {
    getItem: (k) => store.get(k) ?? null,
    setItem: (k, v) => store.set(k, v),
    removeItem: (k) => store.delete(k),
  };
  globalThis.CustomEvent = class CustomEventMock {
    constructor(type) {
      this.type = type;
    }
  };
  globalThis.window = {
    dispatchEvent: (ev) => dispatched.push(ev.type),
  };

  globalThis.fetch = async (url, init = {}) => {
    calls.push({ url, init });
    if (String(url).includes("/notifications/ntf_forbidden")) {
      return {
        ok: false,
        status: 403,
        json: async () => ({ detail: "Forbidden notification" }),
      };
    }
    if (String(url).includes("/notifications/unread-count") && store.get("rovana_token") === "expired") {
      return {
        ok: false,
        status: 401,
        json: async () => ({ detail: "Token expired" }),
      };
    }
    return {
      ok: true,
      status: 200,
      json: async () => ({ items: [], total: 0, unread_count: 2, limit: 15, offset: 0 }),
    };
  };

  try {
    await apiMod.api.listNotifications({ is_read: false, category: "booking", limit: 15, offset: 0 });
    assert.ok(calls[0].url.endsWith("/notifications?is_read=false&category=booking&limit=15&offset=0"));
    assert.equal(calls[0].init.headers.Authorization, "Bearer jwt-p4b-token");

    await apiMod.api.markNotificationRead("ntf_99");
    assert.ok(calls[1].url.endsWith("/notifications/ntf_99/read"));
    assert.equal(calls[1].init.method, "POST");
    // Notification endpoints do not emit redundant self-refresh loops
    assert.equal(dispatched.length, 0);

    // Non-notification mutations dispatch instant refresh event
    await apiMod.api.cancelNormalizedBooking("bk_1", { reason: "Plan changed" });
    assert.equal(dispatched[0], "rovana:notifications-refresh");

    // 403 preserves auth token
    await assert.rejects(
      () => apiMod.api.deleteNotification("ntf_forbidden"),
      (err) => err.status === 403
    );
    assert.equal(store.get("rovana_token"), "jwt-p4b-token");

    // 401 clears stored token and emits rovana:auth-expired
    store.set("rovana_token", "expired");
    await assert.rejects(
      () => apiMod.api.getUnreadNotificationCount(),
      (err) => err.status === 401
    );
    assert.equal(store.get("rovana_token"), undefined);
    assert.ok(dispatched.includes("rovana:auth-expired"));
  } finally {
    globalThis.fetch = origFetch;
    globalThis.window = origWindow;
    globalThis.localStorage = origLocalStorage;
    globalThis.CustomEvent = origCustomEvent;
  }
});
