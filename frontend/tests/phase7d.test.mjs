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
  path.join(os.tmpdir(), "rovana-phase7d-tests-")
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
        path.join(FRONTEND_ROOT, "src", "utils", "siteEnhancements.ts"),
        path.join(FRONTEND_ROOT, "src", "components", "CopyButton.tsx"),
        path.join(FRONTEND_ROOT, "src", "components", "SiteExperienceChrome.tsx"),
        path.join(FRONTEND_ROOT, "src", "components", "Footer.tsx"),
        path.join(FRONTEND_ROOT, "src", "components", "Header.tsx"),
        path.join(FRONTEND_ROOT, "src", "app", "how-it-works", "page.tsx"),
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
    `module.exports = {
  usePathname: () => "/how-it-works",
  useRouter: () => ({ push: () => {} }),
};`
  );

  const authStubPath = path.join(stubDir, "auth-stub.js");
  fs.writeFileSync(
    authStubPath,
    `let current = { user: null, isAuthenticated: false, isLoading: false, logout: () => {}, login: () => {} };
module.exports.__setAuthState = (next) => { current = { ...current, ...next }; };
module.exports.useAuth = () => current;`
  );

  const apiStubPath = path.join(stubDir, "api-stub.js");
  fs.writeFileSync(
    apiStubPath,
    `module.exports.api = {
  getLocations: async () => [],
  listNormalizedBookings: async () => [],
  listNormalizedRideRequests: async () => [],
};`
  );

  const origResolve = Module._resolveFilename;
  Module._resolveFilename = function (request, parent, isMain, options) {
    if (request === "next/link") return linkStubPath;
    if (request === "next/navigation") return navStubPath;
    if (request === "@/context/AuthContext") return authStubPath;
    if (request === "@/services/api") return apiStubPath;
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
    return {
      React,
      ReactDOMServer,
      authStub: req(authStubPath),
      utils: req(path.join(TEMP_OUT_DIR, "src", "utils", "siteEnhancements.js")),
      CopyButton: req(path.join(TEMP_OUT_DIR, "src", "components", "CopyButton.js")).CopyButton,
      Chrome: req(path.join(TEMP_OUT_DIR, "src", "components", "SiteExperienceChrome.js")).SiteExperienceChrome,
      Footer: req(path.join(TEMP_OUT_DIR, "src", "components", "Footer.js")).Footer,
      HowItWorks: req(path.join(TEMP_OUT_DIR, "src", "app", "how-it-works", "page.js")).default,
    };
  } finally {
    Module._resolveFilename = origResolve;
  }
}

const loaded = compileAndLoadModules();

test.after(() => {
  fs.rmSync(TEMP_OUT_DIR, { recursive: true, force: true });
});

test("theme, cookie consent, scroll, and FAQ query helpers behave safely", () => {
  const {
    parseStoredTheme,
    parseCookieConsent,
    computeScrollProgressPct,
    shouldShowScrollToTop,
    parseFaqIndexFromSearch,
  } = loaded.utils;

  assert.equal(parseStoredTheme("dark"), "dark");
  assert.equal(parseStoredTheme("light"), "light");
  assert.equal(parseStoredTheme("invalid"), "light");

  assert.equal(parseCookieConsent(null), null);
  assert.equal(parseCookieConsent("{bad-json"), null);
  assert.deepEqual(
    parseCookieConsent(
      JSON.stringify({ preferences: true, analytics_utm: false, updated_at: "2026-11-27" })
    ),
    {
      essential: true,
      preferences: true,
      analytics_utm: false,
      updated_at: "2026-11-27",
    }
  );

  assert.equal(computeScrollProgressPct(0, 2000, 1000), 0);
  assert.equal(computeScrollProgressPct(500, 2000, 1000), 50);
  assert.equal(computeScrollProgressPct(1500, 2000, 1000), 100);
  assert.equal(computeScrollProgressPct(100, 800, 1000), 0);

  assert.equal(shouldShowScrollToTop(100), false);
  assert.equal(shouldShowScrollToTop(400), true);

  assert.equal(parseFaqIndexFromSearch("?faq=2"), 2);
  assert.equal(parseFaqIndexFromSearch("?faq=99"), null);
  assert.equal(parseFaqIndexFromSearch("?faq=-1"), null);
});

test("UTM attribution respects consent and preserves first-touch + last-touch context", () => {
  const { extractUtmParamsFromSearch, mergeUtmAttribution } = loaded.utils;

  const utm1 = extractUtmParamsFromSearch(
    "?utm_source=linkedin&utm_medium=social&utm_campaign=launch26"
  );
  assert.deepEqual(utm1, {
    utm_source: "linkedin",
    utm_medium: "social",
    utm_campaign: "launch26",
  });

  // Blocked when consent is not granted
  assert.equal(
    mergeUtmAttribution(null, utm1, "/book", false, "2026-11-27T10:00:00Z"),
    null
  );

  const first = mergeUtmAttribution(
    null,
    utm1,
    "/book",
    true,
    "2026-11-27T10:00:00Z"
  );
  assert.equal(first.first_touch.utm_source, "linkedin");
  assert.equal(first.last_touch.utm_source, "linkedin");

  const utm2 = extractUtmParamsFromSearch("?utm_source=newsletter&utm_campaign=nov");
  const updated = mergeUtmAttribution(
    JSON.stringify(first),
    utm2,
    "/matches",
    true,
    "2026-11-27T11:00:00Z"
  );
  assert.equal(updated.first_touch.utm_source, "linkedin");
  assert.equal(updated.first_touch.path, "/book");
  assert.equal(updated.last_touch.utm_source, "newsletter");
  assert.equal(updated.last_touch.path, "/matches");
});

