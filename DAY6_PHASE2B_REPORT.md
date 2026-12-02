# DAY 6 — PHASE 2B REPORT: NORMALIZED SHARED-TRIP DATABASE ARCHITECTURE

**Date:** November 25, 2026  
**Branch:** `day6/phase1-baseline` (Parent checkpoint `0d75ab7` on `master`)  
**Scope:** Strictly database & SQLAlchemy 2.x ORM architecture + additive Alembic migration (`68846ff7504b`) creating normalized multi-passenger tables alongside untouched legacy tables and data.

> [!NOTE]
> Phase 2B introduced zero API route changes, matching engine rewrites, booking/cancellation endpoint changes, frontend edits, WebSockets, payments, or destructive data migrations.

---

## 1. Git Branch, Baseline & Backup Verification

- **Active Branch:** `day6/phase1-baseline`
- **Starting Alembic Revision:** `094e4fa57f7d (head)` → Upgraded to `68846ff7504b (head)`
- **Secrets & DB Ignore Hygiene:** Verified via `git status --short --ignored` (`.env`, `backend/app/rovana.db`, `backend/backups/` ignored; existing uncommitted changes preserved; no commits created).
- **Backups Verified (Unmodified & Untouched):**
  - Pre-Phase 2A backup: `backend/backups/rovana_pre_phase2a_20261125.db` (`81,920` bytes, `PRAGMA integrity_check -> ok`)
  - Pre-Phase 2B backup: `backend/backups/rovana_pre_phase2b_20261125.db` (`106,496` bytes, WAL-safe `sqlite3.Connection.backup()`, `PRAGMA integrity_check -> ok`, `alembic_version = [('094e4fa57f7d',)]`)

---

## 2. Schema Design & Justification for `ride_requests`

### Architectural Assessment of Legacy `passenger_requests`

Direct database inspection of `backend/app/rovana.db` established that all 8 existing legacy rows in `passenger_requests` carry `user_id = 'usr_anonymous'`, which has no matching row in `users` (`4` real registered users exist). Legacy `passenger_requests` also stores departure as an undated `"HH:MM"` string (`pickup_time`), lacks `FOREIGN KEY` references to `users` and `locations`, and lacks `CHECK` constraints enforcing valid request statuses or distinct locations.

Because Phase 2B requires strict FK ownership, timezone-aware departure date/time, and invalid-status blocking **without altering legacy tables or migrating/deleting legacy data**, a dedicated normalized **`ride_requests`** entity (`RideRequestModel`) was justified and added alongside the 7 required new entities, with a nullable unique FK bridge `legacy_request_id -> passenger_requests.id` (`ON DELETE SET NULL`). Both `passenger_requests` and legacy APIs remain 100% functional while new normalized workflows bind strictly to `users` and `locations`.

### Normalized Entity Overview (SQLAlchemy 2.x Typed ORM in `backend/app/models.py`)

Retained `users` (`UserModel`) as the single user identity table (adding Python-only ORM `relationship(...)` attributes with zero DDL change to `users`) and implemented 8 PostgreSQL-compatible normalized entities using `Numeric(9, 6, asdecimal=False)`, `DateTime(timezone=True)`, and RFC 4122 UUID v4 string keys (`String(64)`):

