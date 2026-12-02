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
  path.join(os.tmpdir(), "rovana-phase7e-tests-")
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
        path.join(FRONTEND_ROOT, "src", "utils", "phoneUtils.ts"),
        path.join(FRONTEND_ROOT, "src", "components", "CopyButton.tsx"),
        path.join(FRONTEND_ROOT, "src", "components", "OtpCodeInputGrid.tsx"),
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
  const resolvedReact = req.resolve("react");
  const resolvedRds = req.resolve("react-dom/server");
  const resolvedJsx = req.resolve("react/jsx-runtime");

  const origResolve = Module._resolveFilename;
  Module._resolveFilename = function (request, parent, isMain, options) {
    if (request === "react") return resolvedReact;
    if (request === "react-dom/server") return resolvedRds;
    if (request === "react/jsx-runtime") return resolvedJsx;
    return origResolve.call(this, request, parent, isMain, options);
  };

  try {
    return {
      React,
      ReactDOMServer,
      phoneUtils: req(path.join(TEMP_OUT_DIR, "src", "utils", "phoneUtils.js")),
      OtpCodeInputGrid: req(
        path.join(TEMP_OUT_DIR, "src", "components", "OtpCodeInputGrid.js")
      ).OtpCodeInputGrid,
      DevOtpPreviewBox: req(
        path.join(TEMP_OUT_DIR, "src", "components", "OtpCodeInputGrid.js")
      ).DevOtpPreviewBox,
    };
  } finally {
    Module._resolveFilename = origResolve;
  }
}

const loaded = compileAndLoadModules();

test.after(() => {
  fs.rmSync(TEMP_OUT_DIR, { recursive: true, force: true });
});

test("validateMobileInput normalizes India & international numbers and rejects malformed values", () => {
  const { validateMobileInput, maskPhoneDisplay, COUNTRY_DIAL_OPTIONS } =
    loaded.phoneUtils;

  assert.equal(COUNTRY_DIAL_OPTIONS[0].dialCode, "+91");

  const inOk = validateMobileInput("+91", "98765 43210");
  assert.equal(inOk.valid, true);
  assert.equal(inOk.e164, "+919876543210");

  const inZero = validateMobileInput("+91", "09876543210");
  assert.equal(inZero.valid, true);
  assert.equal(inZero.e164, "+919876543210");

  const usOk = validateMobileInput("+1", "(415) 555-2671");
  assert.equal(usOk.valid, true);
  assert.equal(usOk.e164, "+14155552671");

  const badIn = validateMobileInput("+91", "5123456789");
  assert.equal(badIn.valid, false);
  assert.ok(badIn.error);

  const shortBad = validateMobileInput("+91", "9876");
  assert.equal(shortBad.valid, false);

  assert.equal(maskPhoneDisplay("+919876543210"), "+91 ******3210");
});

test("resolveSmsOtpDispatchUiState enforces honest SMS confirmation and fails closed otherwise", () => {
  const { resolveSmsOtpDispatchUiState } = loaded.phoneUtils;

  const ok = resolveSmsOtpDispatchUiState(
    {
      success: true,
      is_sms_sent: true,
      delivery_mode: "sms",
      masked_phone: "+91 ******3210",
      provider: "twilio",
      message: "A 6-digit verification code has been sent via SMS to +91 ******3210.",
    },
    "+919876543210"
  );
  assert.equal(ok.delivered, true);
  assert.equal(ok.providerLabel, "TWILIO");
  assert.equal(ok.errorMessage, null);

  const failed = resolveSmsOtpDispatchUiState(
    {
      success: true,
      is_sms_sent: false,
      delivery_mode: "unconfigured",
      message: "SMS gateway credentials are not configured.",
    },
    "+919876543210"
  );
  assert.equal(failed.delivered, false);
  assert.ok(failed.errorMessage);

  const devBrowser = resolveSmsOtpDispatchUiState(
    {
      success: true,
      is_sms_sent: false,
      delivery_mode: "dev_browser",
      dev_otp_code: "482913",
      masked_phone: "+91 ******3210",
      provider: "msg91",
      message: "Local preview active: enter the verification code shown below for +91 ******3210.",
    },
    "+919876543210"
  );
  assert.equal(devBrowser.delivered, true);
  assert.equal(devBrowser.isSmsSent, false);
  assert.equal(devBrowser.devOtpCode, "482913");
});

test("OtpCodeInputGrid and DevOtpPreviewBox render numeric mobile-first inputs cleanly", () => {
  const { React, ReactDOMServer, OtpCodeInputGrid, DevOtpPreviewBox } = loaded;
  const html = ReactDOMServer.renderToStaticMarkup(
    React.createElement(OtpCodeInputGrid, {
      digits: ["1", "2", "", "", "", ""],
      onChangeDigit: () => {},
      onKeyDownDigit: () => {},
      setInputRef: () => {},
    })
  );

  assert.ok(html.includes('inputMode="numeric"') || html.includes('inputmode="numeric"'));
  assert.ok(html.includes('autoComplete="one-time-code"') || html.includes('autocomplete="one-time-code"'));
  assert.ok(html.includes('aria-label="Verification digit 1 of 6"'));
  assert.ok(html.includes('aria-label="Verification digit 6 of 6"'));

  const previewHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(DevOtpPreviewBox, {
      code: "482913",
      onFillCode: () => {},
    })
  );
  assert.ok(previewHtml.includes("482913"));
  assert.ok(previewHtml.includes("Fill code"));
});

test("signup/login and api client wire SMS OTP endpoints, country selector, and change-number controls", () => {
  const apiSrc = fs.readFileSync(
    path.join(FRONTEND_ROOT, "src", "services", "api.ts"),
    "utf8"
  );
  assert.ok(apiSrc.includes('"/auth/sms-status"'));
  assert.ok(apiSrc.includes('"/auth/phone/send-code"'));
  assert.ok(apiSrc.includes('"/auth/phone/resend-code"'));
  assert.ok(apiSrc.includes('"/auth/phone/verify-code"'));

  for (const rel of ["src/app/signup/page.tsx", "src/app/login/page.tsx"]) {
    const src = fs.readFileSync(path.join(FRONTEND_ROOT, rel), "utf8");
    assert.ok(src.includes("COUNTRY_DIAL_OPTIONS"));
    assert.ok(src.includes("sendPhoneAuthCode"));
    assert.ok(src.includes("resendPhoneAuthCode"));
    assert.ok(src.includes("verifyPhoneAuthCode"));
    assert.ok(src.includes("Change mobile number"));
    assert.ok(src.includes("OtpCodeInputGrid"));
  }
});
