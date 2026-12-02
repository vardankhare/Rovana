# ROVANA — DAY 10 PHASE 6B REPORT
## PWA Installability, Safe Service Worker & Repository Hygiene

**Date:** November 26, 2026  
**Branch:** `day6/phase1-baseline`  
**Database / Migrations:** Unchanged (`a1f3c5d7e901` head; zero schema or record modifications)  
**Git Commits:** `0` auto-commits (all changes preserved uncommitted for user review)

---

## 1. Executive Summary

Phase 6B implemented Rovana Mobility's Progressive Web App (PWA) foundation cleanly inside the existing Next.js `16.4.6` App Router architecture while resolving the repository hygiene issues identified during Day 10 Phase 6A ([DAY10_PHASE6A_RECONCILIATION_REPORT.md](file:///c:/Avishkar%20Project/DAY10_PHASE6A_RECONCILIATION_REPORT.md)) — including SQLite WAL `.gitignore` coverage, verified removal of dead Three.js/Draco assets, and full elimination of all repo-wide ESLint errors.

---

## 2. PWA Manifest & Branded Application Icons

### 2.1 App Router Manifest ([frontend/src/app/manifest.ts](file:///c:/Avishkar%20Project/frontend/src/app/manifest.ts))
Served automatically at `/manifest.webmanifest` (no conflicting static manifest file in `public/`):
- `name`: `"Rovana"` | `short_name`: `"Rovana"`
- `start_url`: `"/"` | `scope`: `"/"`
- `display`: `"standalone"` | `orientation`: `"portrait-primary"`
- `theme_color`: `"#47614F"` | `background_color`: `"#FAFBF9"`
- `categories`: `["travel", "navigation", "utilities"]`

