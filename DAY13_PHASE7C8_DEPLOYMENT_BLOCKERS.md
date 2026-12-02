# ROVANA — DAY 13, PHASE 7C-8: TARGETED DEPLOYMENT-BLOCKER AUDIT
**Audit Target:** `C:\Avishkar Project\Rovana-Clean-Repository` (original workspace `C:\Avishkar Project` untouched)  
**Date:** November 27, 2026  
**Scope:** Strictly P0 (Critical) and P1 (High) deployment blockers verified directly against source, deployment config, and CI files (no code modifications performed).

---

## Executive Readiness Verdict

**NOT READY FOR UNRESTRICTED PUBLIC / COMMERCIAL PRODUCTION DEPLOYMENT.**

While the normalized booking, driver-fleet verification, route progress, WebSocket origin/token guards, and CI pipeline scaffolding are engineered cleanly, direct inspection of the curated codebase verified **4 P0 blockers** and **6 P1 blockers** across legacy endpoint exposure, OTP email fail-open behavior, TLS absence, PostgreSQL peer-dispatch locking, auth concurrency/storage, schema bootstrap ordering, single-worker state, and missing commercial/safety primitives.

---

## P0 — Critical Blockers (Must Fix Before Public Users)

### [P0-1] Legacy Routers Still Mounted Expose Cross-User Match Cache & Mutable Shared `"usr_anonymous"` Demo Trips
- **Type:** Verified Bug / BOLA & Privacy Vulnerability
- **Evidence:**
  - `backend/app/main.py:228, 283-285` — Mounts legacy `trips.router`, `matches.router`, and `analytics.router`, and invokes `seed_initial_demo_data()` unconditionally on startup (including `ENVIRONMENT=production`).
  - `backend/app/routers/matches.py:21-23, 93-163, 202-214` — `CACHE_MATCHES` and `LAST_RUN_MATCHES` are shared process-global containers. Any authenticated user calling `GET /api/v1/matches`, `GET /api/v1/matches/{match_id}`, `POST /api/v1/matches/{match_id}/accept`, or `POST /api/v1/matches/{match_id}/reject` reads, accepts, or mutates another user's generated offers with zero `user_id` ownership check.
  - `backend/app/routers/trips.py:114-120, 140-147, 166-173, 198-205` — Explicitly authorizes any authenticated commuter to view, inspect fares, and cancel any `ConfirmedTripModel` where `user_id == "usr_anonymous"` (`models.py:80` default).
- **Why It Matters:** Allows cross-user match data leakage in production, shared mutation/cancellation of seeded trips across tenants, and inserts fake `[DEMO]` records into live production databases.
- **Minimum Fix Required:** Unmount/remove `trips.router`, `matches.router`, and `analytics.router` from production app startup (or return `410 Gone`), and gate `seed_initial_demo_data()` strictly behind `not is_production_environment()`.

### [P0-2] OTP Delivery Fails Open (`200 OK`) & Production Startup Lacks SMTP Readiness Enforcement
- **Type:** Verified Bug / Real-User Login Blocker
- **Evidence:**
  - `backend/app/mailer.py:135-185` — When `SMTP_*` is empty or `smtplib` raises an exception (timeout, bad credentials, TLS failure), `send_verification_email` catches `Exception`, logs a warning, sets `smtp_sent = False`, and returns `{"success": True, "is_smtp_sent": False, "smtp_error": ...}`.
  - `backend/app/routers/auth.py:148-197` — On `POST /api/v1/auth/send-code`, even when `dispatch_res["is_smtp_sent"]` is `False`, the endpoint invalidates prior unused OTPs, persists a new `"simulated"` `EmailVerificationModel` row, sets the 60s resend cooldown, and returns **HTTP `200 OK`** (`"success": True`). Because `main.py:207-210` forbids `ALLOW_DEV_CONSOLE_OTP=true` in production, users receive no OTP via email or console.
  - `backend/app/main.py:193-215` — `validate_production_configuration()` never checks `SMTP_HOST`, `SMTP_USER`, or `SMTP_PASSWORD` in production (`ready` probe at `main.py:320-338` returns `200` even with placeholder SMTP settings). *(Note: `send_verification_email` also executes `smtplib` with an 8s network timeout synchronously inside `/send-code` rather than via non-blocking queue/worker.)*
- **Why It Matters:** Real users attempting signup or sign-in are silently stranded on Step 2 with no PIN delivered and blocked from retrying for 60s whenever SMTP fails or is misconfigured.
- **Minimum Fix Required:** Require valid `SMTP_HOST`/`SMTP_USER`/`SMTP_PASSWORD` in `validate_production_configuration()` for `ENVIRONMENT=production`, and fail closed (`503 Service Unavailable`) inside `/auth/send-code` if real SMTP dispatch returns `is_smtp_sent=False` before invalidating previous active codes.

