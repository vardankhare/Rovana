import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import os from "node:os";
import { execFileSync } from "node:child_process";
import { createRequire } from "node:module";

const FRONTEND_ROOT = process.cwd();
const TEMP_OUT_DIR = fs.mkdtempSync(path.join(os.tmpdir(), "rovana-demo-tests-"));

function compileModules() {
  const tscBin = path.join(FRONTEND_ROOT, "node_modules", "typescript", "bin", "tsc");
  const tempTsConfig = path.join(TEMP_OUT_DIR, "tsconfig.json");

  fs.writeFileSync(
    tempTsConfig,
    JSON.stringify({
      compilerOptions: {
        target: "ES2020",
        module: "commonjs",
        moduleResolution: "node",
        jsx: "react-jsx",
        lib: ["dom", "esnext"],
        esModuleInterop: true,
        strict: true,
        skipLibCheck: true,
        typeRoots: [path.join(FRONTEND_ROOT, "node_modules", "@types")],
        outDir: TEMP_OUT_DIR,
        rootDir: FRONTEND_ROOT,
        baseUrl: FRONTEND_ROOT,
        paths: {
          "@/*": ["./src/*"],
        },
      },
      files: [
        path.join(FRONTEND_ROOT, "src", "types", "index.ts"),
        path.join(FRONTEND_ROOT, "src", "utils", "normalizedUtils.ts"),
        path.join(FRONTEND_ROOT, "src", "utils", "siteEnhancements.ts"),
        path.join(FRONTEND_ROOT, "src", "services", "api.ts"),
        path.join(FRONTEND_ROOT, "src", "components", "CopyButton.tsx"),
        path.join(FRONTEND_ROOT, "src", "components", "StatusPill.tsx"),
        path.join(FRONTEND_ROOT, "src", "components", "OfferCard.tsx"),
        path.join(FRONTEND_ROOT, "src", "components", "VehiclePhoto.tsx"),
        path.join(FRONTEND_ROOT, "src", "components", "Navigation.tsx"),
        path.join(FRONTEND_ROOT, "src", "components", "Footer.tsx"),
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
  const reactPath = req.resolve("react");
  const reactJsxPath = req.resolve("react/jsx-runtime");
  const reactDomServerPath = req.resolve("react-dom/server");
  const lucidePath = req.resolve("lucide-react");

  const stubDir = path.join(TEMP_OUT_DIR, "_stubs");
  fs.mkdirSync(stubDir, { recursive: true });

  const linkStubPath = path.join(stubDir, "next-link.js");
  fs.writeFileSync(
    linkStubPath,
    `const React = require(${JSON.stringify(reactPath)});
module.exports = function LinkStub({ href, children, ...rest }) {
  return React.createElement("a", { href, ...rest }, children);
};`
  );

  const navStubPath = path.join(stubDir, "next-navigation.js");
  fs.writeFileSync(
    navStubPath,
    `module.exports = {
  usePathname: () => "/demo",
  useRouter: () => ({ push() {}, replace() {} }),
};`
  );

  const authStubPath = path.join(stubDir, "auth-ctx.js");
  fs.writeFileSync(
    authStubPath,
    `module.exports = {
  useAuth: () => ({ user: null, token: null, isAuthenticated: false, isLoading: false, login() {}, logout() {} }),
};`
  );

  const notifStubPath = path.join(stubDir, "notif-center.js");
  fs.writeFileSync(
    notifStubPath,
    `module.exports = { __esModule: true, default: () => null };`
  );

  const Module = req("node:module");
  const originalResolve = Module._resolveFilename;
  Module._resolveFilename = function (request, parent, isMain, options) {
    if (request === "react") return reactPath;
    if (request === "react/jsx-runtime") return reactJsxPath;
    if (request === "react-dom/server") return reactDomServerPath;
    if (request === "lucide-react") return lucidePath;
    if (request === "next/link") return linkStubPath;
    if (request === "next/navigation") return navStubPath;
    if (request === "@/context/AuthContext") return authStubPath;
    if (request === "@/components/NotificationCenter") return notifStubPath;
    if (request.startsWith("@/")) {
      const mapped = path.join(TEMP_OUT_DIR, "src", request.slice(2));
      return originalResolve.call(this, mapped, parent, isMain, options);
    }
    return originalResolve.call(this, request, parent, isMain, options);
  };

  try {
    return {
      React,
      ReactDOMServer,
      Navigation: req(path.join(TEMP_OUT_DIR, "src", "components", "Navigation.js")).Navigation,
      Footer: req(path.join(TEMP_OUT_DIR, "src", "components", "Footer.js")).Footer,
      siteEnhancements: req(path.join(TEMP_OUT_DIR, "src", "utils", "siteEnhancements.js")),
      apiMod: req(path.join(TEMP_OUT_DIR, "src", "services", "api.js")),
    };
  } finally {
    Module._resolveFilename = originalResolve;
  }
}

const loaded = compileModules();

test.after(() => {
  fs.rmSync(TEMP_OUT_DIR, { recursive: true, force: true });
});

test("Explore Demo Ride entry points appear in Navigation, Footer, Homepage, and site search", () => {
  const navHtml = loaded.ReactDOMServer.renderToStaticMarkup(
    loaded.React.createElement(loaded.Navigation)
  );
  assert.ok(navHtml.includes('href="/demo"'));
  assert.ok(navHtml.includes("Explore Demo Ride"));

  const footerHtml = loaded.ReactDOMServer.renderToStaticMarkup(
    loaded.React.createElement(loaded.Footer)
  );
  assert.ok(footerHtml.includes('href="/demo"'));
  assert.ok(footerHtml.includes("Explore Demo Ride"));

  const homeSrc = fs.readFileSync(
    path.join(FRONTEND_ROOT, "src", "app", "page.tsx"),
    "utf8"
  );
  assert.ok(homeSrc.includes('href="/demo"'));
  assert.ok(homeSrc.includes("Explore Demo Ride"));

  const searchHits = loaded.siteEnhancements.searchSiteCatalog({
    query: "explore demo ride",
    role: null,
  });
  assert.ok(searchHits.some((item) => item.href === "/demo"));
});

test("DemoJourneyClient and /demo route exist cleanly with Reset Demo and DEMO MODE labels", () => {
  const demoPageSrc = fs.readFileSync(
    path.join(FRONTEND_ROOT, "src", "app", "demo", "page.tsx"),
    "utf8"
  );
  assert.ok(demoPageSrc.includes("DemoJourneyClient"));

  const clientSrc = fs.readFileSync(
    path.join(FRONTEND_ROOT, "src", "components", "demo", "DemoJourneyClient.tsx"),
    "utf8"
  );
  assert.ok(clientSrc.includes("DEMO MODE"));
  assert.ok(clientSrc.includes("Reset Demo"));
  assert.ok(clientSrc.includes("SchematicRouteMap"));
  assert.ok(clientSrc.includes("OfferCard"));
});

test("API client exposes getDemoJourneyState and runDemoJourneyAction hitting /demo-journey routes", async () => {
  const calls = [];
  global.fetch = async (url, opts) => {
    calls.push({ url: String(url), method: opts?.method || "GET", body: opts?.body || null });
    return new Response(JSON.stringify({ is_demo: true, stage_index: 1 }), {
      status: 200,
      headers: { "Content-Type": "application/json" },
    });
  };

  await loaded.apiMod.api.getDemoJourneyState("demo_test_123");
  await loaded.apiMod.api.runDemoJourneyAction({
    session_id: "demo_test_123",
    action: "find_shared_ride",
  });

  assert.equal(calls.length, 2);
  assert.ok(calls[0].url.endsWith("/demo-journey/state?session_id=demo_test_123"));
  assert.ok(calls[1].url.endsWith("/demo-journey/action"));
  assert.equal(calls[1].method, "POST");
  assert.ok(calls[1].body.includes("find_shared_ride"));
});
