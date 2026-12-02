import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import os from "node:os";
import vm from "node:vm";
import { execFileSync } from "node:child_process";
import { createRequire } from "node:module";
import Module from "node:module";

const FRONTEND_ROOT = path.resolve(import.meta.dirname, "..");
const REPO_ROOT = path.resolve(FRONTEND_ROOT, "..");
const TEMP_OUT_DIR = fs.mkdtempSync(
  path.join(os.tmpdir(), "rovana-phase6b-tests-")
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
        path.join(FRONTEND_ROOT, "src", "app", "manifest.ts"),
        path.join(FRONTEND_ROOT, "src", "utils", "pwaUtils.ts"),
        path.join(FRONTEND_ROOT, "src", "components", "PwaShellControls.tsx"),
        path.join(FRONTEND_ROOT, "src", "app", "~offline", "page.tsx"),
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
      const target = path.join(TEMP_OUT_DIR, "src", request.slice(2));
      return origResolve.call(this, target, parent, isMain, options);
    }
    try {
      return origResolve.call(this, request, parent, isMain, options);
    } catch {
      return req.resolve(request);
    }
  };

  try {
    const manifestMod = req(path.join(TEMP_OUT_DIR, "src", "app", "manifest.js"));
    const pwaUtilsMod = req(path.join(TEMP_OUT_DIR, "src", "utils", "pwaUtils.js"));
    const shellControlsMod = req(
      path.join(TEMP_OUT_DIR, "src", "components", "PwaShellControls.js")
    );
    const offlinePageMod = req(
      path.join(TEMP_OUT_DIR, "src", "app", "~offline", "page.js")
    );
    return {
      React,
      ReactDOMServer,
      manifestMod,
      pwaUtilsMod,
      shellControlsMod,
      offlinePageMod,
    };
  } finally {
    Module._resolveFilename = origResolve;
  }
}

function readPngDimensions(filePath) {
  const buf = fs.readFileSync(filePath);
  const sig = buf.subarray(0, 8);
  assert.deepEqual(
    Array.from(sig),
    [0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a],
    `Expected valid PNG signature for ${filePath}`
  );
  return {
    width: buf.readUInt32BE(16),
    height: buf.readUInt32BE(20),
  };
}

const loaded = compileAndLoadModules();