### [P0-3] Missing HTTPS / TLS Termination Breaks Live Driver GPS, PWA Registration & Bearer Confidentiality
- **Type:** Verified Deployment Configuration Blocker
- **Evidence:**
  - `docker-compose.yml:9-12, 36, 43-44` — Publishes only `"80:80"` (`443:443` commented out) with default `http://localhost/api/v1`.
  - `deploy/nginx/nginx.conf:35-92` — Only port `80` HTTP server is active; the `:443` TLS `server` block and cert mounts are commented out (`lines 83-92`).
  - `frontend/Dockerfile:13-20` — `NEXT_PUBLIC_API_URL` is baked into Next.js static client assets at Docker image build time (`npm run build`), defaulting to `http://localhost/api/v1`.
- **Why It Matters:** Browsers require a secure (`https://`) origin for `navigator.geolocation` (breaking `DriverLiveTrackingPanel`) and Service Worker / PWA installation (`sw.js`) on any non-localhost domain. Plaintext HTTP also exposes `Authorization: Bearer <jwt>`, WebSocket auth frames, and live coordinates in transit. *(Potential risk if deployed behind an external load balancer without passing `build-arg NEXT_PUBLIC_API_URL=https://...` and enabling TLS + `ENABLE_HSTS=true`.)*
- **Minimum Fix Required:** Enable TLS termination (`:443` in `nginx.conf` with mounted certs and HTTP->HTTPS redirect, or managed TLS ingress forwarding `X-Forwarded-Proto: https`), build the frontend image with the public `https://<domain>/api/v1` URL, and set `ENABLE_HSTS=true` / `CORS_ORIGINS=https://<domain>`.

### [P0-4] Essential Real-World Commercial & Safety Workflows Missing (Payments, Refunds, KYC Docs, Emergency SOS)
- **Type:** Verified Missing Functionality (Blocks Safe Public Commercial Use)
- **Evidence:**
  - `backend/app/routers/trips.py:216` & `backend/app/mailer.py:124` — Explicitly state `"Demo fare — no real payment will be collected."` and `"Zero monetary charges or real cab bookings."`; repo-wide inspection shows `0` payment gateway, fare settlement, escrow, or refund models/routes (`backend/app/models.py`, `backend/app/routers/`).
  - `backend/app/schemas_phase3c.py`, `backend/app/routers/drivers.py`, `backend/app/routers/vehicles.py` — Driver `license_number` / vehicle `plate_number` accept unvalidated string fields (`0` document upload, image/expiry OCR, or KYC verification artifacts).
  - Repo-wide code inspection (`backend/app/`, `frontend/src/`): `0` emergency/SOS button or safety incident dispatch workflows for active trips.
- **Why It Matters:** Real riders and drivers cannot safely settle pooled fares, enforce cancellation penalties/refunds, verify physical licenses/insurance/RC documents, or trigger emergency assistance during an in-progress trip.
- **Minimum Fix Required:** Restrict initial deployment to closed non-monetary pilot usage with manual out-of-band driver document vetting, or implement payment/refund processing, KYC document storage/review, and an in-trip SOS/incident channel before general public rollout.

---

## P1 — High-Priority Blockers (Must Fix Before Real Multi-User / PostgreSQL Traffic)

### [P1-1] Peer-Request Acceptance (`Branch B`) Can Double-Book the Same Physical Vehicle & Driver Under Concurrency
- **Type:** Verified Concurrency / Lifecycle Race Bug
- **Evidence:**
  - `backend/app/services/matching_service.py:432-459` — `_vehicle_for_peer_pair` selects the first matching verified vehicle from `fleet` without checking whether that driver/vehicle already has an active overlapping trip.
  - `backend/app/services/booking_service.py:511, 553-555, 676-769` — In Branch B (`offer.target_trip_id is None`), `accept_match_offer` locks `offer` (`with_for_update(of=MatchOfferModel)`) and `requester_request`, **but does NOT lock `offer.candidate_request` (`lock_ride_request_for_write`), does NOT lock `offer.proposed_vehicle` / driver, and never calls `_assert_no_overlapping_trip`** (unlike `driver_trip_service.py:154-190, 312`).
- **Why It Matters:** On PostgreSQL (`READ COMMITTED`), two concurrent peer-offer acceptances sharing `proposed_vehicle_id` or `candidate_request_id` can both pass validation and spawn overlapping `TripModel` assignments for the same driver/car or double-consume the candidate request (`cand_req.status` is not transitioned either when Trip B is created in Branch B!).
- **Minimum Fix Required:** Inside Branch B of `booking_service.accept_match_offer`, acquire row locks on `cand_req` and `VehicleModel` (`with_for_update`), verify `cand_req.status == "active"` and `get_active_booking_for_request(db, cand_req.id) is None` under lock, and run `_assert_no_overlapping_trip` before inserting `TripModel`.

