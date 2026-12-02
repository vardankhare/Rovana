# DAY 6 — PHASE 2C REPORT: BACKEND SERVICE LAYER & REAL DATABASE MATCHING

**Date:** November 25, 2026  
**Branch:** `day6/phase1-baseline` (Parent checkpoint `0d75ab7` on `master`)  
**Scope:** Modular repository & service layer, authenticated normalized ride-request APIs, real DB-backed matching (`ride_requests`, `trips`, `vehicles`, `drivers`, `locations`), and persistent `match_offers` lifecycle without touching mock booking acceptance/cancellation yet.

> [!NOTE]
> Phase 2C strictly excludes booking acceptance, atomic seat reservation/cancellation, payment, WebSockets, GPS tracking, driver verification workflows, frontend redesign, PWA assets, and seeding of fictional users or ride requests.

---

## 1. Git State & Backup Verification

- **Active Branch:** `day6/phase1-baseline` (uncommitted working changes preserved cleanly; no commit created).
- **Alembic Live Revision:** `68846ff7504b (head)`.
- **Verified Untouched Backups:**
  - `backend/backups/rovana_pre_phase2a_20261125.db`: `81,920` bytes (`PRAGMA integrity_check -> ok`)
  - `backend/backups/rovana_pre_phase2b_20261125.db`: `106,496` bytes (`PRAGMA integrity_check -> ok`)
  - `backend/backups/rovana_pre_phase2c_20261125.db`: `368,640` bytes (`PRAGMA integrity_check -> ok`, created via `sqlite3.Connection.backup()`)
- **Live `rovana.db` Legacy Preservation:** `confirmed_trips: 3`, `passenger_requests: 8`, `email_verifications: 4`, `simulation_snapshots: 0`, `users: 4`, `ride_requests: 0`; `locations` now idempotently holds the `14` canonical Mumbai transit hubs from `app.locations.LOCATIONS`.

---

## 2. Service & Repository Architecture

Separated concerns cleanly across thin routers, repositories, domain services, and pure algorithmic math modules:

- **`backend/app/schemas_normalized.py`**: Pydantic v2 request/response contracts with strict UTC normalization, distinct-location checks, and redacted offer responses (no candidate emails, phones, raw `user_id`s, or license numbers).
- **`backend/app/repositories/`**:
  - `location_repo.py`: Active hub lookup and existence queries.
  - `ride_request_repo.py`: Normalized request CRUD, user-scoped paginated listing, UTC elapsed request expiration, horizon-bounded peer candidate queries (`status == 'active'`, `user_id != requester`), open driver trip queries (joined active/verified driver & vehicle), and active verified fleet lookup.
  - `match_offer_repo.py`: Stale pending offer expiration, duplicate-target lookup (`requester_request_id` + `candidate_request_id` or `target_trip_id`), invalidated target lookup, user-scoped listing, and eager-loaded single-offer retrieval.
- **`backend/app/services/`**:
  - `matching_config.py`: Configurable environment-overridable tolerances + canonical `luggage_tier` mapping (`none: 0`, `small: 1`, `cabin: 1`, `large: 2`).
  - `location_service.py`: Idempotent Mumbai transit hub syncing (`ensure_canonical_locations`) wired into `main.py` `lifespan` and strict `validate_distinct_active_locations` (rejects missing/inactive/identical hubs without synthesizing default coordinates).
  - `ride_request_service.py`: Authenticated request creation (ignores client-supplied ownership fields, rejects past departures >5m and invalid luggage tiers), elapsed expiration before list/match, and BOLA-enforced retrieval.
  - `matching_service.py`: Real DB matching orchestrating peer `RideRequestModel` and open `TripModel` candidates using existing `geo.py`, `fare_calculator.py`, and `matcher.solve_optimal_sequence`.

---

## 3. Normalized Endpoints Integrated (`/api/v1`)

