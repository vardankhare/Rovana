# DAY 6 — PHASE 2D REPORT: ATOMIC BOOKING, SEAT ALLOCATION & TRIP LIFECYCLE

**Date:** November 25, 2026  
**Branch:** `day6/phase1-baseline` (Parent checkpoint `0d75ab7` on `master`)  
**Scope:** Transactional offer acceptance, SQLite/PostgreSQL concurrency-safe atomic seat allocation, booking cancellation with atomic seat release, explicit lifecycle state machines, and privacy-safe booking/shared-trip API endpoints.

> [!NOTE]
> Strict scope preserved: no payment gateways, WebSockets, live GPS tracking, frontend UI changes, PWA setup, driver verification workflows, fictional user/booking seeds, or destructive legacy DB edits.

---

## 1. Pre-Flight Safety, Git & Backup Verification

- **Git Branch:** `day6/phase1-baseline` (no auto-commit performed; existing working tree edits preserved cleanly).
- **Alembic Revision:** `68846ff7504b (head)` (no schema rewrite required; Phase 2B normalized constraints already prepared for seat & booking integrity).
- **Verified SQLite Backups (All `PRAGMA integrity_check -> ok`):**
  - `backend/backups/rovana_pre_phase2a_20261125.db` (`81,920` bytes)
  - `backend/backups/rovana_pre_phase2b_20261125.db` (`106,496` bytes)
  - `backend/backups/rovana_pre_phase2c_20261125.db` (`368,640` bytes)
  - `backend/backups/rovana_pre_phase2d_20261125.db` (`368,640` bytes, created via `sqlite3.Connection.backup()`)
- **Live `rovana.db` Preservation:** `PRAGMA integrity_check -> ok`; legacy counts unchanged (`confirmed_trips: 3`, `passenger_requests: 8`, `users: 4`, `email_verifications: 4`, `simulation_snapshots: 0`); `locations: 14`; normalized transactional tables untouched (`0` rows).

---

## 2. Files Added & Modified

| File | Action | Purpose |
| :--- | :---: | :--- |
| `backend/app/schemas_normalized.py` | Modified | Added privacy-safe booking, shared trip, driver/vehicle, stop, participant, and cancel schemas. |
| `backend/app/repositories/booking_repo.py` | Added | Explicit `BEGIN IMMEDIATE` write transaction manager, Postgres `FOR UPDATE` hook, conditional seat reserve/release SQL, and booking/trip queries. |
| `backend/app/services/lifecycle_service.py` | Added | Explicit transition graphs (`ALLOWED_*_TRANSITIONS`), `validate_transition()`, and driver/admin `/start` + `/complete` trip transitions. |
| `backend/app/services/booking_service.py` | Added | Atomic offer acceptance, idempotency, peer/trip dispatch revalidation, stop resequencing, fare reconciliation, booking cancellation, and PII redaction. |
| `backend/app/routers/match_offers.py` | Modified | Added `POST /api/v1/match-offers/{offer_id}/accept` (`201` created, `200` on idempotent retry). |
| `backend/app/routers/bookings.py` | Added | Added authenticated `/api/v1/bookings` list, detail, and `/cancel` endpoints. |
| `backend/app/routers/shared_trips.py` | Added | Added authenticated `/api/v1/shared-trips/{trip_id}` detail, `/start`, and `/complete` endpoints. |
| `backend/app/main.py` | Modified | Mounted `bookings.router` and `shared_trips.router` under `/api/v1`. |
| `backend/test_phase2d_bookings.py` & `backend/test_app.py` | Added / Modified | Added comprehensive isolated WAL SQLite integration & 4-thread concurrency tests. |
| `backend/backups/rovana_pre_phase2d_20261125.db` | Added *(ignored)* | Verified WAL-safe pre-Phase 2D SQLite backup (`368,640` bytes). |
| `DAY6_PHASE2D_REPORT.md` & `PROJECT_STATUS.md` | Added / Modified | Documented Phase 2D implementation, tests, and Phase 3 frontend next steps. |

---

## 3. Database & Concurrency Transaction Design

### Why `BEGIN IMMEDIATE` + Conditional SQL `UPDATE` Matters on SQLite

Under default SQLAlchemy `autobegin`, deferred `BEGIN` transactions attempt read-to-write lock upgrades mid-statement, which causes SQLite to fail immediately with `SQLITE_BUSY` without waiting for `busy_timeout`. Furthermore, `Depends(get_current_user)` runs a `SELECT` on the request session prior to entering endpoints.

