import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import os from "node:os";
import { execFileSync } from "node:child_process";
import { createRequire } from "node:module";

const FRONTEND_ROOT = path.resolve(import.meta.dirname, "..");
const REPO_ROOT = path.resolve(FRONTEND_ROOT, "..");
const TEMP_OUT_DIR = fs.mkdtempSync(
  path.join(os.tmpdir(), "rovana-phase6c-tests-")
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
        path.join(FRONTEND_ROOT, "src", "utils", "securityHeaders.ts"),
        path.join(FRONTEND_ROOT, "next.config.ts"),
      ],
    })
  );

  execFileSync(process.execPath, [tscBin, "-p", tempTsConfig], {
    cwd: FRONTEND_ROOT,
    stdio: "pipe",
  });

  const req = createRequire(import.meta.url);
  return {
    normalizedUtils: req(path.join(TEMP_OUT_DIR, "src", "utils", "normalizedUtils.js")),
    securityHeaders: req(path.join(TEMP_OUT_DIR, "src", "utils", "securityHeaders.js")),
    nextConfig: req(path.join(TEMP_OUT_DIR, "next.config.js")).default,
  };
}

const loaded = compileAndLoadModules();

test.after(() => {
  fs.rmSync(TEMP_OUT_DIR, { recursive: true, force: true });
});

test("buildCspDirective & buildNextSecurityHeaders enforce balanced production CSP and preserve geolocation", async () => {
  const prodHeaders = loaded.securityHeaders.buildNextSecurityHeaders({
    isDev: false,
    enableHsts: false,
    apiUrl: "https://api.rovana.example/api/v1",
  });
  const byKey = Object.fromEntries(prodHeaders.map((h) => [h.key, h.value]));

  assert.equal(byKey["X-Content-Type-Options"], "nosniff");
  assert.equal(byKey["X-Frame-Options"], "DENY");
  assert.equal(byKey["Referrer-Policy"], "strict-origin-when-cross-origin");
  assert.equal(
    byKey["Permissions-Policy"],
    "camera=(), microphone=(), geolocation=(self)"
  );
  assert.equal(byKey["Cross-Origin-Opener-Policy"], "same-origin");
  assert.equal(
    byKey["Strict-Transport-Security"],
    undefined,
    "HSTS must not be emitted on HTTP local deployments without ENABLE_HSTS=true"
  );

  const csp = byKey["Content-Security-Policy"];
  assert.ok(csp.includes("default-src 'self'"));
  assert.ok(csp.includes("object-src 'none'"));
  assert.ok(csp.includes("frame-ancestors 'none'"));
  assert.ok(csp.includes("worker-src 'self'"));
  assert.ok(csp.includes("manifest-src 'self'"));
  assert.ok(csp.includes("https://router.project-osrm.org"));
  assert.ok(csp.includes("https://server.arcgisonline.com"));
  assert.ok(csp.includes("https://*.tile.openstreetmap.fr"));
  assert.ok(csp.includes("https://api.rovana.example"));
  assert.ok(csp.includes("wss://api.rovana.example"));
  assert.equal(
    csp.includes("'unsafe-eval'"),
    false,
    "Production CSP must not allow unsafe-eval"
  );

  const httpsProdHeaders = loaded.securityHeaders.buildNextSecurityHeaders({
    isDev: false,
    enableHsts: true,
    enableHttps: true,
    apiUrl: "https://api.rovana.example/api/v1",
  });
  const httpsByKey = Object.fromEntries(httpsProdHeaders.map((h) => [h.key, h.value]));
  assert.equal(
    httpsByKey["Strict-Transport-Security"],
    "max-age=31536000; includeSubDomains"
  );

  // HSTS must NEVER emit in dev or when HTTPS is inactive / HTTP API URL is configured
  const httpWithFlagHeaders = loaded.securityHeaders.buildNextSecurityHeaders({
    isDev: false,
    enableHsts: true,
    enableHttps: false,
    apiUrl: "https://api.rovana.example/api/v1",
  });
  assert.equal(
    Object.fromEntries(httpWithFlagHeaders.map((h) => [h.key, h.value]))["Strict-Transport-Security"],
    undefined
  );
  const devWithFlagHeaders = loaded.securityHeaders.buildNextSecurityHeaders({
    isDev: true,
    enableHsts: true,
    enableHttps: true,
    apiUrl: "https://api.rovana.example/api/v1",
  });
  assert.equal(
    Object.fromEntries(devWithFlagHeaders.map((h) => [h.key, h.value]))["Strict-Transport-Security"],
    undefined
  );

  const nextCfgSrc = fs.readFileSync(path.join(FRONTEND_ROOT, "next.config.ts"), "utf8");
  assert.ok(nextCfgSrc.includes('process.env.ENABLE_HTTPS === "true"'));

  assert.equal(
    loaded.normalizedUtils.buildTripTrackingWebSocketUrl("https://app.rovana.example/api/v1", "tr_1"),
    "wss://app.rovana.example/api/v1/trips/tr_1/tracking/ws"
  );
  assert.equal(
    loaded.normalizedUtils.buildTripTrackingWebSocketUrl("http://127.0.0.1:8000/api/v1", "tr_1"),
    "ws://127.0.0.1:8000/api/v1/trips/tr_1/tracking/ws"
  );

  assert.equal(loaded.nextConfig.poweredByHeader, false);
  const nextRules = await loaded.nextConfig.headers();
  assert.equal(nextRules[0].source, "/(.*)");
  assert.ok(Array.isArray(nextRules[0].headers) && nextRules[0].headers.length >= 6);
});