| Method & Path | Purpose | Auth & Isolation |
| :--- | :--- | :--- |
| `POST /api/v1/ride-requests` | Create validated normalized ride request | `get_current_user`; binds `user_id = current_user.id` |
| `GET /api/v1/ride-requests` | List caller's normalized requests (`status`, pagination) | `get_current_user`; scoped to `user_id` (or all if admin) |
| `GET /api/v1/ride-requests/{request_id}` | Inspect single normalized request | Owner or admin (`403` otherwise) |
| `POST /api/v1/match-offers/run` | Run real DB matching & persist offers for `request_id` | Owner or admin (`403`); rejects non-active/expired (`400`) |
| `GET /api/v1/match-offers` | List caller's persisted offers (auto-expires stale rows) | Scoped to `requester_user_id` (or all if admin) |
| `GET /api/v1/match-offers/{offer_id}` | Retrieve offer details & sync expiry state | Owner or admin (`403` otherwise) |
| `POST /api/v1/match-offers/{offer_id}/invalidate` | Safely cancel/expire pending offer (zero bookings touched) | Owner or admin (`403`), rejects `accepted` (`400`) |

All legacy endpoints (`/api/v1/trips/*`, `/api/v1/matches/*`, `/api/v1/auth/*`, `/api/v1/analytics/*`, `/api/v1/locations`) remain intact and functional.

---

## 4. Matching Rules & Database Query Strategy

- **Zero Mock Data / Zero Anonymous Pool:** Queries strictly `ride_requests`, `trips`, `drivers`, `vehicles`, and `locations`. Ignores `mock_data.py` and legacy `'usr_anonymous'` `passenger_requests`.
- **Eligibility Exclusions:** Excludes caller's own requests (`user_id != req.user_id`), already-booked trips (`~TripModel.id.in_(already_booked_trip_ids)`), cancelled/expired/matched requests, and completed/cancelled/full trips.
- **Temporal & Midnight Safety:** Compares UTC timezone-aware `DateTime(timezone=True)` timestamps symmetrically (`abs(cand_dt - req_dt) <= min(req_window, cand_window) * 60 + buffer`), handling `23:55 -> 00:08` midnight crossings seamlessly.
- **Spatial & Routing Rules (`DEFAULT_MATCHING_CONFIG`):**
  - Pickup separation `<= 12.0 km` and dropoff separation `<= 12.0 km`.
  - Forward bearing difference `<= 75.0°` and route corridor overlap `>= 0.28`.
  - Bidirectional detour validation (`u_detour <= req.max_detour_km` and `c_detour <= cand.max_detour_km`).
- **Capacity, Vehicle, Luggage & Accessibility Constraints:**
  - When open `TripModel`s or active verified `VehicleModel`s exist: enforces `seats <= min(trip.seat_capacity, vehicle.passenger_seat_capacity)` (driver excluded), `luggage_units <= vehicle.luggage_capacity`, and `wheelchair_accessible == True` whenever accessibility is requested.
  - When zero active fleet vehicles exist in DB: enforces safe unassigned peer defaults (`<= 4` seats, `<= 3` luggage units) and refuses accessibility matches without a verified wheelchair-accessible vehicle.
- **Deterministic Ranking:** Sorts candidates deterministically by `(-match_score, detour_km, candidate_id)`.

---

## 5. Persistent Offer Lifecycle & Security Enforcement

- **Persistent Storage (`match_offers`):** Stores UUID v4 identifiers, bidirectional `expires_at` (`+15m` default), anonymized `stops_preview_json`, fare estimates, and metrics in SQLite/PostgreSQL.
- **Deduplication:** Before inserting, queries `find_existing_pending_for_target` so repeat `/run` calls reuse the existing unexpired pending offer ID instead of duplicating rows; skips targets explicitly invalidated/rejected (`rejected`/`cancelled`).
- **Consistency & Expiry:** `expire_stale_offers` runs prior to `/run` and listing requests, transitioning past-due pending offers (`expires_at <= now`) or offers referencing non-active targets to `'expired'`. Single-offer GET checks expiry consistently on read.
- **Privacy & BOLA Defense:** `MatchOfferResponse` strips cross-user emails, phones, user IDs, candidate request IDs, and license plates. Any attempt by User B to inspect User A's request/offer, run matching on User A's request, or invalidate User A's offer returns `403 Forbidden`. Unauthenticated calls return `401 Unauthorized`.