### 2.2 Branded Icon Assets (`frontend/public/icons/`)
Generated cleanly with Python Pillow (4× supersampled LANCZOS rendering) using Rovana's Sage/Forest (`#47614F` → `#6F8D77`) and Warm Beige (`#D8C7B5`) converging shared-route visual mark (since existing `favicon.ico` contained only a generic `48×48` placeholder triangle):
- [`icon-192x192.png`](file:///c:/Avishkar%20Project/frontend/public/icons/icon-192x192.png) — `192 × 192` RGBA (`20,023` bytes, `purpose: "any"`)
- [`icon-512x512.png`](file:///c:/Avishkar%20Project/frontend/public/icons/icon-512x512.png) — `512 × 512` RGBA (`57,137` bytes, `purpose: "any"`)
- [`icon-maskable-512x512.png`](file:///c:/Avishkar%20Project/frontend/public/icons/icon-maskable-512x512.png) — `512 × 512` RGB opaque full-bleed safe-zone icon (`29,038` bytes, `purpose: "maskable"`)
- [`apple-touch-icon.png`](file:///c:/Avishkar%20Project/frontend/public/icons/apple-touch-icon.png) — `180 × 180` RGB opaque iOS home-screen icon (`8,448` bytes)

### 2.3 Root Metadata & Viewport ([frontend/src/app/layout.tsx](file:///c:/Avishkar%20Project/frontend/src/app/layout.tsx))
- Added Next.js `viewport` export (`themeColor: "#47614F"`, `width: "device-width"`, `initialScale: 1`).
- Added `manifest: "/manifest.webmanifest"`, `appleWebApp` (`capable: true`, `title: "Rovana"`), and `192`/`512`/`180` icon metadata.
- Increased `<main>` bottom spacing (`pb-24 lg:pb-12`) so mobile views clear the fixed mobile bottom navigation bar cleanly.

---

## 3. Service Worker Architecture & Cache Security Policy

Implemented in [frontend/public/sw.js](file:///c:/Avishkar%20Project/frontend/public/sw.js):
- **Versioning & Bounded Eviction:** `CACHE_PREFIX = "rovana-static-"`, `CACHE_NAME = "rovana-static-v1"`, `MAX_STATIC_CACHE_ENTRIES = 60`. Evicts oldest non-precached static entries via `trimCacheIfNeeded()` while preserving precached offline/icon entries.
- **Install & Activate Hygiene:** Precaches `/~offline`, `/icons/*`, and `/favicon.ico`; calls `skipWaiting()`; on activation, deletes **only** stale caches starting with `"rovana-static-"` other than `"rovana-static-v1"` before `clients.claim()`.
- **Strict Security Exclusions (`NETWORK-ONLY`, never cached or intercepted):**
  - Non-`GET` requests (`POST`, `PATCH`, `PUT`, `DELETE`), WebSocket upgrades (`ws:`/`wss:`/`Upgrade: websocket`), cross-origin requests (OSRM/Esri/OSM tiles, backend API origin), and any request carrying an `Authorization` header.
  - All `/api/*`, `/auth*`, `/otp*`, `/tracking*`, `/ws*`, `/payment*`, and non-navigation fetches under `/book`, `/matches`, `/trips`, `/bookings`, `/shared-trips`, `/driver`, `/admin`, `/notifications`.
- **Navigation Requests (`mode === "navigate"`):** Strictly **Network-Only without storing dynamic HTML in Cache Storage** — serves `/~offline` strictly when `fetch(request)` rejects offline.
- **Explicit Static Cache-First Scope:** Limited exclusively to `/_next/static/`, `/icons/`, `/cars/`, `/~offline`, and `/favicon.ico` (`response.ok && response.type === "basic"`).
- **Explicit Scope Limits:** No offline ride submission, no offline booking/cancellation mutation queues, and no background GPS tracking when closed.

---

## 4. Offline Fallback, SW Registration & Installability UX

- **Offline Fallback Page ([frontend/src/app/~offline/page.tsx](file:///c:/Avishkar%20Project/frontend/src/app/~offline/page.tsx)):** Branded standalone route matching Rovana's Light/Sage/Beige styling with zero fake rides, users, maps, or cached private state; provides **"Retry Connection"** (`window.location.reload()`) and **"Return Home"** controls.
- **Pure Helpers & Session Dismissal ([frontend/src/utils/pwaUtils.ts](file:///c:/Avishkar%20Project/frontend/src/utils/pwaUtils.ts)):**
  - `shouldRegisterServiceWorker()`: skips registration outside the browser and in development mode (`NODE_ENV !== "production"`) unless `NEXT_PUBLIC_ENABLE_PWA_DEV="true"` is explicitly set, preventing dev HMR stale-bundle interference.
  - `isInstallPromptDismissed()` / `markInstallPromptDismissed()`: tracks `"Not now"` / dismiss choice in `sessionStorage` (`rovana_pwa_install_dismissed`).
  - `isStandaloneDisplayMode()`: hides install prompts when already launched standalone.
- **Shell Controls ([frontend/src/components/PwaShellControls.tsx](file:///c:/Avishkar%20Project/frontend/src/components/PwaShellControls.tsx)):**
  - Uses module-level guard (`swRegistrationStarted`), awaits `load`, registers `/sw.js` with `updateViaCache: "none"` non-blockingly with silent failure resilience and zero forced reload loops.
  - Listens strictly to `beforeinstallprompt` (never fabricates install availability on unsupported browsers like Safari/Firefox), and renders a compact, dismissible `"Install Rovana App"` banner matching Rovana's UI when installable.

---

## 5. Repository Hygiene Decisions

1. **SQLite WAL/SHM Git Ignore Rules ([`.gitignore`](file:///c:/Avishkar%20Project/.gitignore)):** Added `*.db-wal`, `*.db-shm`, `*.db-journal`, and `backend/app/*.db-*`. Verified `backend/app/rovana.db-wal` and `backend/app/rovana.db-shm` no longer appear in `git status --short`, while `rovana.db` remained untouched.
2. **Dead 3D Asset & Dependency Removal (Conclusively Verified Unused):** Full-repo `Select-String` across `frontend/`, `backend/`, `capture_screenshots.py`, `run_app.py`, and `start_prototype.bat` established zero runtime/script/dynamic references to `Car3DViewer`, `three`, or `/draco`. Safely removed [`Car3DViewer.tsx`](file:///c:/Avishkar%20Project/frontend/src/components/Car3DViewer.tsx), deleted `frontend/public/draco/*` (`7` files including `draco/gltf/*`), and uninstalled `three` and `@types/three` from [`package.json`](file:///c:/Avishkar%20Project/frontend/package.json) / [`package-lock.json`](file:///c:/Avishkar%20Project/frontend/package-lock.json) (`VehiclePhoto.tsx` remains active and untouched).
3. **Global ESLint Remediation (28 Errors -> 0 Errors):**
   - Replaced `Promise<any>` / `apiFetch<any>` in [`api.ts`](file:///c:/Avishkar%20Project/frontend/src/services/api.ts#L206-L217) `runSimulationReset()` with typed reset result shape matching `backend/app/routers/analytics.py`.
   - Replaced `catch (err: any)` with `catch (err: unknown)` + `err instanceof Error` in [`login/page.tsx`](file:///c:/Avishkar%20Project/frontend/src/app/login/page.tsx) and [`signup/page.tsx`](file:///c:/Avishkar%20Project/frontend/src/app/signup/page.tsx).
   - Escaped unescaped apostrophes (`&apos;`) in [`how-it-works/page.tsx`](file:///c:/Avishkar%20Project/frontend/src/app/how-it-works/page.tsx) and [`page.tsx`](file:///c:/Avishkar%20Project/frontend/src/app/page.tsx).

---

## 6. Verification Results (Observed After Final Edit)

- **Frontend Automated Test Suite (`node --test` Phases 3A–6B, including [phase6b.test.mjs](file:///c:/Avishkar%20Project/frontend/tests/phase6b.test.mjs)):**
  - **`60 / 60` tests passed (`0` failures, `0` skipped, `54551.5401ms`)** — covering `manifest.ts` + PNG header/dimension validation, `sw.js` VM sandbox execution (`install`, scoped `activate` cleanup, Network-Only enforcement across 14 sensitive/API/WS/cross-origin routes, `/~offline` fallback without dynamic HTML caching, and `<= 60` FIFO cache cap), `OfflinePage` & `PwaShellControls` SSR, dev/prod registration rules, session dismissal, and 3D/WAL hygiene checks.
- **TypeScript (`npx.cmd tsc --noEmit`):** **Passed (`exit 0`, `0` errors)**.
- **Global ESLint (`npm.cmd run lint`):** **Passed (`exit 0`, `0` errors)** (`3` pre-existing `@next/next/no-img-element` warnings remain in untouched `RideCard.tsx`, `RideDetailsModal.tsx`, `VehiclePhoto.tsx`; zero warnings in Phase 6B files).
- **Production Build (`npm.cmd run build`):** **Passed (`exit 0`)**, `Next.js 16.4.6 (Turbopack)` compiled in `3.2s`, TypeScript `7.4s`, generated all **`14 / 14` static/dynamic routes** including `/~offline` and `/manifest.webmanifest`.
- **Database Integrity (Read-Only `?mode=ro` on `backend/app/rovana.db`):** `PRAGMA integrity_check -> [('ok',)]`, `PRAGMA foreign_key_check -> []`, `alembic_version -> [('a1f3c5d7e901',)]`. *(Zero backend Python files modified in Phase 6B; prior backend verification post-Phase 5D passed `46 / 46`.)*

---

## 7. Known Limitations & Remaining Backlog

- **Dev Mode Registration:** Service worker skips registration in `npm run dev` by default unless `NEXT_PUBLIC_ENABLE_PWA_DEV="true"` is set; production `next build && next start` (HTTPS or `localhost`) enables full SW/installability behavior.
- **iOS Safari Install Prompt:** iOS Safari does not emit `beforeinstallprompt`; iOS users install manually via Share → Add to Home Screen using `apple-touch-icon.png` and `appleWebApp` metadata cleanly.
- **Remaining Technical Debt & Deferred Scope:** Live GPS corridor ETA recalculation, PostgreSQL + Redis Pub/Sub multi-worker deployment, `HttpOnly` cookie session transport, payments, multi-party (>2) insertion routing, and cloud staging deployment.