### [P1-2] OTP Verification Brute-Force Concurrency Race & Unthrottled Auth Endpoints
- **Type:** Verified Security Race / Abuse Risk
- **Evidence:**
  - `backend/app/routers/auth.py:211-255` — `/auth/verify-code` reads `EmailVerificationModel` via unlocked `SELECT ... .first()` and increments `verification.attempts = attempts + 1` in Python before committing.
  - `backend/app/routers/auth.py:109-147` & `deploy/nginx/nginx.conf:62-67` — Only per-email 60s send cooldown exists; zero IP/subnet rate limiting exists on `/auth/send-code` or `/auth/verify-code`, and `/auth/send-code` (`124-128`) reveals suspended account status (`403`) unauthenticated before OTP verification.
- **Why It Matters:** Under concurrent HTTP bursts (especially on PostgreSQL), multiple parallel requests against a single 6-digit OTP (`10^6` space) can read `attempts == 0` simultaneously and exceed the 5-attempt limit; lack of IP throttling permits multi-email OTP spam.
- **Minimum Fix Required:** Wrap `/auth/verify-code` in `atomic_write_transaction` with row locking (`with_for_update` on PostgreSQL) or conditional SQL `UPDATE ... WHERE attempts < max_attempts AND is_used = false`, add Nginx `limit_req` throttling on `/api/v1/auth/`, and stop returning distinct `403` suspended errors pre-auth on `/send-code`.

### [P1-3] `Base.metadata.create_all()` in Production Startup Breaks Future Alembic Migrations on Clean Databases
- **Type:** Verified Database Migration / Deployment Blocker
- **Evidence:**
  - `backend/app/main.py:227` — `lifespan` runs `Base.metadata.create_all(bind=engine)` on every startup before any request.
  - `backend/Dockerfile:37` & `docker-compose.yml:58-92` — `backend` container `CMD` launches `uvicorn` directly without running `alembic -c backend/alembic.ini upgrade head` first.
  - `backend/alembic/versions/094e4fa57f7d_baseline_schema.py:27-58` — Baseline migration creates tables unconditionally without `if_not_exists`.
- **Why It Matters:** Booting `docker compose --profile postgres up` against a fresh empty PostgreSQL database causes `create_all()` to create all 17 tables **without** initializing `alembic_version`. Any subsequent `alembic upgrade head` fails immediately with `DuplicateTable`, blocking future schema upgrades. *(Potential risk — bypassed only if operators manually execute `alembic upgrade head` before ever starting the `backend` service, as `.github/workflows/ci-deployment-verification.yml:177` does.)*
- **Minimum Fix Required:** Skip `Base.metadata.create_all()` when `is_production_environment()` is `True` (or run `alembic -c backend/alembic.ini upgrade head` as a pre-start entrypoint / init step before `uvicorn`).

### [P1-4] `in_progress` Trips Cannot Be Cancelled by Driver or Admin
- **Type:** Verified Ride Lifecycle Defect
- **Evidence:**
  - `backend/app/services/lifecycle_service.py:19-25` — `ALLOWED_TRIP_TRANSITIONS["in_progress"]` permits `{"completed"}` only (`"cancelled"` is disallowed).
  - `backend/app/services/driver_trip_service.py:617, 631` & `backend/app/services/admin_ops_service.py:447` — Both `cancel_driver_trip` and `admin_cancel_trip` call `validate_transition("trip", ..., "cancelled", ALLOWED_TRIP_TRANSITIONS)` and return `409 Conflict` if a trip is already `in_progress`.
- **Why It Matters:** If a vehicle breaks down, a safety incident occurs, or an emergency stop is needed mid-ride after clicking Start Trip, neither the driver nor an administrator can cancel the trip—forcing misuse of `/complete` (which falsely marks the ride completed and increments `driver.total_trips` at `lifecycle_service.py:179`).
- **Minimum Fix Required:** Support an authorized emergency/operational cancellation path from `"in_progress"` -> `"cancelled"` (especially for admins and assigned drivers), cancelling remaining pending stops/boarded bookings cleanly and calling `tracking_service.safe_terminate_trip_tracking`.