1. **`locations` (`LocationModel`)**: Hub/coordinate directory (`latitude`, `longitude` checked within WGS84 `[-90, 90]` / `[-180, 180]`), human-readable `address`, `city`, `category` enum (`Station | Airport | Business | Residential | Hub | Custom`), optional hub slug PK compatibility & unique short `code`.
2. **`drivers` (`DriverModel`)**: 1:1 unique FK `user_id -> users.id` (`ON DELETE RESTRICT`) preventing duplicate driver profiles per user; explicit `status` (`pending_verification | active | inactive | suspended | offline`), `verification_status` (`unverified | pending | verified | rejected`), `verified_at`, unique `license_number`, checked `rating` (`1.0..5.0`) and `total_trips >= 0`.
3. **`vehicles` (`VehicleModel`)**: Owned by `driver_id -> drivers.id` (`ON DELETE CASCADE`), unique `plate_number`, `category` (`Mini | Sedan | SUV | EV`), `status` (`active | maintenance | inactive | retired`), **explicit separation of `total_seat_capacity` (`2..9`, includes driver) vs `passenger_seat_capacity` (`1 <= passenger < total_seat_capacity`)** preventing driver-seat miscalculation.
4. **`ride_requests` (`RideRequestModel`)**: Owned by `user_id -> users.id` (`ON DELETE CASCADE`), nullable unique `legacy_request_id -> passenger_requests.id`, `pickup_location_id` & `drop_location_id` FKs -> `locations.id` (`ON DELETE RESTRICT`, `CHECK pickup != drop`), `departure_at` (`DateTime(timezone=True)`), checked `time_window_mins`, `seat_count`, `max_detour_km`, `luggage_tier` (`none | small | cabin | large`), `accessibility_needed`, strict `status` (`active | matched | cancelled | expired`), and composite unique `(id, user_id)` enabling DB-level ownership FKs.
5. **`trips` (`TripModel`)**: One shared vehicle dispatch (`driver_id -> drivers.id`, `vehicle_id -> vehicles.id`, both `ON DELETE RESTRICT`), optional `origin_location_id` / `destination_location_id`, `scheduled_departure_at` + lifecycle timestamps (`started_at`, `completed_at`, `cancelled_at`), checked `status` (`scheduled | upcoming | in_progress | completed | cancelled`), bounded `seat_capacity` (`1..8`) & `0 <= seats_booked <= seat_capacity`, and no duplicated passenger JSON blobs.
6. **`match_offers` (`MatchOfferModel`)**: Persistent match candidates replacing RAM caches; composite FK `fk_match_offers_requester_ownership` `(requester_request_id, requester_user_id) -> ride_requests(id, user_id)` making cross-user request/offer spoofing impossible at DB level; target checks (`candidate_request_id != requester_request_id` and at least one of `candidate_request_id`, `target_trip_id`, `proposed_vehicle_id`); valid `expires_at > created_at`; and mutual-exclusion `CHECK` constraints blocking invalid acceptance/rejection states.
7. **`trip_bookings` (`TripBookingModel`)**: Links passenger `user_id`, `trip_id`, optional `ride_request_id`, and optional unique `match_offer_id`; composite FK `(ride_request_id, user_id) -> ride_requests(id, user_id)`; `seats_allocated` (`1..6`), itemized fares (`solo_fare_inr`, `pooled_fare_inr`, `savings_amount_inr`, `savings_pct`), cancellation audit (`cancelled_at`, `cancellation_reason`), and **partial unique indexes** (`uq_trip_bookings_active_request`, `uq_trip_bookings_active_trip_user`) enforcing single active booking per request/user-trip while preserving historical cancelled rows cleanly.
8. **`trip_stops` (`TripStopModel`)**: Ordered stops (`sequence_order >= 1`, `UNIQUE (trip_id, sequence_order)`), `stop_type` (`pickup | dropoff | waypoint`), composite FK `(booking_id, trip_id) -> trip_bookings(id, trip_id)` guaranteeing passenger stops belong to the same trip as their booking, location reference + `Numeric(9, 6)` coords, ETA/actual timestamps, and `status`.

---

## 3. Entity Relationship Architecture

```mermaid
erDiagram
    USERS ||--o| DRIVERS : "1:1 driver_profile"
    USERS ||--o{ RIDE_REQUESTS : "submits"
    USERS ||--o{ MATCH_OFFERS : "receives"
    USERS ||--o{ TRIP_BOOKINGS : "holds"
    LOCATIONS ||--o{ RIDE_REQUESTS : "pickup / dropoff"
    LOCATIONS ||--o{ TRIPS : "origin / destination"
    LOCATIONS ||--o{ TRIP_STOPS : "references"
    DRIVERS ||--o{ VEHICLES : "owns"
    DRIVERS ||--o{ TRIPS : "operates"
    VEHICLES ||--o{ TRIPS : "assigned_to"
    PASSENGER_REQUESTS ||--o| RIDE_REQUESTS : "legacy_request_id bridge"
    RIDE_REQUESTS ||--o{ MATCH_OFFERS : "requester / candidate"
    RIDE_REQUESTS ||--o{ TRIP_BOOKINGS : "fulfills"
    TRIPS ||--o{ TRIP_BOOKINGS : "contains (1:N)"
    TRIPS ||--o{ TRIP_STOPS : "routes (ordered)"
    TRIP_BOOKINGS ||--o{ TRIP_STOPS : "passenger stops"
    MATCH_OFFERS ||--o| TRIP_BOOKINGS : "materializes"
```