---

## 6. Verification & Test Suite Results

- **App Startup & Route Registration:**
  - `python -c "import backend.app.main as m; ..."` → `Startup OK` with all 7 normalized route registrations verified (`exit 0`).
- **Full Backend Test Suite (`python -m unittest backend/test_app.py -v`):**
  - **17 / 17 tests passed** in `9.582s` (`exit 0`, zero warnings):
    - `TestPhase2CDatabaseMatching` (4 isolated temp-DB tests covering request creation/validation/ownership, real DB peer & exclusions + privacy/BOLA, midnight wrap + deduplication + expiry + invalidation, and shared trip capacity/luggage/wheelchair accessibility).
    - `TestNormalizedSchemaPhase2B` (isolated Phase 2B Alembic schema & constraint suite).
    - All `TestRovanaAPI` (7 security/auth/OTP/RBAC/legacy BOLA tests) and `TestRovanaCore` (5 geo/fare/matcher unit tests).

---

## 7. Files Changed

| File | Action | Purpose |
| :--- | :---: | :--- |
| `backend/app/schemas_normalized.py` | Added | Pydantic v2 contracts for normalized requests & redacted offers. |
| `backend/app/repositories/__init__.py`, `location_repo.py`, `ride_request_repo.py`, `match_offer_repo.py` | Added | Indexed DB queries & offer persistence/expiry operations. |
| `backend/app/services/__init__.py`, `matching_config.py`, `location_service.py`, `ride_request_service.py`, `matching_service.py` | Added | Modular business rules, hub seeding/validation & DB-backed matching. |
| `backend/app/routers/ride_requests.py`, `match_offers.py` | Added | Authenticated `/api/v1/ride-requests` and `/api/v1/match-offers` routers. |
| `backend/app/main.py` | Modified | Synced canonical Mumbai hubs in `lifespan` & mounted new routers. |
| `backend/test_phase2c_matching.py`, `backend/test_app.py` | Added / Modified | Isolated Phase 2C DB integration, constraint, and security tests. |
| `backend/backups/rovana_pre_phase2c_20261125.db` | Added *(ignored)* | Verified WAL-safe pre-Phase 2C SQLite backup (`368,640` bytes). |
| `DAY6_PHASE2C_REPORT.md` & `PROJECT_STATUS.md` | Added / Modified | Documented Phase 2C completion & next Phase 2D plan. |

---

## 8. Remaining Risks & Next Recommended Phase (`Day 6 — Phase 2D`)

- **No Match Acceptance Yet (Expected Per Scope):** `/api/v1/match-offers` stops at offer creation, retrieval, and invalidation. Materializing accepted offers into shared `trips` + `trip_bookings` + `trip_stops` requires Phase 2D.
- **SQLite Legacy vs Normalized API Split:** Existing frontend UI pages still call legacy `/api/v1/trips/*` and `/api/v1/matches/*` until Phase 3 frontend integration after Phase 2D API completion.
- **Next Recommended Phase (`Phase 2D — Atomic Trip Confirmation, Seat Locking, Cancellation & Lifecycle APIs`):** Implement transactional `POST /api/v1/match-offers/{offer_id}/accept` (`409` concurrency check, seat reservation bounded by `seats_booked <= seat_capacity`, `TripModel` + `TripBookingModel` + `TripStopModel` creation, peer request `'matched'` update), booking listing (`GET /api/v1/shared-trips`), atomic seat-releasing cancellation (`POST /api/v1/shared-trips/bookings/{booking_id}/cancel`), and trip completion transitions.