### [P1-5] Single-Process In-Memory State Blocks Multi-Worker Scaling & Horizontal High Availability
- **Type:** Verified Architectural Reliability Blocker
- **Evidence:**
  - `backend/Dockerfile:36-37` — Hardcodes `uvicorn ... --workers 1`.
  - `backend/app/services/tracking_ws.py:249-260` — Stores `_trip_connections`, `_user_connections`, `_last_location_dedupe`, and `_terminated_trips` solely in process memory.
  - `backend/app/services/tracking_service.py:35, 177-211` — Stores `route_progress_store` (`ETA`, smoothing, deviation hysteresis) in RAM (partially rebuilt from the last 20 `TripLocationPointModel` rows on restart, losing smoothed state older than 20 points and diagnostic event history in `tracking_diagnostics.py`).
- **Why It Matters:** Running `>1` worker or load-balanced backend replicas splits WebSocket registries and HTTP GPS ingestion across processes (`location`/`state` events miss subscribers on other workers). Even with `--workers 1`, every restart drops all active WebSockets cleanly and wipes `tracking_diagnostics` ring-buffer history.
- **Minimum Fix Required:** Enforce `--workers 1` / `replicas: 1` for single-node closed pilots; migrate `TrackingWebSocketManager` pub/sub and `route_progress_store` to Redis before horizontal scaling.

### [P1-6] `localStorage` 7-Day Un-Revocable JWTs Paired with `'unsafe-inline'` Script CSP
- **Type:** Verified Defense-in-Depth Security Risk (Frontend + Backend)
- **Evidence:**
  - `frontend/src/context/AuthContext.tsx:39-40, 52, 68` & `frontend/src/services/api.ts:76` — Persist the raw bearer token in `localStorage["rovana_token"]`.
  - `frontend/src/utils/securityHeaders.ts:36-38, 63-65` — Production CSP permits `script-src 'self' 'unsafe-inline'`.
  - `backend/app/auth_jwt.py:38, 178-228` — Default token lifetime is `10080` minutes (`7` days) with no server-side session table, `jti` blocklist, or `token_version` invalidation (`logout()` only deletes `localStorage` locally).
- **Why It Matters:** Any XSS or malicious script gains immediate access to a non-revocable 7-day credential (`RealLeafletMap.tsx:551-620` currently escapes stop HTML via `escapeMapHtml()`, mitigating the primary Leaflet vector, so no active DOM XSS exploit was observed, leaving this as a structural security risk).
- **Minimum Fix Required:** Serve frontend and API on a shared HTTPS origin via `HttpOnly; Secure; SameSite=Lax` session cookies instead of `localStorage`, add server-side session revocation (`token_version` or session store), and shorten JWT access TTL.

---

## Prioritized Fix Order

1. **Immediate Security / Auth Hygiene (`P0-1`, `P0-2`, `P1-2`):** Disable/unmount legacy `trips`/`matches`/`analytics` routers, gate demo seeding behind `dev` only, enforce production SMTP startup validation + fail-closed `503` on failed OTP dispatch, lock `EmailVerificationModel` attempts atomically, and add IP rate limiting in Nginx.
2. **Infrastructure & Transport Security (`P0-3`, `P1-3`, `frontend/Dockerfile`):** Provision HTTPS TLS `:443`, bake production `NEXT_PUBLIC_API_URL` cleanly, enable `ENABLE_HSTS=true`, and run `alembic upgrade head` prior to `uvicorn` instead of relying on `create_all()` in production.
3. **Ride Concurrency & Lifecycle Integrity (`P1-1`, `P1-4`):** Lock `candidate_request` & `proposed_vehicle` + check overlapping trips inside `booking_service` Branch B, and permit admin/driver cancellation of `in_progress` trips.
4. **Hardening & Scale (`P1-6`, `P1-5`):** Move tokens from `localStorage` to `HttpOnly` cookies with server revocation, and back WS/route state with Redis when moving beyond single-worker `--workers 1`.
5. **Commercial & Safety Scope (`P0-4`):** Keep deployment closed/non-monetary with manual driver KYC vetting until payment/refunds, license/vehicle document uploads, and SOS workflows are built.

---

## Unverified Due to Unavailable Local Infrastructure

Because `docker`, `psql`, and `nginx` binaries/daemons are not installed on the local Windows workstation:
- Live PostgreSQL 16 concurrent locking behavior (`FOR UPDATE(of=...)`, migration execution across real `psycopg`), `pg_dump`/`pg_restore`, and `TestPhase7CRealPostgresCI` remain **unverified locally**.
- Containerized `docker-compose.yml --profile postgres` runtime startup, `nginx -t` / reverse-proxy WebSocket upgrade timeouts, TLS termination, and container `HEALTHCHECK` behavior ([validate_compose_stack.py](file:///c:/Avishkar%20Project/Rovana-Clean-Repository/scripts/ci/validate_compose_stack.py)) remain **unverified until executed in a Docker-enabled Linux host or CI runner**.