---

## 4. Constraints & Indexes Summary

- **Referential Integrity & Delete Policies:** `ON DELETE RESTRICT` across trip/booking financial & fleet anchors (`trips.driver_id`, `trips.vehicle_id`, `drivers.user_id`, `trip_bookings.trip_id`, `trip_bookings.user_id`, `trip_bookings.ride_request_id`, `locations` FKs); `ON DELETE CASCADE` for owned sub-resources (`vehicles.driver_id`, `ride_requests.user_id`, `match_offers.requester_*`, `trip_stops.trip_id`, `trip_stops.booking_id`); `ON DELETE SET NULL` for optional links (`legacy_request_id`, `candidate_request_id`, `target_trip_id`, `proposed_vehicle_id`, `match_offer_id`).
- **Domain & Invariant `CHECK` Constraints:** Enum checks on all `status`/`category`/`stop_type`/`luggage_tier` fields; WGS84 coordinate bounds; `passenger_seat_capacity < total_seat_capacity`; `seats_booked <= seat_capacity`; `pickup_location_id != drop_location_id`; `expires_at > created_at`; terminal timestamp consistency & mutual exclusion checks on `trips`, `match_offers`, and `trip_bookings`.
- **Uniqueness & Performance Indexes (`34` new indexes across the 8 tables, `43` total non-autoindexes in live DB):** Includes partial unique indexes (`WHERE status IN ('pending', 'confirmed', 'boarded') ...`) supporting both SQLite and PostgreSQL, composite query indexes (`ix_ride_requests_status_departure`, `ix_trips_status_departure`, `ix_match_offers_user_status_expiry`, `ix_trip_bookings_user_status`, `ix_trip_stops_trip_seq`), and `UNIQUE (trip_id, sequence_order)`.

---

## 5. Alembic Migration Details (`68846ff7504b`)

- **Revision:** `68846ff7504b_normalized_shared_trip_schema.py` (`down_revision = '094e4fa57f7d'`).
- **Additive Only:** Offline DDL inspection (`alembic upgrade 094e4fa57f7d:68846ff7504b --sql`) confirmed `upgrade()` only executes `CREATE TABLE` and `CREATE [UNIQUE] INDEX` for the 8 new tables and updates `alembic_version`. Zero `ALTER TABLE` or data mutations touch legacy tables.
- **Scoped Downgrade:** `downgrade()` drops only the indexes and 8 new tables in strict reverse dependency order without touching legacy tables or rows.

---

## 6. Verification Results

### Temporary SQLite Database Verification (Executed First on Isolated Clone of `rovana.db`)

- **Migration Cycle:** `alembic upgrade 094e4fa57f7d -> 68846ff7504b`, `alembic downgrade 094e4fa57f7d` (verified only 8 new tables dropped and legacy counts identical), and re-`upgrade head` all passed cleanly.
- **Metadata Parity:** `compare_metadata` reported **`0` diffs** across all 8 new tables (with zero SQLAlchemy `SAWarning`s under `warnings.simplefilter("error")`).
- **Schema Enforcement Verified:** Confirmed `IntegrityError` rejections on missing FKs, duplicate driver per user, `passenger_seat_capacity >= total_seat_capacity`, invalid status strings, `pickup == drop`, cross-user `match_offer` ownership spoofing, invalid accepted state without timestamp, `seats_booked > seat_capacity`, duplicate active booking per request, duplicate stop `sequence_order`, cross-trip `booking_id` on `trip_stops`, and `RESTRICT` user deletion. Verified 2-step stop reordering, 1 trip with multiple co-passenger bookings & 4 ordered stops, and cancelled booking history preservation + replacement booking under partial unique indexes.

