# ROVANA MOBILITY — MASTER IMPLEMENTATION BLUEPRINT
**Date:** November 25, 2026  
**Status:** Authoritative Day 5 Planning Blueprint (Planning Only — Zero Code Changes Executed)  
**Inputs Consolidated:** Current Codebase State + [`WEBSITE_AUDIT.md`](file:///c:/Avishkar%20Project/WEBSITE_AUDIT.md), [`SECURITY_FIX_LOG.md`](file:///c:/Avishkar%20Project/SECURITY_FIX_LOG.md), [`BACKEND_DATABASE_AUDIT.md`](file:///c:/Avishkar%20Project/BACKEND_DATABASE_AUDIT.md), [`FUNCTIONALITY_UX_AUDIT.md`](file:///c:/Avishkar%20Project/FUNCTIONALITY_UX_AUDIT.md)

---

## 1. EXECUTIVE SUMMARY

This blueprint defines the authoritative engineering roadmap for transforming **Rovana Mobility** from a partially hardened single-user prototype into a secure, reliable, multi-user, installable shared-cab application.

Across Days 1–4, four rigorous inspections established two crucial truths:
1. **Strong Foundation Worth Keeping**: Next.js 16.4 + React 19 + Tailwind CSS 4 UI (White / Sage Green / Warm Beige theme), Leaflet + keyless OSRM/Esri road mapping, FastAPI + SQLAlchemy, geometric corridor scoring (`geo.py`), reconciled fare allocation (`fare_calculator.py`), and Day 2's RFC 7519 JWT/OTP security layer are fundamentally sound and should **not** be rewritten.
2. **Core Structural Gaps Preventing Real Multi-User Operation**: Matching still queries 14 hardcoded dictionaries (`DEMO_PASSENGER_REQUESTS`) instead of SQLite rows; match candidates sit in volatile process RAM (`CACHE_MATCHES`, `LAST_RUN_MATCHES`); `confirmed_trips` merges vehicle dispatch and single-passenger fares into one un-normalized table with `PRAGMA foreign_keys = 0`; `/book` route previews are hardcoded; and Day 2 security left local onboarding without an out-of-band PIN retrieval setup when `.env` lacks SMTP config.

**Critical Timeline Reality Check**: With only **2 remaining implementation days (Day 6 & Day 7)** in the original 7-day target, **delivering full multi-hop (>2 riders) optimization, managed PostgreSQL migration, live driver portal/WebSockets, and native Play Store packaging simultaneously is unrealistic** and risks system instability. Instead, this plan defines:
- **Realistic 2-Day MVP Scope (Days 6–7)**: Secure, normalized multi-user SQLite (WAL + FK) backend, persistent DB match offers & real user-to-user 2-party ride pooling, dynamic UI & `/book` calculations, fixed map simulation & onboarding flow, and **1-click installable PWA** (Windows/Android/iOS Safari).
- **Extended V1 Scope (Days 8–10)**: PostgreSQL + PostGIS cutover, 3–4 party heuristic pooling, real SQL analytics, driver console, and optional Android TWA `.apk`.

---

## 2. CURRENT PROJECT STATE (VERIFIED POST-DAY 2)

| Layer | Functioning Components ✅ | Mocked / Prototype Components ⚠️ | Broken / Missing / Dead Components ❌ |
| :--- | :--- | :--- | :--- |
| **Frontend** | 8 Next.js App Router pages, TypeScript (`0` errors), cohesive design, sidebar & mobile drawer | Home benchmark cards (`85.7%`, `12.8 ms`), interactive `₹340` home slider | Dead [`Car3DViewer.tsx`](file:///c:/Avishkar%20Project/frontend/src/components/Car3DViewer.tsx) (`three`) + 1.7 MB `/public/draco/*`; missing `/admin` nav hiding; missing UI `Reject` action |
| **Backend** | FastAPI `/api/v1/*` router structure, Pydantic schemas, `utc` timestamps (`utcnow` eliminated in Day 2) | Sync `smtplib` fallback; in-memory `SIMULATION_STATE`; static `LOCATIONS` dict | No service layer; import-time DB init; missing `requirements.txt`; no trip-completion endpoint |
| **Database** | SQLite [`rovana.db`](file:///c:/Avishkar%20Project/backend/app/rovana.db) persists `users`, `email_verifications`, `passenger_requests`, `confirmed_trips` | `simulation_snapshots` table created (`0` rows, unused) | `PRAGMA foreign_keys=0`; `journal_mode=delete`; zero `FOREIGN KEY`s; missing indexes on `user_id`/`status`; single-rider flat trip table; no Alembic |
| **Authentication** | Pure-Python RFC 7519 HS256 JWT (`auth_jwt.py`), 60s rate limit (`429`), 5-attempt lockout, zero OTP API/log leak, `AuthGuard` | Demo quick-fill buttons on `/login` & `/signup` | Local evaluator OTP dead-end if neither SMTP nor `ALLOW_DEV_CONSOLE_OTP=true` is configured; `"Competition Judge"` is non-admin yet links point to `/admin`; JWT stored in `localStorage` |
| **APIs & Security** | Day 2 JWT & BOLA ownership checks enforced across `/trips`, `/matches`, `/analytics`, `/auth/me`, `/smtp-config`; sanitized `/smtp-status`; explicit `CORS_ORIGINS`; 11/11 tests pass | `/locations` static directory; `/matches` reads global `LAST_RUN_MATCHES` | Next.js `16.4.0` known security advisory (`next build` warning); shared `'usr_anonymous'` demo rows editable/cancellable by any user; plaintext OTP at rest |
| **Matching Engine** | Directional bearing alignment, pickup-before-dropoff TSP precedence, deterministic score | Paired exclusively against 14 fictional profiles in `mock_data.py` | Colliding non-unique `match_id` (`match_{idx}_{cand}`); volatile `CACHE_MATCHES` (`404` on restart); blocks 6-seat SUV (`> 4` check); midnight wrap bug; ignores luggage/accessibility |
| **Maps & Location** | Keyless OSRM road-snapped GeoJSON route rendering + 3-layer Esri/OSM map switcher | Local `Simulate Drive` SVG car animation; sine-arc fallback on OSRM timeout | `RealLeafletMap` `setSimProgress` causes 60 FPS pin re-creation; discards OSRM distance/duration; hides tile attribution (`attributionControl: false`); no geocoding/GPS |
| **Fare Calculator** | Exact integer penny reconciliation (`sum == total`) & proportional detour rebates | Demo fare disclaimers; hardcoded `~14 km / ₹340 / ₹210` on `/book` preview | Granular `passenger_breakdowns` dropped upon `accept_match`; `distance_km` saved as `detour + 10.0` |
| **Admin** | Role-gated (`get_current_admin` + `AuthGuard requireAdmin`) | All KPIs, Wave charts & comparison tables return static/mock values | Fallback literals shown while loading (`|| 14`); zero user/driver moderation tools |
| **App Packaging** | Responsive desktop sidebar & mobile drawer | Next.js standalone dev server | `0%` PWA readiness: zero `manifest.webmanifest`, zero 192px/512px PNG icons, zero Service Worker |

### Audit Conflicts & Stale Findings Reconciled
1. **Day 1 Audit (`WEBSITE_AUDIT.md`) Items Already Resolved on Day 2 (Excluded from Open Critical Backlog)**: Plaintext OTP HTTP leak (`SEC-01`), missing JWT middleware (`SEC-02`), open `/auth/smtp-config` (`SEC-03`), missing Git repo (`DEV-01`), predictable `random.randint` OTP (`SEC-05`), wildcard CORS (`*`), missing `user_id`/`role` columns (`models.py`), and `datetime.utcnow()` warnings are **confirmed fixed**.
2. **Stale Conversation Claims Rejected Against Actual Source Code**:
   - *Earlier summary mention of WebSocket (`ws://localhost:8000/ws/tracking`)*: Verified **non-existent** in repository source.
   - *Day 1 praise of live Three.js `Car3DViewer.tsx`*: Verified **dead unimported code** replaced by `VehiclePhoto.tsx` PNGs.

---

## 3. CONSOLIDATED PROBLEM LIST (DEDUPLICATED)

| ID | Title | Severity | Area | Root Cause | User / Technical Impact | Solution | Deps | Priority |
| :--- | :--- | :---: | :--- | :--- | :--- | :--- | :--- | :---: |
| **PROB-01** | **Matching Engine Ignores Live DB Requests** | **CRITICAL** | `engine/matcher.py`, `routers/matches.py` | Engine reads `DEMO_PASSENGER_REQUESTS` instead of SQLite `passenger_requests`. | Real users never match with each other; platform cannot pool live riders. | Query active DB `passenger_requests` in `MatchingService`; use mock pool only as dev seed. | PROB-03 | **P0** |
| **PROB-02** | **Denormalized Single-User Trip Table** | **CRITICAL** | `models.py` (`ConfirmedTripModel`) | Dispatch & vehicle columns mixed with single-user fare/stop JSON on 1 row. | Impossible for multiple real users to join the same cab or cancel seats independently. | Normalize into `trips`, `trip_bookings`, `trip_stops`, `drivers`, `vehicles`. | PROB-05 | **P0** |
| **PROB-03** | **Volatile RAM Match Cache & Cross-User Leak** | **CRITICAL** | `routers/matches.py` (`CACHE_MATCHES`, `LAST_RUN_MATCHES`) | Candidates stored in process dict with colliding `match_{idx}_{cand}` IDs. | `404` on accept after restart; User B sees User A's search via `GET /matches`. | Persist `match_offers` table with UUID PK, `requester_id`, `expires_at` TTL. | PROB-05 | **P0** |
| **PROB-04** | **Unconfigured Local OTP Dead-End & Admin Nav Trap** | **CRITICAL** | `login/page.tsx`, `signup/page.tsx`, `Navigation.tsx` | Missing `.env` SMTP/dev notice + `"Live Judge Dashboard"` shown to commuters. | Local evaluators hit Step 2 with no OTP or click Judge link into `403`. | Document dev SMTP/Mailtrap + explicit dev test workflow; hide `/admin` nav from non-admins. | None | **P0** |
| **PROB-05** | **Missing SQLite FK Constraints, WAL & Migrations** | **HIGH** | `database.py`, `rovana.db`, no `alembic/` | `PRAGMA foreign_keys=0`, `journal_mode=delete`, ad-hoc `ALTER` without indexes. | Orphan rows, full-table scans on `user_id`, `SQLITE_BUSY` risk, schema drift. | Enable FK+WAL event hook in `database.py`, initialize **Alembic**, add indexes. | None | **P1** |
| **PROB-06** | **Broken Request ↔ Trip Atomic State Transitions** | **HIGH** | `routers/matches.py`, `routers/trips.py` | `accept_match` sets dummy `request_id`, leaves request `"active"`, uses `detour+10.0`. | Duplicate bookings possible; stale requests never close; wrong distance saved. | Pass real `request_id`, update request + reserve seats transactionally; add completion API. | PROB-02, PROB-03 | **P1** |
| **PROB-07** | **Shared `'usr_anonymous'` Cross-User Mutation** | **HIGH** | `main.py`, `routers/trips.py` | Any commuter can cancel `'usr_anonymous'` seed trips. | Commuter A cancels demo trips visible to Commuter B. | Clone read-only template trips per new user or scope trips strictly `trip_bookings.user_id == me`. | PROB-02 | **P1** |
| **PROB-08** | **Matching Logic & Capacity Constraint Defects** | **HIGH** | `engine/matcher.py`, `engine/geo.py` | `> 4` hard-cap blocks SUV, `idx % 5` double-books drivers, midnight `abs()` fails, ignores luggage/accessibility. | Valid SUV/late-night matches dropped; driver double-booked; `luggage` checkbox ignored. | Check vehicle capacity dynamically, circular time window, driver conflict check, attribute filters. | PROB-01, PROB-02 | **P1** |
| **PROB-09** | **Static Hardcoded Preview & Same-Route Search Bug** | **HIGH** | `book/page.tsx`, `page.tsx`, `schemas.py` | `/book` preview hardcodes `14 km / 35 min / ₹340`; `/` allows `csmt -> csmt`; no-op validator. | Users see false fares/times regardless of selected route; zero-distance searches run. | Compute live preview via Haversine helper; enforce Pydantic `@model_validator` `pickup != drop`. | None | **P1** |
| **PROB-10** | **Next.js `16.4.0` Advisory & Missing `requirements.txt`** | **HIGH** | `frontend/package.json`, `backend/` | Build flagged security advisory in Next `16.4.0`; backend lacks dependency manifest. | Exposure to known Next.js CVE; non-reproducible Python environment. | Run user-approved `next upgrade`; generate pinned `backend/requirements.txt`. | User approval | **P1** |
| **PROB-11** | **Map 60 FPS Pin Rebuild, Attribution & Hidden Fallback** | **HIGH** | `RealLeafletMap.tsx` | `setSimProgress` causes 60Hz rebuilds of un-memoized `validStops`; `attributionControl: false`. | Animation jank; Esri/OSM license noncompliance; silent sine-arc fallback. | Memoize `validStops`, animate via ref, reset car marker, show attribution + fallback badge. | None | **P1** |
| **PROB-12** | **Zero PWA Manifest, Icons or Service Worker** | **HIGH** | `frontend/public/`, `layout.tsx` | Absent `manifest.webmanifest`, icons, and Service Worker registration. | Not installable on Windows, Android, or iOS as standalone app. | Add Next.js `app/manifest.ts`, PNG icon set, SW, offline fallback page. | PROB-10 | **P1** |
| **PROB-13** | **Plaintext OTP at Rest & Blocking Sync SMTP** | **MEDIUM** | `models.py`, `mailer.py`, `auth.py` | OTP stored unhashed in SQLite; `smtplib` blocks request thread up to 8s. | DB leak exposes active PINs; SMTP lag freezes API workers. | Store HMAC/SHA-256 hash of OTP; send email via FastAPI `BackgroundTasks`. | PROB-05 | **P2** |
| **PROB-14** | **Unwired `rejectMatch`, Hidden Co-Passengers & Unused Assets** | **MEDIUM** | `RideCard.tsx`, `trips/page.tsx`, `Car3DViewer.tsx`, `public/draco/` | No UI button for `rejectMatch`; `co_passengers_json` unused in `/trips`; dead 7MB assets. | Cannot dismiss unwanted rides; riders don't see co-riders in My Trips; bloated app size. | Wire Decline button, show co-rider chips, remove `Car3DViewer`/`three`/`draco/` bloat. | PROB-03 | **P2** |
| **PROB-15** | **Modal Accessibility, Mobile Wrapping & Chart Contrast** | **MEDIUM** | Modals, `Navigation.tsx`, `admin/page.tsx`, `globals.css` | Missing `role="dialog"` / `Escape`; clipped `"Find M…"` tab; narrow map pill wrap; low-contrast muted hex. | Keyboard/screen-reader barriers; cramped `< 380px` mobile UI. | Add ARIA dialog/labels + `Escape` close; compact mobile tabs/map HUD; fix contrast tokens. | None | **P2** |
| **PROB-16** | **Static Admin Benchmarks & Missing App Profile/Driver UI** | **MEDIUM** | `analytics.py`, `admin/page.tsx` | Analytics adds counts onto static dicts (`SIMULATION_STATE`). | Admin metrics do not reflect real platform activity cleanly. | Aggregate real SQL `SUM`/`AVG`/`COUNT` queries & persist `simulation_snapshots`. | PROB-02 | **P3** |

### Residual Security Risks Tracked (Post-Day 2)
- `localStorage` JWT vulnerability to XSS (acceptable with React auto-escaping + CSP headers until moved to `HttpOnly` cookies under shared reverse-proxy domain).
- No IP-level distributed rate limiter yet (currently per-email DB cooldown protects OTP, but not global DDoS/credential stuffing).
- `POST /api/v1/auth/smtp-config` resets on restart (`ALLOW_RUNTIME_SMTP_CONFIG=false` safe default mitigates risk).

---

## 4. FINAL TECHNOLOGY DECISIONS

| Technology | Decision | Justification, Trade-off & Migration Cost | MVP vs Deferred |
| :--- | :---: | :--- | :---: |
| **Next.js 16 + React 19 + Tailwind CSS 4** | **RETAIN + SECURITY UPGRADE** | High velocity, Turbopack performance, preserves White/Sage/Beige UI cleanly. Upgrade `next` (`next upgrade --agent=security`) with user permission to clear CVE warning. Cost: Low. | **MVP** |
| **Three.js + `Car3DViewer.tsx` + `public/draco/*`** | **REMOVE** | Verified dead unused code (~7 MB asset/dependency bloat); `VehiclePhoto.tsx` crisp cutouts load 10x faster on mobile. Cost: Near-zero. | **MVP** |
| **Leaflet + Esri / OSM HOT + OSRM** | **RETAIN + OPTIMIZE** | Keyless, `$0` API billing. Memoize map pins, restore legal attributions, optionally cache OSRM polylines in backend DB on route confirmation. Cost: Low. | **MVP** |
| **FastAPI + Pydantic v2 + Uvicorn** | **RETAIN + REFACTOR** | Keep FastAPI & `/api/v1`; extract Service + Repository layers, replace `class Config:` with `ConfigDict`, add `lifespan`, generate `requirements.txt`. Cost: Medium. | **MVP** |
| **SQLAlchemy 2.x ORM** | **RETAIN + UPGRADE** | Migrate legacy `declarative_base()` to `DeclarativeBase` and enable `PRAGMA foreign_keys=ON` + `WAL`. Keeps DB-agnostic path open. Cost: Low. | **MVP** |
| **SQLite (`rovana.db`)** | **RETAIN FOR MVP** | Sufficient for single-node MVP with `WAL` + `busy_timeout=5000` + FK constraints. Zero DB hosting cost/ops overhead during 2-day push. | **MVP** |
| **PostgreSQL 16 (+ PostGIS)** | **DEFER TO EXTENDED V1** | Essential for multi-worker cloud deployments needing `SELECT FOR UPDATE` locking and geospatial R-trees. Provisioning & migration cutover is risky inside 48 hours. | **Deferred (Day 8)** |
| **Alembic Migrations** | **INTRODUCE (CRITICAL)** | Eliminates schema drift between `models.py` and DB DDL; makes Postgres cutover seamless later. Cost: Low (2 hours). | **MVP** |
| **Pure-Python RFC 7519 JWT (`auth_jwt.py`) + OTP** | **RETAIN + HARDEN** | Already tested and working without extra pip dependencies; add SHA-256 OTP hashing at rest. Keep `localStorage` for MVP (migrate to `HttpOnly` cookie under unified proxy in V1). | **MVP** |
| **FastAPI `BackgroundTasks` (vs Celery/Redis)** | **INTRODUCE (`BackgroundTasks`)** | Eliminates 8s blocking `smtplib` wait during `/send-code` without deploying a Redis broker. Redis/Celery deferred until distributed scale. | **MVP** |
| **WebSockets / Realtime** | **DEFER (Use Polling for MVP)** | No WebSocket engine exists yet; building stateful WS pub/sub securely in 2 days invites bugs. Use focus/tab refetching or 15s lightweight polling on `My Trips` for MVP. | **Deferred (Day 9)** |
| **Progressive Web App (PWA)** | **INTRODUCE (PRIMARY APP PATH)** | Next.js `app/manifest.ts` + PNG icons + minimal Service Worker delivers installable desktop (Windows Chrome/Edge), Android, and iOS Safari apps in < 4 hours with `$0` store fees. | **MVP** |
| **Capacitor / TWA (Android `.apk`)** | **DEFER (Optional Day 8+)** | Once PWA Lighthouse score hits 100%, Google Bubblewrap (TWA) can wrap the live HTTPS domain into a Play Store `.aab`/`.apk` in 1 day. Native iOS requires macOS/Xcode/$99 fee. | **Deferred** |
| **Hosting (Vercel + Render / Railway)** | **RECOMMENDED DEPLOY** | Frontend SSR/PWA on Vercel (`$0` Hobby, automatic HTTPS required for PWA); FastAPI + persistent SQLite disk (or Render/Railway volume) for backend. | **MVP (Day 7)** |

---

## 5. PROPOSED BACKEND ARCHITECTURE

Refactor `backend/app/` from route-heavy procedural files into a clean **Router → Service → Repository → Engine** pattern without breaking `/api/v1` API contracts:

- **`core/`**: `config.py` (centralized `.env` validation for `JWT_SECRET_KEY`, `CORS_ORIGINS`, `ADMIN_EMAILS`, `SMTP_*`), `security.py` (JWT & OTP hashing helpers, ownership assertions), `logging.py`.
- **`db/`**: `session.py` (`WAL` + `foreign_keys=ON` SQLite engine listener + `lifespan` integration), `base.py` (`DeclarativeBase`), Alembic `alembic/` migrations, explicit `seed.py` (never mutates live data inside production import).
- **`repositories/`**: Encapsulates all SQLAlchemy CRUD, indexed queries, and explicit transaction commits/rollbacks.
- **`services/`**: `AuthService`, `MatchingService`, `TripService`, `AnalyticsService`, `MailService` (dispatches SMTP via `BackgroundTasks`).
- **`engine/`**: Stateless geometric & financial algorithms (`geo.py`, `fare_calculator.py`, enhanced `matcher.py` operating strictly on injected candidate dataclasses rather than importing `mock_data.py`).
- **`routers/`**: Thin HTTP validation, `Depends(...)` security checks, delegating 100% of business state changes to Services.

---

## 6. FINAL DATABASE DESIGN

Designed specifically for Rovana's shared-cab workflow without unneeded table bloat (audit trails/notifications omitted until V1 scale):

1. **`users`**:
   - *Columns*: `id` (PK), `email` (Unique index), `full_name`, `phone`, `role` (`'commuter' | 'driver' | 'admin'`), `is_verified`, `is_active`, `created_at`, `updated_at`.
2. **`email_verifications`**:
   - *Columns*: `id` (PK), `email` (Indexed), `code_hash` (`SHA-256` + salt), `verification_type`, `attempts`, `max_attempts`, `is_used`, `delivery_status`, `expires_at` (`DateTime(timezone=True)`), `created_at`.
   - *Index*: Composite `(email, is_used, created_at)`.
3. **`locations`**:
   - *Columns*: `id` (PK), `name`, `category`, `lat`, `lng`, `address`, `is_popular`. Replaces hardcoded `LOCATIONS` Python list while preserving fast seed population.
4. **`drivers` & `vehicles`**:
   - *`drivers`*: `id` (PK), `user_id` (Unique FK → `users.id`), `license_number`, `rating`, `total_trips`, `is_available`.
   - *`vehicles`*: `id` (PK), `driver_id` (FK → `drivers.id`), `category` (`Mini | Sedan | SUV`), `model`, `plate_number` (Unique), `seat_capacity` (`4 | 6`), `luggage_capacity` (`2 | 3 | 5`), `wheelchair_accessible` (`Boolean`), `fuel_type`, `image_url`.
5. **`passenger_requests`**:
   - *Columns*: `id` (PK), `user_id` (FK → `users.id`, Indexed), `pickup_location_id` (FK → `locations.id`), `drop_location_id` (FK → `locations.id`), `departure_dt_utc` (`DateTime(timezone=True)` — eliminates midnight string bugs!), `time_window_mins`, `seat_count`, `max_detour_km`, `luggage_tier` (`small | cabin | large`), `accessibility_needed`, `status` (`'active' | 'matched' | 'cancelled' | 'expired'`), `created_at`.
   - *Constraints & Indexes*: `CHECK (pickup_location_id != drop_location_id)`, composite index `(status, departure_dt_utc)`.
6. **`match_offers`** (Replaces volatile `CACHE_MATCHES` & `LAST_RUN_MATCHES`):
   - *Columns*: `id` (PK, UUID), `requester_id` (FK → `users.id`, Indexed), `requester_request_id` (FK → `passenger_requests.id`), `candidate_request_id` (FK → `passenger_requests.id`, Nullable if solo/anchor fallback), `target_trip_id` (FK → `trips.id`, Nullable — supports joining an existing upcoming trip!), `vehicle_id` (FK → `vehicles.id`), `match_score`, `overlap_pct`, `detour_km`, `pooled_distance_km`, `pooled_duration_min`, `estimated_user_solo_fare`, `estimated_user_pooled_fare`, `total_pooled_fare`, `stops_snapshot_json`, `status` (`'pending' | 'accepted' | 'rejected' | 'expired'`), `expires_at` (Indexed, +15m TTL), `created_at`.
7. **`trips`** (Shared Vehicle Journey Header — 1 row per physical cab ride):
   - *Columns*: `id` (PK `ROV-XXXXXX`), `driver_id` (FK → `drivers.id`), `vehicle_id` (FK → `vehicles.id`), `status` (`'upcoming' | 'in_progress' | 'completed' | 'cancelled'`), `total_seat_capacity`, `seats_occupied`, `total_distance_km`, `total_duration_min`, `total_pooled_fare`, `scheduled_start_utc`, `created_at`, `updated_at`.
   - *Constraints*: `CHECK (seats_occupied >= 0 AND seats_occupied <= total_seat_capacity)`.
8. **`trip_bookings`** (Junction enabling `1 Trip : N Commuters` + individual fares & cancellations):
   - *Columns*: `id` (PK), `trip_id` (FK → `trips.id`, Indexed), `user_id` (FK → `users.id`, Indexed), `request_id` (Unique FK → `passenger_requests.id`), `seats_booked`, `solo_fare_inr`, `pooled_fare_inr`, `savings_inr`, `savings_pct`, `status` (`'confirmed' | 'cancelled' | 'completed'`), `cancellation_reason`, `created_at`.
   - *Constraints*: `UNIQUE (trip_id, user_id)` prevents duplicate booking in same cab.
9. **`trip_stops`** (Replaces `stops_json` blob):
   - *Columns*: `id` (PK), `trip_id` (FK → `trips.id` CASCADE, Indexed), `booking_id` (FK → `trip_bookings.id`), `sequence_order`, `stop_type` (`'pickup' | 'dropoff'`), `location_name`, `lat`, `lng`, `eta_utc`, `status` (`'pending' | 'arrived' | 'completed'`).
10. **`fare_ledger`** (Optional lightweight audit ledger inside MVP if desired; `trip_bookings` holds core user shares cleanly for Day 6 MVP while `simulation_snapshots` holds benchmark runs).

### How This Solves Core Functional Requirements
- **Shared Multi-Passenger Rides & Seat Capacity**: Multiple `trip_bookings` link to one `trips.id`. When User B accepts an offer joining User A's upcoming cab (`target_trip_id`), `trips.seats_occupied` increments transactionally (`CHECK seats_occupied <= total_seat_capacity`), `trip_stops` updates sequence order, and both riders' `trip_bookings.pooled_fare_inr` recalculate accurately!
- **Partial Cancellation**: Cancelling User A's `trip_bookings` row marks User A `'cancelled'`, decrements `trips.seats_occupied`, frees User A's stops, and triggers fair recalculation (or cancels parent `trips` row cleanly only when `seats_occupied == 0`).
- **Transactional Consistency**: Single DB transaction updates `match_offers.status='accepted'`, `passenger_requests.status='matched'`, `trips.seats_occupied`, and inserts `trip_bookings` + `trip_stops` atomically.

---

## 7. FINAL MATCHING ENGINE DESIGN

Keep `MatchingEngine` **deterministic, explainable, and tailored to urban city scale (10–1,000 active requests)** without over-engineered ML models or brute-force $12!$ factorial explosions:

1. **Candidate Pool Sourcing**: Query SQLite/PostgreSQL for active `passenger_requests` (`status == 'active'`, `user_id != requester.user_id`, excluding expired departures) AND partially-filled `trips` (`status == 'upcoming'`, `seats_occupied < total_seat_capacity`) within `±max_window_mins`. (In development with `< 2` live DB users, optional `DEMO_SEEDS_ENABLED` flag may pre-populate DB `passenger_requests` rows belonging to demo commuter accounts rather than reading Python lists in memory!)
2. **Bidirectional Eligibility Checks**:
   - Origin != Destination (`lat/lng` distance >= `0.8` km).
   - **Symmetric & Midnight-Safe Time Compatibility**: Compare `datetime` UTC timestamps (`abs((c_dt - u_dt).total_seconds()) <= min(u_window, c_window) * 60 + 600`) — cleanly solves the `"23:55"` vs `"00:05"` wrap bug.
   - **Vehicle-Aware Capacity & Constraints**: Select candidate vehicle (`Mini`: 4 seats/small luggage; `Sedan`: 4 seats/cabin; `SUV`: 6 seats/large luggage) verifying `u_seats + c_seats <= vehicle.seat_capacity`, `luggage` tier compatibility, and `accessibility_needed <= vehicle.wheelchair_accessible`.
   - **Driver Conflict Check**: Verify assigned driver/vehicle has no overlapping `trips` within `scheduled_start_utc ± 45 min`.
3. **Corridor & Stop Sequencing**:
   - Check bearing alignment (`angle_diff <= 70°`) and route overlap (`>= 0.28`).
   - Run precedence-constrained sequence solver (`solve_optimal_sequence`) WITH explicit mid-route occupancy check (`onboard_seats <= vehicle.seat_capacity` at every leg). For 2-party (`4` stops, `24` perms) this runs in `< 0.5 ms`; for future 3–4 party pools (`> 6` stops), cap via greedy cheapest-insertion heuristic (`O(K^2)` instead of `O(K!)`).
   - Enforce bidirectional detour limit (`u_detour <= u_max_detour` AND `c_detour <= c_max_detour`).
4. **Reconciled Fare Calculation & Persistent Offer Issuance**:
   - Compute `calculate_fare_allocation` using real segment distances (`fare_summary.total_pooled_distance_km` — fixing the `detour + 10.0` bug!).
   - Persist `MatchOfferModel` rows scoped strictly to `requester_id` with unique UUID `id` and `expires_at = now + 15m`.
5. **Concurrent Acceptance Protection**:
   - On `POST /matches/{offer_id}/accept`: validate `offer.requester_id == current_user.id`, `offer.status == 'pending'`, `offer.expires_at > now`.
   - Inside atomic transaction (`BEGIN IMMEDIATE` on SQLite / `SELECT FOR UPDATE` on Postgres): verify `requester_request.status == 'active'` and `candidate_request.status == 'active'` (or `trip.seats_occupied + seats <= capacity`); update statuses to `'matched'`/`'accepted'`, mark sibling conflicting `match_offers` for the same request `'expired'`, and persist `Trip` + `TripBooking` + `TripStops`. If conflict detected, return `HTTP 409 Conflict` prompting user to refresh matches!

---

## 8. COMPLETE END-TO-END WORKFLOW

```
[1. Registration / Login] ──▶ Email validation ──▶ Rate limit (60s) ──▶ Hashed OTP saved + Background SMTP ──▶ Verify PIN (max 5 tries) ──▶ HS256 JWT issued
        │
        ▼ (Failure branches: 429 Cooldown, 400 Invalid/Expired/Locked PIN, AuthGuard redirect ?next=)
[2. Profile & Navigation] ──▶ GET /auth/me verifies JWT ──▶ Role-scoped nav (Commuters do not see Admin link)
        │
        ▼
[3. Ride Request Creation (/book)] ──▶ Live distance/ETA/fare preview updates as user selects Pickup, Drop, Date+Time, Passengers, Detour, Luggage, Accessibility ──▶ Validation (pickup != drop) ──▶ POST /trips/requests saves active DB row ──▶ Redirect /matches?request_id=...
        │
        ▼
[4. Matching & Offers (/matches)] ──▶ POST /matches/run queries active DB pool & partially filled trips ──▶ Persists 15-min TTL match_offers scoped to user ──▶ Renders sorted cards + Empty State (relax filters CTA)
        │
        ├──(User clicks Decline)──▶ POST /matches/{id}/reject marks offer 'rejected', removes card cleanly
        ├──(Offer expires > 15m or Conflict 409)──▶ Clear toast + 1-click "Refresh Live Matches"
        ▼(User clicks Accept)
[5. Atomic Trip Confirmation] ──▶ POST /matches/{id}/accept locks request + seats transactionally ──▶ Creates Trip + TripBooking + TripStops ──▶ Redirects to /trips
        │
        ▼
[6. Execution & Trip Management (/trips)] ──▶ Lists ONLY user's TripBookings (Upcoming / In Progress / Completed / Cancelled) ──▶ Details Modal renders stops, co-passengers, vehicle & itemized fare split
        │
        ├──(Cancel Upcoming Trip)──▶ POST /trips/{id}/cancel sets booking 'cancelled', frees seats, triggers parent trip update
        └──(Complete Trip)──▶ Driver/User completion endpoint transitions 'upcoming'/'in_progress' ──▶ 'completed' (archives to History tab)
```

---

## 9. FRONTEND IMPLEMENTATION PLAN (PRESERVING DESIGN THEME)

Keep the White / Sage Green / Warm Beige visual aesthetic (`globals.css`, glassmorphism cards, liquid CTA styles) unchanged; execute surgical functional, accessibility, and UX upgrades:

- **Auth & Role Navigation (`login/page.tsx`, `signup/page.tsx`, `Navigation.tsx`)**:
  - Extract shared `OtpVerificationStep` component to remove duplication between Login and Signup; add `aria-label="Digit N of 6"` on PIN inputs.
  - Display clear banner explaining verification setup (`SMTP active` vs `Local Dev mode — configure SMTP or dev env`).
  - Conditionally render `"Admin & Analytics"` sidebar/drawer links ONLY when `user?.role === "admin"`, preventing commuter 403 dead-ends.
- **Homepage (`page.tsx`) & Booking (`book/page.tsx`)**:
  - Add `pickup === dropoff` validation before submitting Quick Search on `/`.
  - Add schedule date selection (default today, up to +7 days) on `/book`; replace static `14 km / 35 min / ₹340 / ₹210 / 10:10` preview strings with live Haversine distance/duration/fare/ETA calculations synchronized with user selections; add field-level inline error border highlights.
- **Matches & Modals (`matches/page.tsx`, `RideCard.tsx`, `RideDetailsModal.tsx`)**:
  - Wire **"Decline"** button on `RideCard` to `api.rejectMatch(match.match_id)` and optimistically remove declined card.
  - Render itemized co-passenger share lines in `RideDetailsModal` (`fare_summary.passenger_breakdowns`), plus offer countdown / `409 Conflict` refresh CTA.
- **Trips (`trips/page.tsx`, `CancelTripModal.tsx`)**:
  - Render `co_passengers` names/hubs cleanly inside trip cards & details modal; add "Complete Journey" demo/simulation trigger for upcoming trips (so Upcoming → Completed lifecycle works end-to-end); allow custom cancellation reason text when `"Other"` is chosen.
- **Admin (`admin/page.tsx`)**:
  - Add clean loading skeleton when `loading === true` instead of flashing fallback numbers (`14` / `38.2%`). Display live SQL-aggregated metrics clearly alongside optional benchmark simulation controls.
- **Maps (`RealLeafletMap.tsx`)**:
  - Wrap `validStops` in `useMemo`, hold `simProgress` animation state in refs/progress-bar DOM ref to stop 60 FPS Leaflet marker teardown, reset `carMarkerRef` cleanly when stops change, use OSRM's real route `distance`/`duration` when returned, display non-intrusive `"Approx. arc fallback"` pill if OSRM times out, compact `< 400px` layer dropdown/pills, and re-enable compact Esri/OSM copyright attributions.
- **Mobile, A11y & Asset Cleanup**:
  - Add `role="dialog"`, `aria-modal="true"`, `Escape` handler, and `aria-label="Close"` to all 3 modals; fix bottom nav `"Matches"` text truncation and increase `<main>` bottom clearance (`pb-24 lg:pb-12`); darken `#7A8D80`/`#6A7E71` captions to `#4E6153` for WCAG AA contrast; delete dead [`Car3DViewer.tsx`](file:///c:/Avishkar%20Project/frontend/src/components/Car3DViewer.tsx), `three`, `@types/three`, and unused `/public/draco/*` (~1.7 MB) + unreferenced `.jpg` images.

---

## 10. APPLICATION CONVERSION PLAN (PWA FIRST)

- **Selected Route**: **Certified Installable Progressive Web App (PWA)** built natively inside Next.js 16 App Router (`$0`, zero app store bottlenecks, cross-platform across Windows/macOS Desktop + Android + iOS Safari).
- **Required Deliverables**:
  1. `frontend/src/app/manifest.ts` (or `public/manifest.webmanifest`): `name: "Rovana — Smart Shared Cabs"`, `short_name: "Rovana"`, `start_url: "/"`, `display: "standalone"`, `background_color: "#FAFBF9"`, `theme_color: "#47614F"`, `orientation: "portrait"`.
  2. Crisp PNG App Icons generated in `frontend/public/icons/`: `icon-192x192.png`, `icon-512x512.png`, `icon-maskable-512x512.png`, `apple-touch-icon.png` (`180x180`).
  3. Service Worker (`public/sw.js` + tiny client registration hook in `layout.tsx`): Cache-first for static Next bundles, icons, and offline shell (`/~offline`), Stale-While-Revalidate for location directory, **Network-Only** strictly enforced for `/api/v1/auth/*` and booking mutations (never cache sensitive JWT/OTP API traffic!).
  4. Root metadata in `layout.tsx`: `viewport`, `themeColor`, `appleWebApp: { capable: true, title: "Rovana", statusBarStyle: "default" }`.
- **Platform Behavior**:
  - **Windows / Desktop Chrome & Edge**: Address bar shows native `"Install Rovana"` button; opens in a borderless standalone desktop app window pinned to Taskbar.
  - **Android Chrome**: Fires native `"Install App"` WebAPK prompt; supports homescreen launch and offline trip/route viewing.
  - **iOS Safari**: Supports `"Add to Home Screen"` standalone viewport with branded touch icon. (Capacitor/TWA `.apk` packaging deferred cleanly post-MVP).

---

## 11. SECURITY IMPLEMENTATION PLAN

- **Verified Implemented (Day 2)**: HS256 JWT validation & expiry checks (`auth_jwt.py`), fail-safe missing `JWT_SECRET_KEY` crash guard, `secrets.randbelow` OTPs, zero OTP leaks in responses/default logs, 60s rate limit (`429`), 5-attempt lockout, single-use OTPs, BOLA ownership checks on `/trips`, `/matches`, `/analytics` admin RBAC, sanitized `/smtp-status`, explicit `CORS_ORIGINS`.
- **Priority Remaining Security Upgrades**:
  1. **Next.js Security Upgrade**: Upgrade `next@16.4.0` (with matching `eslint-config-next`) with user sign-off via `next upgrade` to eliminate known framework advisory.
  2. **Hash OTP Codes at Rest**: Replace plaintext `email_verifications.code` column with salted SHA-256 / HMAC digest (`hmac.new(JWT_SECRET_KEY, code, sha256)`).
  3. **Retire Shared `'usr_anonymous'` Access**: Prevent commuters from viewing or mutating unowned DB trip rows.
  4. **HTTPS / TLS Enforcement in Deployment**: Mandatory for PWA Service Worker registration & Bearer token transit protection (Vercel/Render automatic HTTPS).
  5. **Production CORS & Environment Guardrails**: Keep `ALLOW_RUNTIME_SMTP_CONFIG=false` and `ALLOW_DEV_CONSOLE_OTP=false` in production; add IP throttling middleware or proxy rate limits post-MVP; migrate `localStorage` JWT to `HttpOnly; Secure; SameSite=Lax` cookies once frontend & backend sit behind a single domain reverse proxy (post-MVP V1).

---

## 12. PRIORITIZED IMPLEMENTATION PHASES

| Phase | Name | Objectives & Core Tasks | Dependencies | Acceptance Gate & Est. Effort |
| :---: | :--- | :--- | :---: | :--- |
| **PHASE A** | **Critical Security & Environment Readiness** | Upgrade Next.js (approved), generate `requirements.txt`, enable SQLite `FK+WAL`, hash OTPs at rest, add dev verification notice / Mailtrap setup docs, remove `'usr_anonymous'` write sharing. | None | Zero Next.js build warnings; OTP hashed in DB; zero cross-user seed mutations. (*0.5 Day*) |
| **PHASE B** | **Database & Backend Architecture** | Init **Alembic**, migrate normalized schema (`locations`, `drivers`, `vehicles`, `passenger_requests`, `match_offers`, `trips`, `trip_bookings`, `trip_stops`), extract Services/Repos, move startup seeding to `lifespan`, offload SMTP to `BackgroundTasks`, add Pydantic validators. | Phase A | `alembic upgrade head` passes cleanly; `PRAGMA foreign_keys=1`; `WAL` active; indexes verified. (*1.0 Day*) |
| **PHASE C** | **Real Matching Engine & Trip Lifecycle** | Source pool from DB `passenger_requests` & open `trips`; fix SUV capacity/midnight wrap/distance calculation bugs; persist UUID `match_offers` (`15m` TTL); atomic `accept_match` (`409` conflict safe); wire `rejectMatch`, cancellation seat release, and trip `complete` endpoint. | Phase B | 2 real test users match each other, accept into shared `Trip`, view isolated `TripBooking`, cancel & free seat. (*1.0 Day*) |
| **PHASE D** | **Frontend Integration, UX & Accessibility** | Conditional `/admin` nav links, Home `pickup != drop` guard, live dynamic `/book` preview, Decline match UI button, co-passengers in `/trips` + complete button, live DB `/admin` stats + loading skeletons, fix map 60fps re-renders/attribution, modal ARIA/`Escape`, prune `three`/`draco/`. | Phase C (partial parallel) | `tsc --noEmit` clean; zero hardcoded `14 km/₹340` preview bugs; full mobile & a11y parity. (*1.0 Day*) |
| **PHASE E** | **Application Installability (PWA)** | Author `manifest.ts`, generate 192px/512px/180px icons, implement & register `sw.js` with offline fallback & Network-Only `/api/v1/auth`. | Phase D | Installs cleanly via Chrome/Edge `"Install App"` on Windows & Android with offline shell working. (*0.5 Day*) |
| **PHASE F** | **Testing, Deployment & Release** | Expand automated integration/concurrency/lifecycle test suite (`unittest` + API E2E), manual desktop/mobile viewport QA, deploy backend (Render/Railway) + frontend (Vercel), tag release commit. | Phase E | 100% tests pass against fresh DB; zero console errors; live HTTPS PWA verified. (*1.0 Day*) |

---

## 13 & 14 & 15. REALISTIC 2-DAY IMPLEMENTATION SCOPE VS EXTENDED TIMELINE

### Honest Engineering Assessment
Adding up Phases A–F equals **~5.0 focused implementation days**. Attempting all 6 phases (full Alembic normalized 9-table refactor + multi-hop >2 rider routing + full frontend refactor + PWA + cloud deploy + full QA) inside **only 2 days (Days 6–7)** is **unrealistic** and carries severe risk of half-finished migrations breaking a working competition prototype.

Therefore, we recommend a **Two-Tier Strategy**:

#### Option 1: Strict 2-Day Execution Scope (Days 6 & 7 — Realistic Solid MVP)
Focuses strictly on resolving P0 multi-user reliability, fixing obvious UX/map bugs, ensuring clean security, and achieving **PWA installability** on SQLite (deferring full Postgres/driver-portal/multi-hop routing cleanly):

- **DAY 6 — Core Multi-User DB Persistence, Real Matching MVP & Onboarding Fixes**:
  1. Run approved `next upgrade` + create `backend/requirements.txt` + configure SQLite `WAL` & `PRAGMA foreign_keys=ON`.
  2. Hash OTPs at rest; fix onboarding dev guidance & conditionally hide `/admin` links from non-admins; fix `/` Quick Search validation & Pydantic `pickup != drop` validator.
  3. Add minimal focused DB upgrades (via Alembic or safe SQLite rebuild): persist `match_offers` (`requester_id`, `expires_at` TTL) eliminating volatile `CACHE_MATCHES`/`LAST_RUN_MATCHES` 404s; link `confirmed_trips` cleanly to `trips` + `trip_bookings` (with real `request_id`, updating `passenger_requests.status = 'matched'`, isolating user rows without `'usr_anonymous'` shared writes).
  4. Wire `MatchingEngine` to search **active DB `passenger_requests`** (for real user-to-user 2-party matching, plus dev seed CLI script for mock commuters if desired), fix SUV `> 4` capacity bug, midnight time wrap, and real `distance_km`.
  5. Test multi-user request → match → accept → cancel via automated Python tests.

- **DAY 7 — Frontend Polish, PWA Conversion, Final Testing & Release**:
  1. Replace hardcoded `/book` preview metrics (`14 km / ₹340`) with live Haversine distance/ETA/fare estimates synced to inputs; wire UI `"Decline"` match button -> `rejectMatch`; render co-passengers + "Complete Trip" action in `/trips`; remove dead `Car3DViewer` / `draco/` assets.
  2. Fix `RealLeafletMap` 60 FPS animation re-renders, show Esri/OSM attribution + fallback badge; add `role="dialog"`/`Escape` to modals and fix `< 400px` bottom bar / map pill layout.
  3. Implement **PWA (`manifest.ts`, 192px/512px PNG icons, Service Worker + offline page)**.
  4. Execute full backend suite + `tsc --noEmit` + `next build` + manual E2E verification across desktop/mobile viewports + prepare deployment (or deploy HTTPS preview) + final commit approval.

#### Option 2: Recommended Extended Timeline (Days 8–10 — Complete Commercial V1)
Add **3 additional implementation days** after Day 7 if targeting commercial multi-user deployment rather than MVP demonstration:
- **Day 8**: PostgreSQL 16 (+ PostGIS) migration via Alembic + clean `Service`/`Repository` extraction + real SQL aggregated `/admin` charts & `BackgroundTasks` async SMTP.
- **Day 9**: Driver Portal MVP, conflict-free driver shift allocation, 3–4 party insertion matching optimization, and real `HttpOnly` cookie session proxy.
- **Day 10**: Production hosting provisioning (Vercel + managed Postgres + FastAPI container), Android TWA `.apk` build via Bubblewrap, load testing, and launch audit.

---

## 16. MEASURABLE MVP ACCEPTANCE CRITERIA

| Domain | Verification Criterion |
| :--- | :--- |
| **Authentication & Security** | Unauthenticated requests return `401`; cross-user access/cancellations return `403`; Next.js CVE upgraded; OTP hashed in DB and never leaked in API/logs; `ALLOW_RUNTIME_SMTP_CONFIG=false` in prod. |
| **User Ownership & Privacy** | User A sees ONLY User A's requests, match offers, and bookings (`GET /matches`, `GET /trips` never leak other users' data). |
| **Database Persistence & Consistency** | `PRAGMA foreign_keys=1` and `WAL` enabled; server restart preserves active `match_offers` and `trips` with zero `404` accept errors. |
| **Real Matching & Capacity** | Two distinct signed-in test users requesting overlapping corridors within time window successfully match each other; SUV matches 5–6 seats; midnight `23:55`↔`00:05` matches succeed. |
| **Atomic Acceptance & Cancellation** | Accepting an offer marks both requests `'matched'`, creates linked `Trip` + `TripBooking`, rejects duplicate concurrent accept (`409`); cancelling decrements seats & updates status cleanly. |
| **Fare Reconciliation** | `sum(passenger_breakdowns.pooled_fare) == total_pooled_fare` invariant holds across 100% of offers and confirmed bookings; `trip.distance_km` matches pooled distance. |
| **API Validation** | Identical `pickup == dropoff` rejected (`400`/`422`) on both `/` Quick Search and `POST /trips/requests` and `POST /matches/run`. |
| **Frontend Integration & Map** | `/book` dynamically updates distance, duration, ETA & solo/pooled estimates on input change; Decline removes card; `RealLeafletMap` simulation runs without rebuilding markers at 60 FPS and displays Esri/OSM credit. |
| **Mobile & Accessibility** | Zero horizontal overflow or truncated bottom bar labels on `360px`–`430px` viewports; all modals support `Escape` close + `role="dialog"`. |
| **Testing & PWA Installability** | 100% backend unit/integration/security tests pass; `tsc --noEmit` & `next build` exit `0`; Chrome/Edge confirms valid installable Web App Manifest & offline page. |

---

## 17. STRICT IMPLEMENTATION TASK SEQUENCE

Execute in exact dependency order (preserving working geo math, fare calculator, JWT core, OSRM map, and Recharts components):

1. **TASK-01** `[P0]` — *Pre-flight Upgrades & DB Guardrails*: User-approved `next upgrade`, pin `backend/requirements.txt`, enable SQLite `FK+WAL` in `database.py`, prune dead `Car3DViewer`/`three`/`draco/`. (**Test**: `next build` passes with zero advisory warnings; `PRAGMA foreign_keys` == `1`).
2. **TASK-02** `[P0]` — *Auth & Nav Polish*: Hash OTP at rest in `mailer.py`/`auth.py`, configure clear dev verification instructions/Mailtrap guide, conditionally hide `/admin` nav when `role !== 'admin'`, enforce `/` Quick Search + Pydantic `pickup != drop` validator. (**Test**: Auth tests verify hashed OTP & `422` on same-hub search).
3. **TASK-03** `[P0]` — *Alembic Baseline & Normalized Schema*: Initialize Alembic, create normalized tables (`locations`, `drivers`, `vehicles`, `passenger_requests`, `match_offers`, `trips`, `trip_bookings`, `trip_stops`), remove `'usr_anonymous'` shared write policy, migrate startup init/seed into `lifespan`. (**Test**: `alembic upgrade head` on clean DB succeeds cleanly).
4. **TASK-04** `[P0]` — *Real DB Matching & Offer Lifecycle*: Update `MatchingEngine` + create `MatchingService` querying active DB `passenger_requests`, fix SUV capacity (`<=6`), midnight wraparound, driver overlap, luggage/accessibility matching, save 15m TTL `match_offers`, wire `reject_match`. (**Test**: Unit & API test confirms User A and User B DB requests pair & respect constraints).
5. **TASK-05** `[P0]` — *Atomic Trip Confirmation, Completion & Cancellation*: Refactor `accept_match` (`409` concurrency check, marks request `'matched'`, stores real `total_pooled_distance_km`), add seat release on `cancel`, add `complete_trip` transition. (**Test**: Concurrent accept returns `409`; cancel updates booking & frees seats).
6. **TASK-06** `[P1]` — *Frontend Booking, Matches & Trips Integration*: Dynamic Haversine preview calculations on `/book`, Decline button on `RideCard`, co-passengers + itemized fares + Complete CTA in `/trips`, loading skeletons & live SQL queries on `/admin`. (**Test**: `tsc --noEmit` passes; browser E2E confirms dynamic updates & flows).
7. **TASK-07** `[P1]` — *Map Performance, Mobile & A11y Fixes*: Memoize `validStops` & optimize `Simulate Drive` animation loop, restore Esri/OSM credit bar + fallback notice, add dialog ARIA/`Escape` handling, fix mobile bottom nav & `< 400px` HUD controls. (**Test**: Mobile 360px & desktop 1440px visual check).
8. **TASK-08** `[P1]` — *PWA Conversion*: Create `app/manifest.ts`, 192px/512px/180px icons, Service Worker (`sw.js`) with Network-Only auth rule and `/~offline` fallback. (**Test**: Chrome DevTools Application tab verifies Manifest + SW + Installable badge).
9. **TASK-09** `[P1]` — *Final Regression & Deployment*: Re-run full backend `unittest` + `next build`, deploy staging URLs over HTTPS, verify mobile & desktop installation. (**Test**: Live smoke test across all 8 routes).

---

## 18. DEFERRED FEATURES (OUT OF 2-DAY MVP SCOPE)

- **Managed PostgreSQL + PostGIS Migration** *(Deferred to Day 8 — Alembic baseline ensures clean swap later)*.
- **3–4 Independent Passenger Insertion Optimization & Automatic Post-Cancel Rebalancing** *(MVP limits live matches to 2 independent passenger bookings / seat increments cleanly)*.
- **Live Driver Mobile UI & WebSocket GPS Broadcasting** *(Drivers modeled in DB fleet table with conflict checks; realtime WS telemetry deferred to Day 9)*.
- **Payment Gateway Checkout (Razorpay/Stripe/UPI)** & **Tax Invoice PDF Generation** *(Demo fare model retained)*.
- **External Geocoding / Google Places Street Autocomplete** *(Pre-seeded Mumbai transit hubs retained in `locations` table)*.
- **Native Play Store Android TWA `.apk` / Apple App Store iOS Submission** *(PWA covers Windows, Android & iOS installability cleanly for MVP)*.

---

## 19. RISKS & MITIGATIONS

| Risk | Likelihood | Impact | Mitigation |
| :--- | :---: | :---: | :--- |
| **Schema Refactor Breaks Existing Demo Flow** | High | High | Run Alembic migrations on a backup copy of `rovana.db` first; keep existing 11 tests green after every commit step. |
| **Trying to Fit Extended V1 Into 48 Hours** | High | Critical | Follow strict 2-Day MVP cutoff (Tasks 01–09 on SQLite WAL + PWA); freeze Postgres/WS/driver portal until Day 8+. |
| **Public OSRM Rate-Limiting During Demo** | Medium | Medium | Preserve client 2.6s timeout + non-intrusive fallback arc indicator; cache confirmed trip route geometry. |
| **Live SMTP Failures Blocking Sign-In** | Medium | High | Offload `smtplib` to `BackgroundTasks` with Mailtrap sandbox option and clear local dev configuration instructions. |

---

## 20. FINAL MVP SCOPE CONTRACT

By the end of the implementation phase, Rovana will operate as a **verified multi-user shared cab PWA** featuring:
1. Secure OTP email verification & RFC 7519 HS256 JWT authentication across cleanly patched Next.js & FastAPI.
2. Normalized SQLite (`WAL` + `FOREIGN KEY` constraints + Alembic) persisting users, active requests, expiring `match_offers`, drivers/vehicles, shared `trips`, `trip_bookings`, and `trip_stops`.
3. Genuine **user-to-user ride matching** honoring SUV/Mini/Sedan capacities, midnight windows, luggage, and accessibility, with atomic conflict-safe booking confirmation, decline, trip completion, and seat-releasing cancellation.
4. Honest, responsive, accessible White/Sage/Beige UI with accurate dynamic `/book` previews, glitch-free OSRM Leaflet maps, and **1-click standalone PWA installability** across Desktop, Android, and iOS.

---

## 21. VERIFIED IMPLEMENTATION SYNC (UPDATED POST-DAY 13 PHASE 7C-4)

- **Completed vs Original Blueprint Backlog:** Next.js `16.4.6` upgrade & `requirements.txt` (`Phase 1`), SQLite `WAL` + `PRAGMA foreign_keys=ON` + `lifespan` + HMAC-SHA256 OTP hashing (`Phase 2A` / `2A.1`), normalized 8-table schema & Alembic `68846ff7504b` (`Phase 2B`), DB-backed matching + persistent `match_offers` (`Phase 2C`), atomic `BEGIN IMMEDIATE` bookings + seat release + lifecycle state machines (`Phase 2D`), frontend `/book`, `/matches`, `/trips`, `/bookings/[bookingId]`, `/shared-trips/[tripId]` (`Phase 3A` / `3B`), driver onboarding/vehicle verification/admin review/ride publishing + Alembic `9c4a1d7e2f80` (`Phase 3C`), role-gated `/admin` navigation + mid-corridor matching + E2E workflow stabilization (`Phase 3D`), normalized `/admin` SQL analytics, trip supervision/cancellation, user directory & safe suspension (`4f8c2a9b1e30`), integrated fleet ops, and read-only booking/offer oversight (`Phase 4A`), persistent database-backed notifications (`8d2b4e6f9a10`) with fault-isolated event dispatch and `NotificationCenter` navigation UI (`Phase 4B`), Leaflet/OSRM map lifecycle stabilization, bounded OSRM caching, HTML escaping, zero-mock empty states, and passenger/driver route visualization parity (`Phase 4C`), trip-scoped live GPS tracking infrastructure (`a1f3c5d7e901`), strict ingestion validation/rate limiting/jump protection, bounded retention & purge cleanup, opt-in driver geolocation controls, and live map markers (`Phase 5A`), trip-scoped real-time WebSocket GPS delivery (`/api/v1/trips/{trip_id}/tracking/ws`), first-frame/Bearer auth without query-param tokens, connection resource limits, runtime subscriber revocation, and resilient frontend WebSocket push (`Phase 5B`), end-to-end GPS/WS security, duplicate timestamp rejection, suspended fleet/vehicle REST+WS parity, terminated-trip race guard, protocol abuse disconnect, offline/auth-expiry/tab recovery, and map marker render stabilization (`Phase 5C`), tracking operational readiness, fault-isolated privacy-safe structured diagnostics, bounded event ring buffer, admin-only `GET /api/v1/admin/tracking/health`, and `/admin` Tracking Health UI (`Phase 5D`), Day 10 read-only project reconciliation (`Phase 6A`), standalone PWA, unused `Car3DViewer`/`three`/`draco` removal, `.gitignore` SQLite WAL rules, and `0`-error global ESLint cleanup (`Phase 6B`), production security & deployment readiness (`Phase 6C`), isolated Dockerfiles (`--workers 1`), `docker-compose.yml`, Nginx WebSocket proxy config, `.env.deploy.example`, overwrite-safe SQLite/Postgres backup & restore scripts, `pool_pre_ping=True`, `DEPLOYMENT_GUIDE.md`, and PostgreSQL portability audit (`Phase 6D`), live GPS route progress projection, EMA speed-smoothed ETA recalculation, hysteresis deviation/recovery detection, `route_progress`/`eta_updated`/`route_deviation`/`route_recovered` WebSocket events, deduplicated trip notifications, and passenger/driver UI displays (`Phase 6E`), 25-stage lifecycle audit, 20-point restart reconstruction & Map HUD stale-ETA sync hardening, isolated two-passenger simulation, disconnect/restart/failure recovery tests, and bounded memory stress checks (`Phase 6F`), isolated Playwright/Chrome browser E2E testing across passenger, driver, admin/RBAC, WebSocket telemetry, failure/conflict, mobile `390x844` overflow, and accessibility journeys (`Phase 7A`), production-like local dry-run infrastructure validation fixing PostgreSQL Boolean migration defaults & check constraints, `FOR UPDATE(of=...)` locking, Nginx WebSocket forwarding-header inheritance, production `docs_url` reporting, and Next standalone/Uvicorn/backup-restore verification (`Phase 7B`), reproducible GitHub Actions CI pipeline (`.github/workflows/ci-deployment-verification.yml`), real PostgreSQL 16 concurrency barrier suite (`test_phase7c_postgres_ci.py`), Compose/Nginx stack validator (`validate_compose_stack.py`), container WebSocket pin (`websockets==16.0`), optional `INSTALL_POSTGRES_DRIVER` build-arg, and CI guard tests (`Phase 7C`), pre-activation Git/ignore audit, fork-PR Compose protection, curated commit manifest, and controlled CI activation gate (`Phase 7C-2` / `7C-3`), and baseline artifact risk resolution & push strategy audit (`Phase 7C-4` verifying `0d75ab7` holds 71 Category E artifacts including DOCX author metadata & unrelated `smart_phone_case/`, zero committed secrets/DBs, and recommending Option B clean repo or Option A strictly private).
- **Remaining Scope Deferred Beyond Phase 7C-11 (`Rovana-Clean-Repository`):** Commit & remote GitHub push of curated repository, remote CI runner execution of Docker/Nginx/PostgreSQL CI jobs, live CA TLS certificate provisioning (`fullchain.pem`/`privkey.pem` via `TLS_CERTS_DIR`), Redis Pub/Sub multi-worker fan-out, `HttpOnly` cookie session proxying, physical mobile device GPS/PWA smoke checks, and payments/ledger.
- **Phase 7C-8–7C-11 Curated Blockers Resolved (`DAY13_PHASE7C11_REPORT.md`):** Disabled legacy `/trips`, `/matches`, `/analytics` routes and demo seeding in production (`410 Gone`), enforced non-placeholder production SMTP + fail-closed `503` OTP handling without invalidating prior valid codes or leaking suspension status, serialized OTP attempt lockouts (`BEGIN IMMEDIATE` / `FOR UPDATE`), added Nginx IP OTP `limit_req` (`429`), locked Branch B candidate requests + driver/vehicle schedules (`409` on overlap/duplicate pairing), gated `Base.metadata.create_all()` out of production (`verify_production_schema_ready` + `docker_entrypoint.py`), added authorized `in_progress` `/abort` endpoints cleanly preserving history, and implemented Nginx `:443` TLS + `:80 -> 301 https://` + `wss://` + TLS-gated HSTS (`ENABLE_HTTPS=true`, `68` backend tests (`1` PG CI skipped), `69/69` frontend tests, `0` TS/ESLint errors).