To solve this safely:
1. **`atomic_write_transaction(db)` (`booking_repo.py`):** Commits any prior auth read snapshot, inspects `dbapi_connection.in_transaction`, and executes **`BEGIN IMMEDIATE`** upfront on SQLite before reading or mutating trip capacity. Competing threads wait cleanly via `PRAGMA busy_timeout=5000` (`10s` connection timeout) rather than colliding mid-upgrade, while PostgreSQL connections use row-level locking via `SELECT ... FOR UPDATE`.
2. **Conditional Authoritative SQL Capacity Checks (`atomically_reserve_trip_seats`):** Seat increments never trust client capacity values and instead execute:
   ```sql
   UPDATE trips
   SET seats_booked = seats_booked + :seats, updated_at = :now
   WHERE id = :trip_id
     AND status IN ('scheduled', 'upcoming')
     AND seats_booked + :seats <= seat_capacity
     AND seats_booked + :seats <= :veh_cap
   ```
   `rowcount == 1` is required before persisting any `TripBookingModel` row.
3. **Resequencing Active & Historical Stops (`_resequence_stops_and_recalculate_fares`):** During verification, cancelling Rider A and re-booking Rider C exposed a subtle collision against `UNIQUE(trip_id, sequence_order)` when only active stops were re-indexed while Rider A's cancelled stops retained `sequence_order = 1..2`. Fixed by bumping **all** stops on the trip (both active and historical cancelled) above `100000` inside the write transaction, assigning active stops contiguous `1..N`, and archiving cancelled stops cleanly at `50001..` while recalculating reconciled fares (`calculate_fare_allocation` for `n >= 2` or `calculate_solo_fare` for `n == 1`).

---

## 4. Booking & Cancellation Lifecycle State Machine

Explicitly validated via `validate_transition()` in `backend/app/services/lifecycle_service.py` (illegal transitions return `HTTP 409 Conflict`):

- **Match Offer (`match_offers.status`):** `pending -> {accepted, rejected, expired, cancelled}`, `accepted -> {cancelled}`. Stale expired offers discovered on accept are persisted as `expired` cleanly and rejected with `HTTP 400 Bad Request`. Sibling pending offers on the accepted `ride_request` transition automatically to `cancelled`. Idempotent accept retries on an already-accepted offer whose booking remains active return `HTTP 200 OK` without duplicating rows or double-reserving seats.
- **Ride Request (`ride_requests.status`):** `active -> {matched, cancelled, expired}`, `matched -> {cancelled}`. Cancelling a confirmed booking transitions its matched request to `cancelled`.
- **Trip Booking (`trip_bookings.status`):** `pending -> {confirmed, cancelled}`, `confirmed -> {boarded, completed, cancelled}`, `boarded -> {completed}`. Terminal: `completed`, `cancelled`.
  - **Cancellation:** Conditional SQL `UPDATE trip_bookings ... WHERE status IN ('pending', 'confirmed')` + `UPDATE trips SET seats_booked = seats_booked - :n WHERE seats_booked >= :n` guarantees double-cancellation returns `HTTP 409 Conflict` and never double-releases seats. Historical cancelled booking and stop rows are retained (never deleted). If zero active bookings remain on an unstarted trip, parent `trips.status` transitions cleanly to `cancelled`.
- **Shared Trip (`trips.status`):** `scheduled -> {upcoming, in_progress, cancelled}`, `upcoming -> {in_progress, completed, cancelled}`, `in_progress -> {completed}`. Terminal: `completed`, `cancelled`. `/start` moves `confirmed` bookings to `boarded`; `/complete` moves `confirmed`/`boarded` bookings and `pending`/`arrived` stops to `completed` (preserving prior cancelled rows cleanly) and increments `driver.total_trips`.

---

## 5. Security & Privacy Protections