### Live Database Migration & Full Test Suite (`backend/app/rovana.db`)

- **Migration Applied:** `alembic upgrade head` → `094e4fa57f7d -> 68846ff7504b (head), normalized_shared_trip_schema` (exit `0`).
- **Live Schema & Integrity:** `PRAGMA integrity_check` → `ok`; `alembic_version` → `[('68846ff7504b',)]`; `14` application/version tables present; `43` explicit indexes present; SQLAlchemy session PRAGMAs active (`foreign_keys=1`, `journal_mode=wal`, `busy_timeout=5000`).
- **Legacy Data Preservation (Zero Modification):** `confirmed_trips: 3`, `email_verifications: 4`, `passenger_requests: 8`, `simulation_snapshots: 0`, `users: 4` (new tables initialized empty at `0` rows).
- **Startup & Test Suite:**
  - `python -c "import backend.app.main; print('Startup import OK')"` → `Startup import OK`.
  - `python -m unittest backend/test_app.py -v` → **13 / 13 tests passed** (`2.153s`), including the new permanent `TestNormalizedSchemaPhase2B.test_alembic_normalized_schema_constraints_and_relationships` test against an isolated temporary DB.

---

## 7. Files Changed

| File | Change |
| :--- | :--- |
| `backend/app/models.py` | Retained all 5 legacy ORM classes; added 8 SQLAlchemy 2.x normalized models + ORM relationships on `UserModel`. |
| `backend/alembic/versions/68846ff7504b_normalized_shared_trip_schema.py` | Added additive migration creating the 8 normalized tables, constraints, and indexes (`downgrade()` drops only those 8 tables). |
| `backend/test_app.py` | Added `TestNormalizedSchemaPhase2B` validating isolated Alembic schema, constraints, partial unique indexes, and multi-passenger trips. |
| `backend/backups/rovana_pre_phase2b_20261125.db` *(ignored)* | Verified WAL-safe pre-Phase 2B backup (`106,496` bytes). |
| `backend/app/rovana.db` *(ignored)* | Applied additive migration `68846ff7504b`; all legacy rows intact. |
| `DAY6_PHASE2B_REPORT.md` & `PROJECT_STATUS.md` | Documented Phase 2B implementation, verification, and next roadmap phase. |

---

## 8. Remaining Risks & Next Recommended Phase (`Day 6 — Phase 2C`)

- **SQLite `UNIQUE (trip_id, sequence_order)` Non-Deferrable Constraint:** SQLite rejects `DEFERRABLE` clauses on `UNIQUE` constraints (`CREATE TABLE`), so `uq_trip_stops_trip_sequence` is enforced immediately on each statement. Future Phase 2C stop-reordering service logic must shift affected sequence numbers via a temporary positive offset inside the transaction (e.g. `+1000` then final `1..N`), which is already verified cleanly in SQLite and PostgreSQL.
- **SQLite Seat-Locking Concurrency:** Phase 2B prepares `trips.seats_booked <= seat_capacity` at DB level; Phase 2C must pair it with atomic `BEGIN IMMEDIATE` / conditional `UPDATE trips SET seats_booked = seats_booked + :n WHERE id = :id AND seats_booked + :n <= seat_capacity` (and `with_for_update()` on PostgreSQL) during match acceptance and cancellation.
- **Next Recommended Phase (`Phase 2C — Repository/Service Layer, Real Seeding & API Cutover`):** Seed Mumbai hub `locations` plus dev drivers/vehicles idempotently in a service/seed module, wire `RideRequestModel` / `MatchOfferModel` / `TripModel` / `TripBookingModel` / `TripStopModel` repositories & services cleanly, enable real user-to-user matching + atomic accept/reject/cancel/complete endpoints, and address the pre-Phase 2A `compare_type` reflection noise if autogenerating Phase 2C+ revisions.
