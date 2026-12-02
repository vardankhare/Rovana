import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import os from "node:os";
import { execFileSync } from "node:child_process";
import { createRequire } from "node:module";

const FRONTEND_ROOT = process.cwd();
const TEMP_OUT_DIR = fs.mkdtempSync(path.join(os.tmpdir(), "rovana-fleet3d-tests-"));

function compileFleetModules() {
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
        path.join(FRONTEND_ROOT, "src", "services", "api.ts"),
        path.join(FRONTEND_ROOT, "src", "components", "StatusPill.tsx"),
        path.join(FRONTEND_ROOT, "src", "components", "VehiclePhoto.tsx"),
      ],
    })
  );

  execFileSync(process.execPath, [tscBin, "-p", tempTsConfig], {
    cwd: FRONTEND_ROOT,
    stdio: "pipe",
  });

  const req = createRequire(import.meta.url);
  const Module = req("node:module");
  const originalResolve = Module._resolveFilename;
  const reactPath = req.resolve("react");
  const reactJsxPath = req.resolve("react/jsx-runtime");
  const lucidePath = req.resolve("lucide-react");
  Module._resolveFilename = function (request, parent, isMain, options) {
    if (request === "react") return reactPath;
    if (request === "react/jsx-runtime") return reactJsxPath;
    if (request === "lucide-react") return lucidePath;
    if (request.startsWith("@/")) {
      const mapped = path.join(TEMP_OUT_DIR, "src", request.slice(2));
      return originalResolve.call(this, mapped, parent, isMain, options);
    }
    return originalResolve.call(this, request, parent, isMain, options);
  };

  try {
    return {
      apiMod: req(path.join(TEMP_OUT_DIR, "src", "services", "api.js")),
      vehiclePhotoMod: req(path.join(TEMP_OUT_DIR, "src", "components", "VehiclePhoto.js")),
    };
  } finally {
    Module._resolveFilename = originalResolve;
  }
}

const loaded = compileFleetModules();

test.after(() => {
  fs.rmSync(TEMP_OUT_DIR, { recursive: true, force: true });
});

test("Verified local CC-BY-4.0 GLB car model and license exist with valid glTF header", () => {
  const glbPath = path.join(FRONTEND_ROOT, "public", "models", "rovana-showcase-car.glb");
  const licensePath = path.join(FRONTEND_ROOT, "public", "models", "LICENSE.md");
  assert.ok(fs.existsSync(glbPath), "Missing local GLB vehicle model");
  assert.ok(fs.existsSync(licensePath), "Missing CC-BY-4.0 LICENSE.md");

  const header = Buffer.alloc(12);
  const fd = fs.openSync(glbPath, "r");
  try {
    fs.readSync(fd, header, 0, 12, 0);
  } finally {
    fs.closeSync(fd);
  }
  assert.equal(header.subarray(0, 4).toString("utf8"), "glTF");
});

test("Vehicle3DViewer, DemoDriverDirectoryPanel, and DriverHub preserve isolation and interactive 3D controls", () => {
  const canvasSrc = fs.readFileSync(
    path.join(FRONTEND_ROOT, "src", "components", "driver", "Vehicle3DCanvas.tsx"),
    "utf8"
  );
  assert.ok(canvasSrc.includes("OrbitControls"));
  assert.ok(canvasSrc.includes("GLTFLoader"));
  assert.ok(canvasSrc.includes("isWebGLAvailable"));
  assert.ok(canvasSrc.includes("VehiclePhoto"));
  assert.ok(canvasSrc.includes("Zoom in 3D vehicle"));

  const dirSrc = fs.readFileSync(
    path.join(FRONTEND_ROOT, "src", "components", "driver", "DemoDriverDirectoryPanel.tsx"),
    "utf8"
  );
  assert.ok(dirSrc.includes("DEMO FLEET"));
  assert.ok(dirSrc.includes("Vehicle3DViewer"));
  assert.ok(dirSrc.includes("external_3d_embed"));
  assert.ok(dirSrc.includes("snap-x snap-mandatory"));
  assert.ok(dirSrc.includes("scrollIntoView"));
  assert.ok(dirSrc.includes("availabilityFilter"));
  assert.ok(dirSrc.includes("categoryFilter"));

  assert.ok(canvasSrc.includes("touch-none"));

  const viewerSrc = fs.readFileSync(
    path.join(FRONTEND_ROOT, "src", "components", "driver", "Vehicle3DViewer.tsx"),
    "utf8"
  );
  assert.ok(viewerSrc.includes("Real-Life 3D Model"));
  assert.ok(viewerSrc.includes("Local GLB Studio"));
  assert.ok(viewerSrc.includes("externalEmbed"));

  const secSrc = fs.readFileSync(
    path.join(FRONTEND_ROOT, "src", "utils", "securityHeaders.ts"),
    "utf8"
  );
  assert.ok(secSrc.includes("frame-src 'self' https://sketchfab.com"));

  const driverPageSrc = fs.readFileSync(
    path.join(FRONTEND_ROOT, "src", "app", "driver", "page.tsx"),
    "utf8"
  );
  assert.ok(driverPageSrc.includes("DemoDriverDirectoryPanel"));
  assert.ok(driverPageSrc.includes("AuthGuard"));
  assert.ok(driverPageSrc.includes("DriverDashboardContent"));
});

test("api.getDemoDrivers queries /demo-journey/drivers with search and filters", async () => {
  const urls = [];
  global.fetch = async (url) => {
    urls.push(String(url));
    return new Response(
      JSON.stringify({ is_demo: true, total_count: 6, filtered_count: 1, drivers: [] }),
      { status: 200, headers: { "Content-Type": "application/json" } }
    );
  };

  await loaded.apiMod.api.getDemoDrivers({
    search: "Tigor",
    availability: "available",
    category: "Sedan",
  });
  assert.equal(urls.length, 1);
  assert.ok(urls[0].includes("/demo-journey/drivers?"));
  assert.ok(urls[0].includes("search=Tigor"));
  assert.ok(urls[0].includes("availability=available"));
  assert.ok(urls[0].includes("category=Sedan"));
});

test("Real-life 2D vehicle photos exist for all six fleet models and VehiclePhoto maps them accurately", () => {
  const { getCarImageUrl } = loaded.vehiclePhotoMod;
  const expected = [
    ["Maruti Suzuki Dzire ZXi", "/cars/dzire.jpg"],
    ["Tata Tigor EV XZ+", "/cars/tigor_ev.jpg"],
    ["Maruti Suzuki Ertiga ZXi+", "/cars/ertiga.jpg"],
    ["Hyundai Aura SX", "/cars/aura.jpg"],
    ["Maruti Suzuki WagonR VXi", "/cars/wagonr.jpg"],
    ["Hyundai i20 Asta", "/cars/i20.jpg"],
  ];
  for (const [modelName, relPath] of expected) {
    assert.equal(getCarImageUrl(modelName), relPath);
    const fullPath = path.join(FRONTEND_ROOT, "public", relPath.replace(/^\//, ""));
    assert.ok(fs.existsSync(fullPath), `Missing real car photo: ${fullPath}`);
  }
});