- **Authentication & Ownership:** All endpoints (`/match-offers/{id}/accept`, `/bookings/*`, `/shared-trips/*`) require validated Bearer JWTs via `get_current_user`. Ownership (`requester_user_id == caller_id` on offer acceptance; `booking.user_id == caller_id or admin` on booking read/cancel; participant/assigned driver/admin on `/shared-trips/{id}`; assigned driver/admin on `/start` & `/complete`) is enforced strictly server-side (`403 Forbidden` otherwise).
- **Self-Booking & Revalidation:** Drivers are blocked (`409 Conflict`) from booking passenger seats on trips or vehicles they operate; users cannot accept offers targeting their own requests; vehicle active status, driver verification status, seat bounds, luggage capacity, wheelchair accessibility, and target request/trip eligibility are revalidated inside the write lock.
- **Redacted Responses (`schemas_normalized.py`):** Normalized booking and shared-trip payloads omit raw `user_id`s, emails, phone numbers, vehicle license `plate_number`s, driver `license_number`s, and full co-passenger names (driver shown as `FirstName L.`; co-passengers anonymized as `"You"` / `"Co-passenger #N"`).

---

## 6. Verification & Exact Test Results

- **App Startup & Route Registration (`exit 0`):**
  - `Startup OK` with `/api/v1/bookings`, `/api/v1/bookings/{booking_id}`, `/api/v1/bookings/{booking_id}/cancel`, `/api/v1/match-offers/{offer_id}/accept`, `/api/v1/shared-trips/{trip_id}`, `/api/v1/shared-trips/{trip_id}/start`, `/api/v1/shared-trips/{trip_id}/complete` registered cleanly.
- **Complete Backend Test Suite (`python -m unittest backend/test_app.py -v`):**
  - **22 / 22 tests passed in `17.900s`** (`exit 0`):
    - **`TestPhase2DBookingsAndLifecycle` (5 tests on isolated WAL SQLite DBs):**
      1. `test_offer_acceptance_multi_passenger_joining_idempotency_and_privacy` (peer dispatch -> `201`, idempotent retry -> `200`, co-rider joining open trip `4` stops + reconciled fares, `403` BOLA, zero PII/plates leaked)
      2. `test_auth_self_booking_stale_expired_and_invalid_offers_rejected` (`403` cross-user, `409` stale cancelled peer, `400` expired & persisted `expired`, `400` invalidated offer, `409` driver self-booking)
      3. `test_duplicate_booking_accessibility_luggage_and_concurrent_seat_allocation` (4 concurrent barrier-synchronized `ThreadPoolExecutor` HTTP threads competing for 2 remaining seats -> `[201, 409, 409, 409]`, final `seats_booked=6/6`, duplicate trip booking -> `409`, luggage overflow -> `409`, downgraded accessibility -> `409`)
      4. `test_transaction_rollback_on_failure` (forced `IntegrityError` mid-accept rolls back trip, booking, stops, offer, and request cleanly)
      5. `test_booking_cancellation_seat_release_and_trip_lifecycle` (`403` non-owner cancel, seat release + preserved cancelled row, `409` double cancel, reclaimed freed seats by 3rd rider, `/start` + `409` cancel boarded/in-progress booking, `/complete` + `409` illegal backward transitions, and all-bookings-cancelled parent trip cancellation)
    - Plus `TestPhase2CDatabaseMatching` (4 tests), `TestNormalizedSchemaPhase2B` (1 test), `TestRovanaAPI` legacy regression & security tests (7 tests), and `TestRovanaCore` algorithmic tests (5 tests).

---

## 7. Limitations, Caveats & Next Recommended Phase

- **Fleet Requirement for Peer Offers:** Because `trips.driver_id` and `trips.vehicle_id` have strict `NOT NULL` FKs and mock drivers are never fabricated dynamically, peer-to-peer match offers created without an available verified active vehicle in `vehicles` return `409 Conflict` upon acceptance until verified fleet records exist.
- **SQLite Single-Writer Ceiling:** `BEGIN IMMEDIATE` + `WAL` + `busy_timeout=5000` handles single-node concurrency cleanly; horizontal multi-instance deployment should point `DATABASE_URL` to PostgreSQL where `lock_trip_for_write` activates `SELECT ... FOR UPDATE`.
- **Legacy Coexistence:** Existing legacy `/api/v1/trips/*` & `/api/v1/matches/*` routes and frontend pages remain connected cleanly until frontend cutover.
- **Next Recommended Phase (`Day 6 — Phase 3: Frontend Integration, Dynamic Previews & UX Polish`):** Wire frontend `/book`, `/matches`, and `/trips` to `/api/v1/ride-requests`, `/api/v1/match-offers`, `/api/v1/bookings`, and `/api/v1/shared-trips`, replace hardcoded `/book` previews, wire Decline (`invalidate`), and polish map/accessibility/mobile responsiveness.
