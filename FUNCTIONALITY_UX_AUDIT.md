# ROVANA MOBILITY — FUNCTIONALITY, UX & APPLICATION READINESS AUDIT
**Date:** November 25, 2026  
**Audit Type:** Day 4 Complete Functionality, UX & App Readiness Audit (Strictly Read-Only — No Code or Config Changes)  
**Frontend Target:** Next.js 16.4 (`frontend/src/`) + Static Assets (`frontend/public/`)

---

## 1. EXECUTIVE SUMMARY

A comprehensive, line-by-line inspection of all 8 Next.js App Router pages, 10 UI components, TypeScript services, stylesheets, and static assets was performed from both an end-user journey perspective and an engineering QA perspective.

**Verdict:** Visually, Rovana presents an appealing, cohesive White, Sage Green, and Warm Beige aesthetic with genuinely functional **real-world Leaflet/OSRM road routing** on maps, fluid client-side **Recharts** visualizations, and clean **AuthGuard** protection introduced on Day 2. However, beneath the surface, several **major functional disconnects, mocked previews, UX dead-ends, and dead code artifacts** prevent it from serving as an end-to-end functional ride-sharing application:

1. **Auth Verification Dead-End Without Live SMTP Config**: Removing the insecure plaintext OTP leak (Day 2) exposed an incomplete onboarding loop when `.env` lacks SMTP settings and `ALLOW_DEV_CONSOLE_OTP` defaults to `false`: local users clicking Sign Up or "Competition Judge" land on Step 2 with no way to retrieve their OTP unless SMTP or dev logging is configured first. Meanwhile, prominent `"Judge Dashboard"` / `/admin` navigation links still appear for non-admin users who immediately hit a `403 Restricted Access` screen.
2. **Hardcoded Booking Previews & Ignored Preferences**: On `/book`, the preview panel renders **100% static numbers (`~14.0 km`, `~35 mins`, `₹340`, `₹210`, Drop-off `10:10`)** regardless of what pickup, destination, time, or passenger count the user selects; `luggage` and `accessibility_needed` inputs are stored and completely ignored by matching.
3. **Unwired Match Rejection, Static Mock Co-Riders & Incomplete Trip States**: `api.rejectMatch` exists in [`api.ts`](file:///c:/Avishkar%20Project/frontend/src/services/api.ts#L126) with zero UI trigger (`RideCard` only offers View/Accept); matches still reflect 14 static fictional commuters; and `My Trips` has no live ride tracking, driver contact, trip editing, or completion transition UI.
4. **Dead Dependencies & Zero App Installability**: `Car3DViewer.tsx` (`three`), `/public/draco/*` (~1.7 MB WASM decoders), and duplicate car images (~5 MB in `/public/cars/`) are completely unused in rendered pages, while the app currently lacks `manifest.json`, PWA icons, and any Service Worker (`0%` offline/installable readiness).

---

## 2. COMPLETE PAGE INVENTORY (ALL 8 ROUTES)

| Route | Purpose | Auth Required | Data Source | Loading / Error / Empty States | Broken / Incomplete Functionality |
| :--- | :--- | :---: | :--- | :--- | :--- |
| **`/`** ([`page.tsx`](file:///c:/Avishkar%20Project/frontend/src/app/page.tsx)) | Overview, hero quick search, interactive fare slider, 4-step overview, simulated benchmark card | Public | `GET /locations` + local fallback; hardcoded slider (`₹340`), static benchmarks (`85.7%`, `12.8 ms`) | **No loading indicator** while fetching locations; **no form validation error** (`pickup === dropoff` allowed!) | Quick Search allows searching same pickup & destination; clicking `"Open Full Judge Analytics"` routes non-admins to 403 wall; fare slider uses static `₹340`. |
| **`/book`** ([`book/page.tsx`](file:///c:/Avishkar%20Project/frontend/src/app/book/page.tsx)) | Detailed ride request creation form + direct route preview card | Commuter (`AuthGuard`) | `GET /locations`, `POST /trips/requests` | Button spinner (`isSubmitting`); top red error alert; **no loading state** for `/locations` | Right-hand preview card & map hardcode `~14.0 km`, `~35 min`, `10:10` drop-off, `₹340`/`₹210`; ignores dynamic time/corridor changes; no date picker (today only) or custom address autocomplete. |
| **`/matches`** ([`matches/page.tsx`](file:///c:/Avishkar%20Project/frontend/src/app/matches/page.tsx)) | View AI-ranked shared cab offers, sort/filter, inspect stops, confirm ride | Commuter (`AuthGuard`) | `POST /matches/run` or `GET /matches`, `POST /matches/{id}/accept` | Animated car loader; dismissible red error banner; `"No Compatible Shared Rides Found"` empty state | Co-riders come from 14 static mock records; **no Reject/Dismiss button** (`api.rejectMatch` unused); no match expiry countdown; filter chips lack active search by co-rider/driver name. |
| **`/trips`** ([`trips/page.tsx`](file:///c:/Avishkar%20Project/frontend/src/app/trips/page.tsx)) | Manage Upcoming, Completed, Cancelled rides; view itinerary modal; cancel ride | Commuter (`AuthGuard`) | `GET /trips`, `POST /trips/{id}/cancel` | Plain `"Loading your trips..."` text; green notice & red error banners; empty state CTA | No live tracking/driver status updates; no UI to complete/rate a trip or export fare receipt; shared `'usr_anonymous'` demo rows behave inconsistently across users. |
| **`/how-it-works`** ([`how-it-works/page.tsx`](file:///c:/Avishkar%20Project/frontend/src/app/how-it-works/page.tsx)) | Explain geometric matching, TSP stop precedence, detour bounds, FAQs | Public | Static educational content + FAQ accordion | Instant static render | CTA `"Explore Live Matching Engine"` links to `/matches`, gating unauthenticated visitors behind Sign In before seeing examples. |
| **`/admin`** ([`admin/page.tsx`](file:///c:/Avishkar%20Project/frontend/src/app/admin/page.tsx)) | Admin KPIs (8 cards), interactive wave/bar Recharts, system impact table, seed-42 simulation runner | Admin Only (`AuthGuard requireAdmin`) | `GET /analytics/summary`, `POST /analytics/demo/reset` | Simulation button spinner; green/red banners; **no dedicated loading skeleton** while `data` is null (renders fallback defaults!) | Metrics fallback silently via `data?.x || 14` while loading; all chart series & table numbers are simulated/static rather than real user analytics; no user, driver, or live trip moderation tools exist. |
| **`/login`** ([`login/page.tsx`](file:///c:/Avishkar%20Project/frontend/src/app/login/page.tsx)) | 2-step email OTP verification login & safe `?next=` redirect | Public (redirects if authed) | `GET /auth/smtp-status`, `POST /auth/send-code`, `POST /auth/verify-code` | Button spinners; inline email error & top API alert; cooldown timer (`60s`) | Zero self-service recovery/verification when server has neither SMTP nor `ALLOW_DEV_CONSOLE_OTP=true`; `"Competition Judge"` sample email isn't in `ADMIN_EMAILS`. |
| **`/signup`** ([`signup/page.tsx`](file:///c:/Avishkar%20Project/frontend/src/app/signup/page.tsx)) | 2-step new commuter registration (name + email + terms + OTP) | Public (redirects if authed) | `POST /auth/send-code`, `POST /auth/verify-code` | Same as `/login`; inline name & email validation | Same SMTP/OTP delivery gap in unconfigured local setups; terms acknowledgment checkbox is purely local boolean (not saved to DB). |

---

## 3. NAVIGATION & INTERACTION AUDIT ([`Navigation.tsx`](file:///c:/Avishkar%20Project/frontend/src/components/Navigation.tsx), [`Footer.tsx`](file:///c:/Avishkar%20Project/frontend/src/components/Footer.tsx))

- **Desktop Sidebar (`w-64 fixed`, `lg:flex`)**:
  - Clean active warm-beige highlight bar and icon transitions.
  - **UX Inconsistency (Confirmed)**: Exposes `"Admin & Analytics [Live Metrics]"` (L29) and `"Live Judge Dashboard"` (L157) to **all visitors and standard commuters**, even though clicking either lands non-admins on a `403 Restricted Access` page.
  - Missing active profile settings link on the authenticated user card (only renders name badge, email, and a small `LogOut` icon button).
- **Mobile Top Header & Slide-Out Drawer (`lg:hidden`)**:
  - Sticky header (`top-0 z-40`) with `Menu`/`X` toggle and compact account badge.
  - Drawer properly closes via `setMobileMenuOpen(false)` on link clicks, though clicking outside drawer doesn't dismiss it and body background scroll isn't locked when open.
- **Mobile Bottom Navigation Bar (`fixed bottom-0 z-40`, `lg:hidden`)**:
  - Renders `NAV_ITEMS.slice(0, 5)` (omitting `Admin & Analytics`, accessible via drawer).
  - **Label Truncation Bug (Confirmed)**: `.replace("Shared Rides", "Matches")` turns `"Find Shared Rides"` into `"Find Matches"`, which exceeds `max-w-[55px]` (L309) and truncates with ellipses (`"Find M…"`).
  - **Content Overlap Risk**: `RootLayout` `<main>` uses `pb-12` (48px), while `Footer` adds `pb-20` on mobile; on pages with shorter content or when viewing bottom actions inside `/book` before scrolling past `Footer`, the sticky mobile bottom nav (`~58px` height) can overlap bottom form buttons.
- **Interactive Controls & Missing Affordances**:
  - `api.rejectMatch` has zero UI button in `RideCard` or `RideDetailsModal`.
  - No Profile/Account Edit modal or route (`/profile`).
  - Buttons `.btn-liquid-primary` use infinite keyframe glow (`smokeGlowPulse 2.5s infinite`) and blurred `220%` pseudo-element animations on hover, elevating composite paint cost on low-end GPUs.

---

## 4. USER REGISTRATION & LOGIN FLOW (POST-DAY 2 AUDIT)

- **Strengths Verified in Code**:
  - 6-box OTP entry supports digit auto-advance, pasted 6-digit string splitting (`handleOtpChange`), backspace focus retreat (`handleOtpKeyDown`), and 60-second resend cooldown matching backend `HTTP 429`.
  - Open-redirect protection implemented cleanly in [`getSafeNextPath`](file:///c:/Avishkar%20Project/frontend/src/app/login/page.tsx#L27-L34) (`rawNext.startsWith("/") && !rawNext.startsWith("//")`).
  - [`AuthContext`](file:///c:/Avishkar%20Project/frontend/src/context/AuthContext.tsx#L53-L90) proactively validates persisted `rovana_token` against `GET /api/v1/auth/me` on initial mount and automatically clears invalid/expired sessions via `"rovana:auth-expired"` custom events.
- **Critical UX Gaps Confirmed**:
  1. **Unconfigured Local Verification Dead-End**: Currently `.env` does not contain live `SMTP_*` credentials and does not enable `ALLOW_DEV_CONSOLE_OTP`. Thus, `POST /auth/send-code` returns `is_smtp_sent: false` and logs `[REDACTED]` while `/login` advances to the 6-digit PIN form—leaving evaluators stuck unless SMTP is configured or `ALLOW_DEV_CONSOLE_OTP=true` is explicitly added in local dev `.env`.
  2. **Misleading Quick-Fill Presets**: Clicking `"Competition Judge"` (`competition.judge@national.ac.in`) logs in as a regular `"commuter"` (not `"admin"`), contradicting UI links inviting judges to open the Admin Dashboard.
  3. **Duplicate Auth Pages & No Profile Route**: `login/page.tsx` and `signup/page.tsx` share ~70% duplicated OTP input/state logic without shared components, and no account profile/phone management page exists even though `UserModel` has a `phone` field.

---

## 5. RIDE REQUEST CREATION FLOW (`/book`)

- **Inputs Present**: Pickup Location (`<select>` from 14 presets), Drop-off Destination (`<select>`), Quick Corridor Preset Chips (4 presets), Desired Pickup Time (`<input type="time">`), Time Window slider (`5–45` min), Passengers (`1–4` buttons), Max Detour (`1.0–8.0` km slider), Luggage (`3` buttons), Accessibility checkbox.
- **Confirmed Flaws & Mocked Elements**:
  1. **Hardcoded Preview Metrics (L395–419)**: Every dynamic input change updates `previewStops` coordinates on the Leaflet map, **yet text metrics beneath the map remain frozen**: `~14.0 km`, `~35 mins`, `₹340`, `₹210 (Save ~38%)`, and map destination timestamp stays hardcoded at `"10:10"`.
  2. **No Date Picker**: Users can only choose `"HH:MM"` time (`09:30`); there is no calendar date selector (commutes cannot be scheduled for tomorrow or future dates).
  3. **No Custom Location / Map-Pin Selection**: Users cannot search streets, type custom Mumbai neighborhoods with geocoding, drop a pin on the map, or click `"Use Current Location"`.
  4. **Ignored Constraints in Backend Matching**: `luggage` (`"Large Suitcase"`) and `accessibility_needed` (`true`) are persisted on request creation (`POST /trips/requests`) but completely ignored during match generation and vehicle filtering (`Mini` vs `SUV`).
  5. **Range Boundary Mismatch**: Frontend slider allows `maxDetourKm` `1.0–8.0` km and `timeWindowMins` `5–45` mins, whereas `schemas.py` allows `0.5–10.0` km and `5–60` mins.

---

## 6. MATCHING USER EXPERIENCE (`/matches`)

- **Confirmed Flow**: Reads `?request_id=` (via `/book`), `?pickup=&dropoff=` (via Overview), or falls back to `GET /matches` -> runs client sorting (`score`, `fare`, `time`, `detour`), category filter (`all`, `sedan`, `suv`, `mini`), and max detour dropdown (`≤ 2.0` to `Any`).
- **Confirmed Issues**:
  1. **Overview Quick Search Passes Incomplete Preferences**: Searching from Home routes via query params (`?pickup=...&dropoff=...&time=...&passengers=...`), which bypasses creating a `passenger_requests` row and hits `custom_request` without validating `pickup !== dropoff`.
  2. **Mocked Matching Pool**: Displays fictional demo co-passengers (`Aarav Mehta`, `Sneha Kulkarni`, etc.) from backend memory rather than real users.
  3. **No Reject / Hide Flow in UI**: `RideCard.tsx` and `RideDetailsModal.tsx` expose only `"View Route & Stops"` and `"Accept Ride"`. Users cannot decline unsuitable proposals even though `api.rejectMatch` and `POST /matches/{id}/reject` exist.
  4. **No Offer Expiry / Refresh Feedback**: Backend match state is volatile (`CACHE_MATCHES`); UI gives no TTL timer or pre-accept expiry check, so clicking Accept after a backend reload fails abruptly with `404 Match offer is no longer valid`.
  5. **Non-Descriptive Modal Text on Policy**: `RideDetailsModal` (L234) promises *"The matching engine will automatically rebalance co-passengers"* on cancellation, which is **not implemented** on the backend.

---

## 7. TRIP MANAGEMENT (`/trips`)

- **Confirmed Flow**: Segmented tabs (`Upcoming`, `Completed`, `Cancelled`) with count pills, trip card header (`trip.id`, schedule, status pill), driver info, fare summary, `"View Details"` modal (rendering `SchematicRouteMap`), and `"Cancel Trip"` modal ([`CancelTripModal.tsx`](file:///c:/Avishkar%20Project/frontend/src/components/CancelTripModal.tsx)).
- **Confirmed Gaps & Inconsistencies**:
  1. **No Live / Active Trip Lifecycle UI**: There is no `"In Progress"` tab or state, no live cab tracking simulation inside My Trips (the drive playback button exists *inside* `RealLeafletMap` toolbar when viewing the Route Details modal, disconnected from real ride progress), and no button/flow to mark an upcoming trip as `"Completed"`.
  2. **Shared `'usr_anonymous'` Demo Side-Effects**: Seeded trips (`ROV-UP714`, `ROV-CP209`) are visible to every logged-in commuter; cancelling `ROV-UP714` mutates shared database state for all non-admin accounts.
  3. **Empty Co-Passenger Privacy/Interaction**: `co_passengers_json` stored on confirmed trips is **never rendered** on trip cards or the `Trip Route Details Modal` in `trips/page.tsx`! Passengers viewing their confirmed ride in `My Trips` can only see `driver_name`, NOT who they are sharing the cab with (`co_passengers_json` goes unused in `/trips`!).
  4. **Fixed Cancellation Reasons**: `CancelTripModal.tsx` forces 4 hardcoded `<select>` strings with no free-text `"Other"` input.

---

## 8. MAPS, ROUTES & LOCATION EXPERIENCE ([`RealLeafletMap.tsx`](file:///c:/Avishkar%20Project/frontend/src/components/RealLeafletMap.tsx))

- **Confirmed Strengths**:
  - SSR-safe dynamic loading via `next/dynamic({ ssr: false })` with fallback loader card in `SchematicRouteMap.tsx`.
  - Real road geometry snapped via OSRM (`router.project-osrm.org/route/v1/driving/...`) using `AbortController` 2600ms timeout and 3-layer Esri/OSM HOT basemap switcher.
- **Confirmed Defects & Reliability Risks**:
  1. **Silent OSRM Failure & Discarded Distance/Duration**: When OSRM fails or aborts after 2.6s, `RealLeafletMap` renders synthetic sine arcs (`fallbackPoints`, L153) **with zero warning badge**, AND it discards real driving distance/duration returned by OSRM even when OSRM succeeds!
  2. **Legal Attribution Disabled (L189)**: `attributionControl: false` strips mandatory copyright attribution from Esri and Humanitarian OpenStreetMap tile layers.
  3. **Car Simulation State & 60fps Re-Render Bugs (L426–486)**:
     - Changing `pickup`/`dropoff` on `/book` does **not clear or reposition `carMarkerRef.current`** if simulation was previously run.
     - Calling `setSimProgress(...)` on every `requestAnimationFrame` triggers ~60 React component re-renders per second.
     - `isSimulating` effect captures initial `simProgress` and only resets cleanly at `100%`.
  4. **Dependency Check Fragility (L168)**: `useEffect` dependency uses `JSON.stringify(validStops.map(...))` without memoization, while `validStops` creates a new array reference on every render (also triggering extra `validStops` marker cleanup/recreation whenever `setSimProgress` re-renders the component at 60 FPS during car simulation!! Look at line 414: `useEffect(..., [mapReady, validStops])` runs **every single animation frame** when `isSimulating` is true because `validStops` isn't wrapped in `useMemo`!).
  5. **Tooltip Crowding**: Permanent Leaflet tooltips (`permanent: true`, `white-space: nowrap`) collide vertically on nearby stops or narrow screens (`< 400px`).

---

## 9. FARE & BOOKING EXPERIENCE

- **Match Offers (`/matches`)**: Individual passenger fares (`user_pooled_fare`, `user_solo_fare`, `savings_amount`, `total_pooled_fare`) reflect real backend math from `fare_calculator.py` with verified zero-penny reconciliation.
- **Granular Co-Rider Split Dropped in UI**: While `MatchCandidate.fare_summary.passenger_breakdowns` returns per-passenger breakdown math, neither `RideCard.tsx` nor `RideDetailsModal.tsx` displays the co-rider's fare share (`"Sum of shares = ₹..."` is stated as text in `RideDetailsModal` L221 without rendering the line-item itemized split!).
- **No Checkout / Payment Integration**: Explicitly marked as demo fares (`"No real payment will be collected"`). Missing wallet, UPI/Razorpay/Stripe checkout, invoice PDF download, and cancellation fee logic for commercial readiness.

---

## 10. ADMIN & ANALYTICS (`/admin`)

- **Protection Confirmed**: Protected frontend-side by `<AuthGuard requireAdmin>` and backend-side by `Depends(get_current_admin)` on both `GET /analytics/summary` and `POST /analytics/demo/reset`.
- **Confirmed Gaps**:
  1. **Silent Mock Fallbacks During Null State**: While loading (`loading === true`), the KPI grid immediately renders fallback literals (`{data?.total_requests || 14}`, `{data?.average_fare_reduction_pct || 38.2}%`, etc.) instead of a loading state!
  2. **Simulated Data Presented as "Live Metrics"**: Sidebar badge says `"Live Metrics"`, yet backend returns hardcoded comparison arrays, CO2 savings (`46.8 vs 27.4 kg`), and time-window series rather than real database queries.
  3. **Incomplete Admin Console**: Lacks user management, driver onboarding/approval, trip intervention/reassignment, live fleet monitoring, and audit log viewing.

---

## 11. UI/UX QUALITY & ACCESSIBILITY AUDIT

- **Strengths**: Clean White/Sage/Beige visual language, smooth card spacing, clear match score and savings badges, intuitive 2-step OTP digit boxes with paste support.
- **Confirmed UX & Accessibility Issues**:
  1. **Missing Dialog ARIA & Keyboard Dismissal**: `RideDetailsModal.tsx`, `CancelTripModal.tsx`, and the details modal in `trips/page.tsx` lack `role="dialog"`, `aria-modal="true"`, `Escape` key closing, focus trapping, and accessible `aria-label` on `CancelTripModal`/`trips` close buttons (`✕`).
  2. **Unlabeled Icon-Only Controls & Form Inputs**: `login/signup` OTP digit `<input>` boxes have no `aria-label` (e.g., `"Digit 1 of 6"`) for screen readers; sidebar icon-only buttons rely only on HTML `title` instead of visible text or ARIA labels.
  3. **WCAG Contrast Borderline Tokens**: Micro-labels using `#7A8D80`, `#7B8E81`, and `#6A7E71` on `#F8FAF9` / `#FFFFFF` fall below the 4.5:1 WCAG AA threshold for small text (`10px–11px`), and placeholder/light-beige pill text `#C2AC99` chart strokes have low contrast against `#FFFFFF`.
  4. **Inline Field Validation Incomplete**: On `/book`, errors only render at the top form alert rather than highlighting the problematic field border (`pickupId` / `dropoffId`).
  5. **No Global Toast System / Confirmation State Persistence**: Action notices auto-hide after `4000ms` via uncleaned `setTimeout` calls inside handlers (`trips/page.tsx` L59, `matches/page.tsx` L125) that could fire after component unmount.

---

## 12. MOBILE RESPONSIVENESS AUDIT (CODE INSPECTION)

- **Responsive Breakpoints (`globals.css`, Tailwind grid)**: Layout adapts well across `grid-cols-1`, `sm:`, `md:`, and `lg:` breakpoints; `overflow-x-hidden` prevents page-wide horizontal scrollbars.
- **Confirmed Mobile Layout Risks**:
  1. **Map Overlay Crowding (`< 400px`)**: Top HUD overlay in `RealLeafletMap.tsx` contains 2 flex groups ("Mumbai Corridor" pill + 3 full-text layer buttons + Maximize button) that wrap onto multiple lines and cover top map markers on 320px–375px viewports.
  2. **Bottom Mobile Nav Label Clipping & Padding**: `max-w-[55px]` truncates `"Find Matches"`, and `<main>` bottom padding (`pb-12`) can tuck bottom content close to the sticky `fixed bottom-0` nav bar on short screens.
  3. **Luggage & Comparison 3-Column Squeeze (`< 360px`)**: `grid-cols-3` in `book/page.tsx` L333 (`"Cabin Bag (1 bag)"`) and `RideDetailsModal.tsx` L200 forces tight 3-column wrapping on 320px phones.
  4. **Chart X-Axis Label Overlap**: `admin/page.tsx` AreaChart/LineChart uses non-angled, non-abbreviated X-axis categories (`"Bandra ➔ Powai"` / `"08:00 - 08:30"`), causing text collision under `400px` width.
  5. **Interactive Map Control Sizing**: Layer pills (`py-1 px-2.5 text-[11px]`) and Recharts tabs fall under ~28–32px height, below the recommended 44–48px mobile tap target size.

---

## 13. APPLICATION READINESS AUDIT (PWA / WINDOWS / ANDROID / IOS)

| Criterion | Current Observed Status | Readiness | Gap Summary |
| :--- | :--- | :---: | :--- |
| **Web App Manifest** | Absent (`frontend/public/` checked) | **0%** | Missing `manifest.json` / `app/manifest.ts` (`name`, `short_name`, `display: "standalone"`, `start_url`, `theme_color`, `background_color`). |
| **App Icons & Splash Assets** | Only `src/app/favicon.ico` + default Next template SVGs (`next.svg`, `vercel.svg`, etc.) | **0%** | Missing PNG icons (`192x192`, `512x512`, `maskable`, Apple `180x180`). |
| **Service Worker & Offline Caching** | Absent | **0%** | No offline page, no static asset/tile caching, fails when offline except static `getLocations()` array. |
| **Next.js Config for Packaging** | Default Turbopack + `rewrites` to `127.0.0.1:8000` (`next.config.ts`) | **Partial** | `rewrites` assumes localhost backend unless `NEXT_PUBLIC_API_URL` targets hosted HTTPS API; `output: "export"` cannot be used cleanly without replacing `rewrites` (fine if hosted as SSR/Vercel + PWA or Capacitor server URL). |
| **Unused Heavy Bundles / Assets** | Unused `three` + `Car3DViewer.tsx` + `/public/draco/*` (1.7 MB) + duplicate `/cars/*.jpg` & `_clean.png` | **Bloat** | ~7+ MB of unreferenced static assets and Three.js libraries sit in repo. Cleaning unused assets drastically improves mobile install speed. |
| **Viewport / Meta Setup** | Basic `title`, `description`, `icon` in `layout.tsx` | **Partial** | Missing `manifest`, `themeColor`, `appleWebApp` metadata for iOS/Android standalone framing. |

---

## 14. COMPLETE FEATURE-STATUS TABLE

| Feature | Classification | Codebase Evidence |
| :--- | :---: | :--- |
| Interactive Leaflet Map & OSRM Road Geometry | **FULLY FUNCTIONAL** | [`RealLeafletMap.tsx`](file:///c:/Avishkar%20Project/frontend/src/components/RealLeafletMap.tsx) fetches live OSRM GeoJSON polylines & switches Esri/OSM layers |
| Corridor Direction & Detour Mathematical Matching | **FULLY FUNCTIONAL** | [`matcher.py`](file:///c:/Avishkar%20Project/backend/app/engine/matcher.py), [`geo.py`](file:///c:/Avishkar%20Project/backend/app/engine/geo.py) (unit-tested algorithm) |
| Transparent Reconciled Fare Split Calculation | **FULLY FUNCTIONAL** | [`fare_calculator.py`](file:///c:/Avishkar%20Project/backend/app/engine/fare_calculator.py) computes & verifies exact sum invariant |
| JWT Session Issuance, Validation & `AuthGuard` | **FULLY FUNCTIONAL** | [`auth_jwt.py`](file:///c:/Avishkar%20Project/backend/app/auth_jwt.py), [`AuthContext.tsx`](file:///c:/Avishkar%20Project/frontend/src/context/AuthContext.tsx), [`AuthGuard.tsx`](file:///c:/Avishkar%20Project/frontend/src/components/AuthGuard.tsx) |
| Responsive Theme, Sidebar & Mobile Drawer | **FULLY FUNCTIONAL** | [`Navigation.tsx`](file:///c:/Avishkar%20Project/frontend/src/components/Navigation.tsx), [`globals.css`](file:///c:/Avishkar%20Project/frontend/src/app/globals.css) |
| User Login & Signup via Email OTP | **PARTIALLY FUNCTIONAL** | [`login/page.tsx`](file:///c:/Avishkar%20Project/frontend/src/app/login/page.tsx), [`auth.py`](file:///c:/Avishkar%20Project/backend/app/routers/auth.py) — Backend flow passes tests, but blocks unconfigured local onboarding unless SMTP or `ALLOW_DEV_CONSOLE_OTP` is set |
| Ride Request Creation (`/book`) | **PARTIALLY FUNCTIONAL** | [`book/page.tsx`](file:///c:/Avishkar%20Project/frontend/src/app/book/page.tsx) persists to SQLite, but right-side metrics (`14.0 km`, `35 min`, `₹340`/`₹210`, `10:10`) are static mocks & luggage/accessibility are ignored |
| Shared Ride Matching (`/matches`) | **PARTIALLY FUNCTIONAL** | [`matches/page.tsx`](file:///c:/Avishkar%20Project/frontend/src/app/matches/page.tsx) ranks & accepts matches, but matches only 14 mock profiles and exposes no Reject button (`rejectMatch` dead) |
| Trip Management (`/trips`) & Cancellation | **PARTIALLY FUNCTIONAL** | [`trips/page.tsx`](file:///c:/Avishkar%20Project/frontend/src/app/trips/page.tsx) lists/cancels trips, but lacks trip completion UI, ignores `co_passengers_json` in UI, and leaks shared `'usr_anonymous'` rows |
| Admin Dashboard Charts & Benchmarks (`/admin`) | **MOCKED / SIMULATED** | [`admin/page.tsx`](file:///c:/Avishkar%20Project/frontend/src/app/admin/page.tsx), [`analytics.py`](file:///c:/Avishkar%20Project/backend/app/routers/analytics.py) display fixed simulation benchmarks |
| Drive Route Animation (`Simulate Drive`) | **MOCKED / SIMULATED** | [`RealLeafletMap.tsx`](file:///c:/Avishkar%20Project/frontend/src/components/RealLeafletMap.tsx#L417-L486) animates an SVG icon locally (triggers 60fps marker rebuilds) |
| Home Interactive Fare Demonstrator | **MOCKED / SIMULATED** | [`page.tsx`](file:///c:/Avishkar%20Project/frontend/src/app/page.tsx#L258-L327) uses hardcoded `₹340` slider calculation |
| Quick Search Same-Location Validation (`/` -> `/matches`) | **BROKEN** | [`page.tsx`](file:///c:/Avishkar%20Project/frontend/src/app/page.tsx#L38-L41) & [`schemas.py`](file:///c:/Avishkar%20Project/backend/app/schemas.py#L28-L32) allow `CSMT -> CSMT` searches |
| Custom Street Address Search / Geocoding / GPS | **NOT IMPLEMENTED** | Only 14 static presets in [`locations.py`](file:///c:/Avishkar%20Project/backend/app/locations.py); zero geolocation or search API |
| Live Driver Tracking / Driver App / Push Alerts | **NOT IMPLEMENTED** | Zero WebSockets, zero driver login workflows, zero notifications |
| Real Payment Checkout & Invoices | **NOT IMPLEMENTED** | Demo disclaimer only; zero gateway integration |
| PWA Installability (Manifest, Icons, Service Worker) | **NOT IMPLEMENTED** | Verified absent in `frontend/public/` and `layout.tsx` |
| Procedural 3D Car Showcase (`Car3DViewer.tsx`) | **UNUSED / DEAD CODE** | Implemented in [`Car3DViewer.tsx`](file:///c:/Avishkar%20Project/frontend/src/components/Car3DViewer.tsx) (`three`) but never imported anywhere |

---

## 15. CRITICAL & HIGH-PRIORITY ISSUES

| ID | Issue Title | Severity | File / Component | Evidence & Impact | Recommended Solution | Priority | Status |
| :---: | :--- | :---: | :--- | :--- | :--- | :---: | :---: |
| **UX-01** | **Unconfigured OTP Local Onboarding Dead-End** | **CRITICAL** | [`login/page.tsx`](file:///c:/Avishkar%20Project/frontend/src/app/login/page.tsx), [`signup/page.tsx`](file:///c:/Avishkar%20Project/frontend/src/app/signup/page.tsx), `.env` | Without `SMTP_*` or `ALLOW_DEV_CONSOLE_OTP=true`, users see Step 2 PIN inputs with zero reachable code, blocking app entry. | Configure Mailtrap/SMTP in `.env`, document dev console flag clearly in UI banner when `ENVIRONMENT=development`, or add test-mode notice for judges. | **P0** | Confirmed |
| **FUNC-01** | **Matching Uses Hardcoded Mock Pool Instead of Live Users** | **CRITICAL** | [`matches/page.tsx`](file:///c:/Avishkar%20Project/frontend/src/app/matches/page.tsx), `matcher.py` | Real passengers booking rides never match with each other; match IDs collide after restarts (`404` on accept). | Integrate DB-backed multi-user matching & persisted `match_offers` (scheduled Day 3 build). | **P0** | Confirmed |
| **UX-02** | **Non-Admin Users Routed to Prominent `/admin` 403 Wall** | **HIGH** | [`Navigation.tsx`](file:///c:/Avishkar%20Project/frontend/src/components/Navigation.tsx#L29-L157), [`page.tsx`](file:///c:/Avishkar%20Project/frontend/src/app/page.tsx#L446), `login/page.tsx` | Links say `"Live Judge Dashboard"` / `"Admin & Analytics"`, yet clicking `"Competition Judge"` logs in as a non-admin who hits HTTP 403. | Hide `/admin` nav links when `user?.role !== "admin"` and align evaluator quick-fill or public benchmark preview accordingly. | **P1** | Confirmed |
| **FUNC-02** | **Static Hardcoded Preview Metrics on `/book`** | **HIGH** | [`book/page.tsx`](file:///c:/Avishkar%20Project/frontend/src/app/book/page.tsx#L395-L419) | Changing stops/times always displays `~14.0 km`, `~35 mins`, `₹340`/`₹210`, and `10:10` drop-off, misleading riders. | Compute Haversine/OSRM preview distance, duration, ETA, and solo/pooled estimate dynamically from selected pickup/drop/time. | **P1** | Confirmed |
| **PERF-01** | **60 FPS Map Pin Re-Creation During Drive Simulation** | **HIGH** | [`RealLeafletMap.tsx`](file:///c:/Avishkar%20Project/frontend/src/components/RealLeafletMap.tsx#L76-L475) | `setSimProgress` triggers 60Hz re-renders rebuilding un-memoized `validStops` and tearing down/rebuilding all Leaflet markers every animation frame; car marker isn't reset on route change. | Memoize `validStops` via `useMemo`, keep animation frame state in refs/CSS progress bar, and reset `carMarkerRef` cleanly on `routeCoordinates` change. | **P1** | Confirmed |
| **PWA-01** | **Zero PWA Manifest, Icons, or Service Worker** | **HIGH** | `frontend/public/`, [`layout.tsx`](file:///c:/Avishkar%20Project/frontend/src/app/layout.tsx) | Cannot be installed as standalone Windows, Android, or iOS web app (`0%` app installability). | Add `manifest.ts`/`manifest.json`, 192px/512px PNG icons, viewport/appleWebApp metadata, and offline service worker (Day 6). | **P1** | Confirmed |
| **FUNC-03** | **Quick Search Allows Identical Pickup & Drop-Off** | **HIGH** | [`page.tsx`](file:///c:/Avishkar%20Project/frontend/src/app/page.tsx#L38-L41), `schemas.py` | Quick search passes `csmt -> csmt` directly to `/matches` without error notice. | Enforce `pickup !== dropoff` check in `handleQuickSearch` + Pydantic `@model_validator`. | **P1** | Confirmed |

---

## 16. MEDIUM & LOW-PRIORITY ISSUES

| ID | Issue Title | Severity | Affected File / Component | Evidence & Recommendation | Priority | Status |
| :---: | :--- | :---: | :--- | :--- | :---: | :---: |
| **FUNC-04** | Unused `api.rejectMatch` & Missing Match Dismiss UI | **MEDIUM** | [`RideCard.tsx`](file:///c:/Avishkar%20Project/frontend/src/components/RideCard.tsx), [`api.ts`](file:///c:/Avishkar%20Project/frontend/src/services/api.ts#L126) | Add `"Decline"` action on cards so users can remove unwanted offers and update list reactively. | **P2** | Confirmed |
| **FUNC-05** | `co_passengers_json` Hidden in `My Trips` & No Complete/Rate UI | **MEDIUM** | [`trips/page.tsx`](file:///c:/Avishkar%20Project/frontend/src/app/trips/page.tsx) | Display co-passenger badges in `My Trips` details modal and add trip lifecycle completion/rating controls. | **P2** | Confirmed |
| **UX-03** | Unused OSRM Distance/Duration & Missing Fallback Notice | **MEDIUM** | [`RealLeafletMap.tsx`](file:///c:/Avishkar%20Project/frontend/src/components/RealLeafletMap.tsx#L130-L161) | Use real OSRM road distance/duration when fetched, and display `"Straight-line estimate"` badge if OSRM falls back. | **P2** | Confirmed |
| **A11Y-01** | Missing `role="dialog"`, `aria-modal`, `Escape` Close & OTP Labels | **MEDIUM** | [`RideDetailsModal.tsx`](file:///c:/Avishkar%20Project/frontend/src/components/RideDetailsModal.tsx), [`CancelTripModal.tsx`](file:///c:/Avishkar%20Project/frontend/src/components/CancelTripModal.tsx), `login/signup` | Add proper ARIA dialog semantics, `Escape` key listeners, focus return, and `aria-label` on OTP inputs & close buttons. | **P2** | Confirmed |
| **RESP-01** | Mobile Map Layer Controls Wrap & Bottom Nav Clipping (`< 380px`) | **MEDIUM** | [`RealLeafletMap.tsx`](file:///c:/Avishkar%20Project/frontend/src/components/RealLeafletMap.tsx#L539), [`Navigation.tsx`](file:///c:/Avishkar%20Project/frontend/src/components/Navigation.tsx#L309), `admin/page.tsx` | Use compact icon/select switcher on narrow screens, expand bottom padding (`pb-20` on `<main>`), shorten mobile tab labels (`"Matches"`), and angle narrow chart ticks. | **P2** | Confirmed |
| **LEGAL-01** | Leaflet `attributionControl: false` Hides Tile Copyright | **MEDIUM** | [`RealLeafletMap.tsx`](file:///c:/Avishkar%20Project/frontend/src/components/RealLeafletMap.tsx#L189) | Re-enable compact Leaflet attribution or render Esri/OSM credit bar inside map footer per tile license terms. | **P2** | Confirmed |
| **PERF-02** | Dead `Car3DViewer.tsx`, `three`, `/public/draco/*` & Duplicate Assets | **LOW** | [`Car3DViewer.tsx`](file:///c:/Avishkar%20Project/frontend/src/components/Car3DViewer.tsx), `package.json`, `frontend/public/` | Remove unreferenced 3D viewer, `draco/` WASM files (~1.7 MB), and unused `/cars/*.jpg` / `_clean.png` variants to reduce bundle/app weight. | **P3** | Confirmed |
| **A11Y-02** | Low Contrast Tokens (`#7A8D80` / `#6A7E71`) on Light Surfaces | **LOW** | [`page.tsx`](file:///c:/Avishkar%20Project/frontend/src/app/page.tsx), [`RideCard.tsx`](file:///c:/Avishkar%20Project/frontend/src/components/RideCard.tsx), [`globals.css`](file:///c:/Avishkar%20Project/frontend/src/app/globals.css) | Darken muted caption hex tokens (`#4F6355` minimum) for full WCAG AA 4.5:1 compliance. | **P3** | Confirmed |
| **UX-04** | Uncleaned Navigation `setTimeout` & Missing Skeletons on `/` / `/admin` | **LOW** | `matches/page.tsx`, `trips/page.tsx`, `admin/page.tsx` | Clear timers on unmount; render explicit loading skeletons on `/admin` instead of showing hardcoded `14` fallback before fetch resolves. | **P3** | Confirmed |

---

## 17 & 18. RECOMMENDED IMPROVEMENTS & IMPLEMENTATION PRIORITIES

1. **Immediate (Before Live User Testing)**:
   - Configure email verification delivery properly for dev evaluation vs production (Mailtrap/SMTP or dev console instruction).
   - Conditionally render `/admin` navigation controls based on `user?.role === "admin"`, and enforce `pickup !== dropoff` on Overview Quick Search.
   - Replace hardcoded `/book` preview values (`~14.0 km`, `35 min`, `₹340`, `10:10`) with live calculations synced to selected hubs & pickup time.
2. **Core Functionality Wiring (Linked to Day 3 Backend Plan)**:
   - Wire UI `"Decline"` action on `RideCard` -> `api.rejectMatch`, add date selection on `/book`, display itemized co-passenger info and fare splits in `RideDetailsModal` & `My Trips`, and add trip completion/feedback UI.
3. **Frontend Performance, Accessibility & Mobile Polish (Day 4–5 Build)**:
   - Memoize `validStops` and decouple animation progress in `RealLeafletMap.tsx`; re-enable tile attributions; add `role="dialog"` + `Escape` handling to modals + `aria-label` on OTP boxes; fix mobile bottom bar label truncation and map HUD wrapping.
   - Prune dead `Car3DViewer.tsx` / `draco/` / unused image duplicates.
4. **Application Conversion (Day 6)**:
   - Author Web App Manifest (`manifest.json`), generate 192px/512px maskable icons, register Service Worker for offline shell & cached itinerary availability, and test installation across Edge/Chrome (Windows), Android Chrome, and iOS Safari.

---

## 19. UNVERIFIED AREAS

Due to the strict read-only audit boundary (zero edits, zero automated headless browser execution), the following areas remain verified by source/CSS inspection rather than live rendered device screenshots after Day 2 changes:
- Exact pixel wrapping and visual overlap behavior on physical 320px/375px iOS Safari and Android Chrome screens (especially `RealLeafletMap` HUD pills and `admin/page.tsx` Recharts tooltips).
- Live keyboard Tab-order focus ring visibility across dark-to-light transitions in `globals.css`.
- Interactive latency and rate-limit behavior against `router.project-osrm.org` from external mobile networks.