test("sanitizeInternalNextPath prevents open redirect attacks across login & signup", () => {
  const { sanitizeInternalNextPath } = loaded.normalizedUtils;
  assert.equal(sanitizeInternalNextPath("/book"), "/book");
  assert.equal(sanitizeInternalNextPath("/matches?request_id=req_1"), "/matches?request_id=req_1");
  assert.equal(sanitizeInternalNextPath(null), "/");
  assert.equal(sanitizeInternalNextPath("https://evil.example/phish"), "/");
  assert.equal(sanitizeInternalNextPath("//evil.example/phish"), "/");
  assert.equal(sanitizeInternalNextPath("/\\evil.example"), "/");
  assert.equal(sanitizeInternalNextPath("javascript:alert(1)"), "/");
  assert.equal(sanitizeInternalNextPath("/book\r\nSet-Cookie: a=b"), "/");

  for (const rel of ["src/app/login/page.tsx", "src/app/signup/page.tsx"]) {
    const src = fs.readFileSync(path.join(FRONTEND_ROOT, rel), "utf8");
    assert.ok(src.includes("sanitizeInternalNextPath"));
  }
});

test(".env.example uses safe placeholders and documents production hardening flags", () => {
  const envExample = fs.readFileSync(path.join(REPO_ROOT, ".env.example"), "utf8");
  assert.ok(envExample.includes("JWT_SECRET_KEY=replace-with"));
  assert.ok(envExample.includes("ALLOW_RUNTIME_SMTP_CONFIG=false"));
  assert.ok(envExample.includes("ALLOW_DEV_CONSOLE_OTP=false"));
  assert.ok(envExample.includes("EXPOSE_API_DOCS=false"));
  assert.ok(envExample.includes("ENABLE_HSTS=false"));
  assert.ok(envExample.includes("NEXT_PUBLIC_API_URL=http://127.0.0.1:8000/api/v1"));

  const authCtxSrc = fs.readFileSync(
    path.join(FRONTEND_ROOT, "src", "context", "AuthContext.tsx"),
    "utf8"
  );
  assert.ok(authCtxSrc.includes("logoutSession"));

  const apiSrc = fs.readFileSync(
    path.join(FRONTEND_ROOT, "src", "services", "api.ts"),
    "utf8"
  );
  assert.ok(apiSrc.includes('"/auth/logout"'));
  assert.ok(apiSrc.includes('"/auth/resend-code"'));
  assert.ok(apiSrc.includes("/emergency"));
});

test("maskEmailAddress and auth OTP screens reflect email delivery status honestly", () => {
  const { maskEmailAddress, resolveOtpDispatchUiState } = loaded.normalizedUtils;
  assert.equal(maskEmailAddress("Vardan.Sharma@Gmail.com"), "va***a@gmail.com");
  assert.equal(maskEmailAddress("al@rovana.in"), "a*@rovana.in");

  // SMTP success state
  const smtpOk = resolveOtpDispatchUiState(
    {
      success: true,
      is_smtp_sent: true,
      delivery_mode: "smtp",
      masked_email: "va***a@gmail.com",
      message: "A 6-digit verification code has been sent to va***a@gmail.com.",
    },
    "Vardan.Sharma@Gmail.com"
  );
  assert.equal(smtpOk.delivered, true);
  assert.equal(smtpOk.title, "Email Verification");
  assert.equal(smtpOk.badgeText, "OTP Sent to Email");
  assert.equal(smtpOk.errorMessage, null);

  // Unconfigured / failed delivery must NEVER report sent
  const unconfigured = resolveOtpDispatchUiState(
    {
      success: true,
      is_smtp_sent: false,
      delivery_mode: "unconfigured",
      message: "Email delivery is not configured on the server.",
    },
    "vardan@gmail.com"
  );
  assert.equal(unconfigured.delivered, false);
  assert.ok(unconfigured.errorMessage);

  for (const rel of ["src/app/signup/page.tsx", "src/app/login/page.tsx"]) {
    const src = fs.readFileSync(path.join(FRONTEND_ROOT, rel), "utf8");
    assert.ok(!src.includes("Dev Console Delivery"));
    assert.ok(src.includes("Email Verification"));
    assert.ok(src.includes("OTP Sent to Email"));
    assert.ok(src.includes("maskEmailAddress"));
    assert.ok(src.includes("resolveOtpDispatchUiState"));
    assert.ok(src.includes("resendAuthCode"));
    assert.ok(src.includes("setDispatchedInfo(null)"));
  }
});