test("searchSiteCatalog searches pages, FAQs, hubs, and rides while role-gating admin routes", () => {
  const { searchSiteCatalog } = loaded.utils;

  const commuterAdminSearch = searchSiteCatalog({
    query: "admin",
    role: "commuter",
  });
  assert.equal(
    commuterAdminSearch.some((item) => item.href === "/admin"),
    false,
    "Non-admin users must not see /admin navigation entry in search"
  );

  const realAdminSearch = searchSiteCatalog({
    query: "admin analytics",
    role: "admin",
  });
  assert.equal(
    realAdminSearch.some((item) => item.href === "/admin"),
    true
  );

  const hubAndFaqSearch = searchSiteCatalog({
    query: "bkc",
    role: "commuter",
    hubs: [
      {
        id: "bkc",
        name: "Bandra Kurla Complex (BKC)",
        category: "Business District",
        lat: 19.0653,
        lng: 72.8682,
        address: "BKC, Mumbai",
      },
    ],
    bookings: [
      {
        id: "bk_test_99",
        trip_id: "tr_test_1",
        ride_request_id: "req_1",
        seats_allocated: 1,
        solo_fare_inr: 400,
        pooled_fare_inr: 220,
        savings_amount_inr: 180,
        savings_pct: 45,
        status: "confirmed",
        created_at: "2026-11-27T09:00:00Z",
        updated_at: "2026-11-27T09:00:00Z",
        stops: [],
        trip: {
          id: "tr_test_1",
          status: "upcoming",
          scheduled_departure_at: "2026-11-27T10:00:00Z",
          origin_name: "BKC",
          destination_name: "CSMT",
          seat_capacity: 3,
          seats_booked: 1,
          available_seats: 2,
          driver: { display_name: "Driver A", rating: 4.9, total_trips: 12 },
          vehicle: {
            make_model: "Tata Nexon EV",
            category: "EV",
            fuel_type: "EV",
            wheelchair_accessible: false,
          },
        },
      },
    ],
  });
  assert.ok(hubAndFaqSearch.some((r) => r.category === "Corridor Hub"));
  assert.ok(hubAndFaqSearch.some((r) => r.href === "/bookings/bk_test_99"));

  const privacyFaqSearch = searchSiteCatalog({
    query: "privacy",
    role: "commuter",
  });
  assert.ok(privacyFaqSearch.some((r) => r.category === "FAQ" && r.href.includes("/how-it-works?faq=")));
});

test("SiteExperienceChrome, CopyButton, Footer, and HowItWorks SSR render accessible UI cleanly", () => {
  const { React, ReactDOMServer, authStub, CopyButton, Chrome, Footer, HowItWorks } =
    loaded;

  authStub.__setAuthState({ user: null, isAuthenticated: false });

  const copyHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(CopyButton, { value: "bk_12345", label: "Copy ID" })
  );
  assert.ok(copyHtml.includes("Copy ID"));

  const chromeHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(
      Chrome,
      { previewCookieBanner: true, previewSearchOpen: true },
      React.createElement("div", null, "Page Child")
    )
  );
  assert.ok(chromeHtml.includes("Open full-site search"));
  assert.ok(chromeHtml.includes("Switch to dark mode"));
  assert.ok(chromeHtml.includes("Open help and contact options"));
  assert.ok(chromeHtml.includes("Privacy &amp; Cookie Preferences"));
  assert.ok(chromeHtml.includes("Accept All"));
  assert.ok(chromeHtml.includes("Reject Non-Essential"));
  assert.ok(chromeHtml.includes("Search Rovana website"));

  const footerHtml = ReactDOMServer.renderToStaticMarkup(React.createElement(Footer));
  assert.ok(footerHtml.includes("Last updated: November 27, 2026"));
  assert.ok(footerHtml.includes("Cookie Preferences"));

  const faqHtml = ReactDOMServer.renderToStaticMarkup(React.createElement(HowItWorks));
  assert.ok(faqHtml.includes('aria-expanded="true"'));
  assert.ok(faqHtml.includes('aria-controls="faq-panel-0"'));
  assert.ok(faqHtml.includes("Last updated:"));
});

test("layout.tsx and globals.css declare skip-to-content, dark theme, focus-visible, and print rules", () => {
  const layoutSrc = fs.readFileSync(
    path.join(FRONTEND_ROOT, "src", "app", "layout.tsx"),
    "utf8"
  );
  const cssSrc = fs.readFileSync(
    path.join(FRONTEND_ROOT, "src", "app", "globals.css"),
    "utf8"
  );

  assert.ok(layoutSrc.includes('href="#main-content"'));
  assert.ok(layoutSrc.includes('id="main-content"'));
  assert.ok(layoutSrc.includes("SiteExperienceChrome"));

  assert.ok(cssSrc.includes(".skip-to-content"));
  assert.ok(cssSrc.includes('[data-theme="dark"]'));
  assert.ok(cssSrc.includes(":focus-visible"));
  assert.ok(cssSrc.includes("@media print"));
});