test("manifest.ts declares valid Rovana standalone PWA metadata and all PNG icons exist with exact sizes", () => {
  const manifest = loaded.manifestMod.default();
  assert.equal(manifest.name, "Rovana");
  assert.equal(manifest.short_name, "Rovana");
  assert.equal(manifest.start_url, "/");
  assert.equal(manifest.display, "standalone");
  assert.equal(manifest.theme_color, "#14533C");
  assert.equal(manifest.background_color, "#F7F7F5");
  assert.ok(Array.isArray(manifest.icons) && manifest.icons.length === 3);

  const expectedDims = {
    "/icons/icon-192x192.png": 192,
    "/icons/icon-512x512.png": 512,
    "/icons/icon-maskable-512x512.png": 512,
  };
  for (const icon of manifest.icons) {
    assert.equal(icon.type, "image/png");
    const diskPath = path.join(FRONTEND_ROOT, "public", icon.src.replace(/^\//, ""));
    assert.ok(fs.existsSync(diskPath), `Missing icon on disk: ${diskPath}`);
    const dims = readPngDimensions(diskPath);
    assert.equal(dims.width, expectedDims[icon.src]);
    assert.equal(dims.height, expectedDims[icon.src]);
  }

  const appleTouchPath = path.join(
    FRONTEND_ROOT,
    "public",
    "icons",
    "apple-touch-icon.png"
  );
  assert.ok(fs.existsSync(appleTouchPath));
  assert.deepEqual(readPngDimensions(appleTouchPath), { width: 180, height: 180 });
  assert.equal(
    fs.existsSync(path.join(FRONTEND_ROOT, "public", "manifest.webmanifest")),
    false,
    "Avoid conflicting public/manifest.webmanifest when app/manifest.ts exists"
  );
});

test("sw.js enforces network-only API security, safe navigation offline fallback, bounded cache, and scoped cleanup", async () => {
  const swSource = fs.readFileSync(
    path.join(FRONTEND_ROOT, "public", "sw.js"),
    "utf8"
  );

  const cacheStore = new Map();
  function openCache(name) {
    if (!cacheStore.has(name)) cacheStore.set(name, new Map());
    const entries = cacheStore.get(name);
    const keyOf = (req) => {
      const raw = typeof req === "string" ? req : req.url;
      return new URL(raw, "https://rovana.local").pathname;
    };
    return {
      async add(req) {
        const key = keyOf(req);
        entries.set(key, new Response(`cached:${key}`, { status: 200 }));
      },
      async put(req, res) {
        entries.set(keyOf(req), res);
      },
      async match(req) {
        return entries.get(keyOf(req)) || undefined;
      },
      async delete(req) {
        return entries.delete(keyOf(req));
      },
      async keys() {
        return Array.from(entries.keys()).map((u) => ({
          url: `https://rovana.local${u}`,
        }));
      },
    };
  }

  const cachesMock = {
    async open(name) {
      return openCache(name);
    },
    async keys() {
      return Array.from(cacheStore.keys());
    },
    async delete(name) {
      return cacheStore.delete(name);
    },
  };

  cacheStore.set("rovana-static-v0", new Map([["/old", new Response("old")]]));
  cacheStore.set("unrelated-vendor-cache", new Map([["/keep", new Response("keep")]]));

  const listeners = new Map();
  let fetchResponder = async (req) =>
    new Response(`network:${req.url}`, { status: 200 });

  const sandbox = {
    URL,
    Request,
    Response,
    Promise,
    caches: cachesMock,
    fetch: (req) => fetchResponder(req),
    self: {
      location: { origin: "https://rovana.local" },
      skipWaitingCalled: false,
      clientsClaimCalled: false,
      skipWaiting() {
        this.skipWaitingCalled = true;
      },
      clients: {
        async claim() {
          sandbox.self.clientsClaimCalled = true;
        },
      },
      addEventListener(type, fn) {
        listeners.set(type, fn);
      },
    },
  };

  vm.runInNewContext(swSource, sandbox);

  // 1. Install caches /~offline and icons
  const waitPromisesInstall = [];
  listeners.get("install")({
    waitUntil(p) {
      waitPromisesInstall.push(p);
    },
  });
  await Promise.all(waitPromisesInstall);
  assert.equal(sandbox.self.skipWaitingCalled, true);
  assert.ok(cacheStore.has("rovana-static-v1"));
  assert.ok(cacheStore.get("rovana-static-v1").has("/~offline"));

  // 2. Activate removes ONLY outdated rovana-static-* caches, keeping unrelated caches intact
  const waitPromisesActivate = [];
  listeners.get("activate")({
    waitUntil(p) {
      waitPromisesActivate.push(p);
    },
  });
  await Promise.all(waitPromisesActivate);
  assert.equal(cacheStore.has("rovana-static-v0"), false);
  assert.equal(cacheStore.has("rovana-static-v1"), true);
  assert.equal(cacheStore.has("unrelated-vendor-cache"), true);
  assert.equal(sandbox.self.clientsClaimCalled, true);

  // 3. Network-Only guarantee for all sensitive/API/tracking/mutation/auth-header/cross-origin requests
  const sensitiveUrls = [
    ["GET", "https://rovana.local/api/v1/auth/me", {}],
    ["POST", "https://rovana.local/api/v1/auth/send-code", {}],
    ["GET", "https://rovana.local/api/v1/ride-requests", {}],
    ["GET", "https://rovana.local/api/v1/match-offers", {}],
    ["GET", "https://rovana.local/api/v1/bookings", {}],
    ["GET", "https://rovana.local/api/v1/driver-trips", {}],
    ["GET", "https://rovana.local/api/v1/admin/tracking/health", {}],
    ["GET", "https://rovana.local/api/v1/notifications", {}],
    ["GET", "https://rovana.local/api/v1/trips/tr_1/tracking", {}],
    ["POST", "https://rovana.local/api/v1/trips/tr_1/tracking/location", {}],
    ["GET", "https://rovana.local/api/v1/trips/tr_1/tracking/ws", { upgrade: "websocket" }],
    ["GET", "https://rovana.local/_next/static/auth.js", { authorization: "Bearer secret" }],
    ["GET", "https://router.project-osrm.org/route/v1/driving/1,2;3,4", {}],
    ["GET", "https://rovana.local/bookings/bk_1", {}],
  ];

  for (const [method, url, hdrObj] of sensitiveUrls) {
    let responded = false;
    listeners.get("fetch")({
      request: {
        method,
        url,
        mode: "cors",
        headers: { get: (k) => hdrObj[k.toLowerCase()] ?? null },
      },
      respondWith() {
        responded = true;
      },
    });
    assert.equal(
      responded,
      false,
      `SW must remain network-only and never intercept ${method} ${url}`
    );
  }

  // 4. Navigate offline serves /~offline without caching dynamic HTML
  fetchResponder = async () => {
    throw new Error("Network down");
  };
  let offlineRespPromise = null;
  listeners.get("fetch")({
    request: {
      method: "GET",
      url: "https://rovana.local/trips",
      mode: "navigate",
      headers: { get: () => null },
    },
    respondWith(p) {
      offlineRespPromise = p;
    },
  });
  assert.ok(offlineRespPromise, "Navigate handler must catch offline failure");
  const offlineResp = await offlineRespPromise;
  const offlineBody = await offlineResp.text();
  assert.ok(offlineBody.includes("/~offline"));
  assert.equal(cacheStore.get("rovana-static-v1").has("https://rovana.local/trips"), false);

  // 5. Static cache obeys bounded entry cap (60 entries max)
  fetchResponder = async (req) => ({
    ok: true,
    type: "basic",
    status: 200,
    clone() {
      return new Response(`asset:${req.url}`, { status: 200 });
    },
  });
  for (let i = 0; i < 65; i += 1) {
    let assetPromise = null;
    listeners.get("fetch")({
      request: {
        method: "GET",
        url: `https://rovana.local/_next/static/chunks/chunk-${i}.js`,
        mode: "cors",
        headers: { get: () => null },
      },
      respondWith(p) {
        assetPromise = p;
      },
    });
    await assetPromise;
  }
  assert.ok(
    cacheStore.get("rovana-static-v1").size <= 60,
    `Expected bounded static cache <= 60, got ${cacheStore.get("rovana-static-v1").size}`
  );
});

test("OfflinePage & PwaShellControls SSR render cleanly and enforce registration + install dismissal rules", () => {
  const offlineHtml = loaded.ReactDOMServer.renderToStaticMarkup(
    loaded.React.createElement(loaded.offlinePageMod.default)
  );
  assert.ok(offlineHtml.includes("You Are Currently Offline"));
  assert.ok(offlineHtml.includes("Retry Connection"));
  assert.ok(offlineHtml.includes("Return Home"));
  assert.equal(offlineHtml.includes("CSMT"), false);
  assert.equal(offlineHtml.includes("Sneha Kulkarni"), false);

  // Default SSR when beforeinstallprompt unsupported/absent renders nothing
  const hiddenBanner = loaded.ReactDOMServer.renderToStaticMarkup(
    loaded.React.createElement(loaded.shellControlsMod.PwaShellControls)
  );
  assert.equal(hiddenBanner, "");

  // When prompt is available, renders Rovana install UI cleanly
  const visibleBanner = loaded.ReactDOMServer.renderToStaticMarkup(
    loaded.React.createElement(loaded.shellControlsMod.PwaShellControls, {
      previewInstallable: true,
    })
  );
  assert.ok(visibleBanner.includes("Install Rovana App"));
  assert.ok(visibleBanner.includes("Not now"));

  // SW registration policy skips dev by default and runs in production
  assert.equal(
    loaded.pwaUtilsMod.shouldRegisterServiceWorker({
      isBrowser: true,
      isProduction: false,
      explicitDevEnable: false,
      hasServiceWorkerSupport: true,
    }),
    false
  );
  assert.equal(
    loaded.pwaUtilsMod.shouldRegisterServiceWorker({
      isBrowser: true,
      isProduction: true,
      explicitDevEnable: false,
      hasServiceWorkerSupport: true,
    }),
    true
  );

  // Session dismissal helper suppresses re-prompt in same session
  const store = new Map();
  const mockSessionStorage = {
    getItem: (k) => store.get(k) ?? null,
    setItem: (k, v) => store.set(k, v),
  };
  assert.equal(loaded.pwaUtilsMod.isInstallPromptDismissed(mockSessionStorage), false);
  loaded.pwaUtilsMod.markInstallPromptDismissed(mockSessionStorage);
  assert.equal(loaded.pwaUtilsMod.isInstallPromptDismissed(mockSessionStorage), true);
});

test("Repository hygiene checks verify layout PWA metadata, .gitignore WAL ignores, and 3D asset cleanup", () => {
  const layoutSrc = fs.readFileSync(
    path.join(FRONTEND_ROOT, "src", "app", "layout.tsx"),
    "utf8"
  );
  assert.ok(layoutSrc.includes('manifest: "/manifest.webmanifest"'));
  assert.ok(layoutSrc.includes("appleWebApp"));
  assert.ok(layoutSrc.includes("PwaShellControls"));
  assert.ok(layoutSrc.includes("pb-24 lg:pb-12"));

  assert.equal(
    fs.existsSync(path.join(FRONTEND_ROOT, "src", "components", "Car3DViewer.tsx")),
    false
  );
  assert.equal(
    fs.existsSync(path.join(FRONTEND_ROOT, "public", "draco")),
    false
  );
  assert.ok(
    fs.existsSync(
      path.join(FRONTEND_ROOT, "public", "models", "rovana-showcase-car.glb")
    ),
    "Expected verified CC-BY-4.0 GLB car asset for Vehicle3DViewer"
  );

  const gitignoreSrc = fs.readFileSync(path.join(REPO_ROOT, ".gitignore"), "utf8");
  assert.ok(gitignoreSrc.includes("*.db-wal"));
  assert.ok(gitignoreSrc.includes("*.db-shm"));
});
