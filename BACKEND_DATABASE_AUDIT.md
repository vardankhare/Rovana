# ROVANA MOBILITY — DEEP BACKEND & DATABASE ARCHITECTURE AUDIT
**Date:** November 25, 2026  
**Audit Type:** Day 3 Deep Technical Audit (Strictly Read-Only — No Code or Schema Changes Performed)  
**Target System:** FastAPI Backend (`backend/app/`) & SQLite Database (`backend/app/rovana.db`)

---

## 1. EXECUTIVE SUMMARY

A complete, read-only source code inspection and live SQLite schema/metadata examination was conducted across the Rovana backend and database layers.

**Verdict:** While Day 2 security hardening successfully stabilized authentication (RFC 7519 HS256 JWT, OTP rate/attempt limits, route guards, and BOLA checks), the **underlying backend architecture and database schema are NOT structurally ready for a live multi-user ride-sharing application.** 

The backend operates as a **single-passenger prototype layered over static mock fixtures and process-global volatile memory**:
- **Zero User-to-User Matching**: Real ride requests stored in SQLite are never matched against one another; [`MatchingEngine`](file:///c:/Avishkar%20Project/backend/app/engine/matcher.py#L123-L156) pairs requests solely against 14 hardcoded dictionaries in [`DEMO_PASSENGER_REQUESTS`](file:///c:/Avishkar%20Project/backend/app/engine/mock_data.py#L77-L288).
- **Zero Referential Integrity**: SQLite operates with `PRAGMA foreign_keys = 0` (disabled), `journal_mode = delete`, zero `FOREIGN KEY` constraints across all 5 tables, and missing indexes on columns added via ad-hoc alteration (`passenger_requests.user_id`, `confirmed_trips.user_id`).
- **Volatile Global State & Privacy Cross-Contamination**: Match candidates (`CACHE_MATCHES`, `LAST_RUN_MATCHES` in [`matches.py`](file:///c:/Avishkar%20Project/backend/app/routers/matches.py#L20-L21)), simulation metrics (`SIMULATION_STATE`), and runtime SMTP globals reside in Python worker memory—causing 404 failures on restart, `match_id` collisions across users, and global visibility of the last search via `GET /api/v1/matches`.
- **Single-Rider Trip Model**: `confirmed_trips` merges vehicle dispatch attributes with single-passenger fare metrics into one flat table, making shared multi-passenger bookings, dynamic seat inventory, and partial cancellations impossible to represent relationally.

Transitioning to production requires normalizing the trip/booking schema, persisting match offers with expiration TTLs, introducing a proper service/repository layer, adopting Alembic migrations, and pairing real database requests.

---

## 2. CURRENT BACKEND ARCHITECTURE

### 2.1 Observed Directory Structure (`backend/`)
- [`main.py`](file:///c:/Avishkar%20Project/backend/app/main.py): FastAPI app instantiation, top-level DB table creation (`Base.metadata.create_all`), demo seeding, CORS middleware, router mounting under `/api/v1`, root & health endpoints.
- [`database.py`](file:///c:/Avishkar%20Project/backend/app/database.py): SQLAlchemy `create_engine` (SQLite `check_same_thread=False`), `SessionLocal`, legacy `declarative_base()`, and `get_db()` dependency generator.
- [`models.py`](file:///c:/Avishkar%20Project/backend/app/models.py): 5 ORM classes (`PassengerRequestModel`, `ConfirmedTripModel`, `SimulationSnapshotModel`, `UserModel`, `EmailVerificationModel`).
- [`schemas.py`](file:///c:/Avishkar%20Project/backend/app/schemas.py): Pydantic request/response contracts (mixes Pydantic v2 `@field_validator` with deprecated v1 `class Config: from_attributes = True`).
- [`auth_jwt.py`](file:///c:/Avishkar%20Project/backend/app/auth_jwt.py): Pure-Python RFC 7519 HS256 JWT issuance/verification + `get_current_user`, `get_optional_current_user`, `get_current_admin`.
- [`mailer.py`](file:///c:/Avishkar%20Project/backend/app/mailer.py): OTP generator (`secrets`), synchronous `smtplib` sender, and runtime global SMTP settings.
- [`locations.py`](file:///c:/Avishkar%20Project/backend/app/locations.py): Hardcoded list of 14 Mumbai locations (`LOCATIONS`) + `find_or_create_location()` fallback helper.
- `routers/`: [`auth.py`](file:///c:/Avishkar%20Project/backend/app/routers/auth.py), [`trips.py`](file:///c:/Avishkar%20Project/backend/app/routers/trips.py), [`matches.py`](file:///c:/Avishkar%20Project/backend/app/routers/matches.py), [`analytics.py`](file:///c:/Avishkar%20Project/backend/app/routers/analytics.py), [`locations.py`](file:///c:/Avishkar%20Project/backend/app/routers/locations.py).
- `engine/`: [`geo.py`](file:///c:/Avishkar%20Project/backend/app/engine/geo.py), [`fare_calculator.py`](file:///c:/Avishkar%20Project/backend/app/engine/fare_calculator.py), [`matcher.py`](file:///c:/Avishkar%20Project/backend/app/engine/matcher.py), [`mock_data.py`](file:///c:/Avishkar%20Project/backend/app/engine/mock_data.py).
- [`test_app.py`](file:///c:/Avishkar%20Project/backend/test_app.py): 11 unit and API integration tests (`unittest`).

### 2.2 Well-Structured Components
- **Clear API Prefixing**: Unified `/api/v1` router versioning across domain modules.
- **Modular Algorithmic Engine**: Geometric math, stop sequencing, and fare allocation sit independently in `backend/app/engine/` and do not directly depend on HTTP request/response types.
- **Reusable Dependency Injection**: `get_db`, `get_current_user`, and `get_current_admin` isolate SQLAlchemy session scoping and authentication cleanly via `Depends(...)`.

### 2.3 Poorly Structured Components & Architectural Flaws
- **No Service or Repository Layer**: Business logic, ORM queries, and state transitions live directly inside router functions (`trips.py`, `matches.py`, `auth.py`), creating tight coupling to HTTP transport.
- **Module-Global Mutable State**: `CACHE_MATCHES`, `LAST_RUN_MATCHES` (`matches.py`), `SIMULATION_STATE` (`analytics.py`), and `SMTP_*` globals (`mailer.py`) break statelessness and fail under multi-worker deployment (`uvicorn --workers > 1`).
- **Import-Time Database Side Effects**: [`main.py`](file:///c:/Avishkar%20Project/backend/app/main.py#L22-L167) imports `asynccontextmanager` on line 8 without using it, executing `Base.metadata.create_all(bind=engine)` and `seed_initial_demo_data()` synchronously at module import time instead of inside FastAPI `lifespan`.
- **Blocking Synchronous I/O**: Every route handler is synchronous `def`. Notably, `send_code` invokes blocking `smtplib.SMTP(..., timeout=8)` inline on the request thread instead of dispatching via `BackgroundTasks` or a worker queue.
- **Missing Dependency Manifest**: Zero `requirements.txt` or `pyproject.toml` exists in `backend/` to pin and reproduce Python package versions (`fastapi`, `sqlalchemy`, `uvicorn`, `pydantic`, `python-dotenv`, `httpx`).
- **No Real-Time Transport**: Verified via repository-wide inspection that zero WebSocket endpoints (`/ws/`) or server-sent event streams exist in backend or frontend code.
- **No-Op Schema Validator**: [`TripRequestCreate.validate_different_locations`](file:///c:/Avishkar%20Project/backend/app/schemas.py#L28-L32) is an empty stub (`return v`), letting invalid identical origin/destination pairs bypass schema validation in `MatchRunRequest.custom_request`.
- **Ad-Hoc Unstructured Logging**: Uses raw `print()` calls in `mailer.py` and `auth_jwt.py` without Python `logging`, log levels, or request correlation IDs.
- **Duplicated Ownership Guard Logic**: `is_admin = ...; is_owner = ...` authorization checks are duplicated verbatim across `get_trip`, `cancel_trip`, `get_trip_fare`, `get_trip_request`, and `run_matching`.

---

## 3. EXISTING DATABASE SCHEMA (LIVE `rovana.db` INSPECTION)

Read-only `PRAGMA` and `sqlite_master` inspection of [`backend/app/rovana.db`](file:///c:/Avishkar%20Project/backend/app/rovana.db) confirmed:
- `PRAGMA foreign_keys`: `0` (Disabled)
- `PRAGMA journal_mode`: `delete` (Standard rollback journal, not `WAL`)
- **Total Tables**: 5 (`passenger_requests`, `confirmed_trips`, `simulation_snapshots`, `users`, `email_verifications`)

| Table | Observed Rows | Primary Key | Actual SQLite Indexes | Foreign Keys | Structural Observations |
| :--- | :---: | :--- | :--- | :---: | :--- |
| **`users`** | 4 | `id` (`VARCHAR`) | `ix_users_id`, UNIQUE `ix_users_email` | **None** | `phone` unused (`NULL`); no `updated_at` or `is_active` column. |
| **`email_verifications`** | 4 | `id` (`VARCHAR`) | `ix_email_verifications_id`, `ix_email_verifications_email` | **None** | Stores 6-digit `code` in plaintext; `is_used`, `expires_at`, `attempts`, `max_attempts` columns present. |
| **`passenger_requests`** | 8 | `id` (`VARCHAR`) | `ix_passenger_requests_id` ONLY | **None** | **Schema Drift**: ORM specifies `index=True` on `user_id`, but live SQLite DDL lacks an index on `user_id`. No `lat`/`lng` stored; `status` never transitions from `"active"`. |
| **`confirmed_trips`** | 3 | `id` (`VARCHAR`) | `ix_confirmed_trips_id` ONLY | **None** | **Schema Drift**: ORM specifies `index=True` on `user_id`, missing in SQLite DDL. Zero indexes on `match_id`, `status`, `request_id`. Mixes vehicle dispatch data with 1 passenger's fares; stores stops/co-passengers in JSON blobs. |
| **`simulation_snapshots`** | 0 | `id` (`VARCHAR`) | `ix_simulation_snapshots_id` | **None** | Defined in ORM and created in DB, but completely unused across all routers. |

---

## 4. RELATIONSHIP ANALYSIS

1. **Zero Relational Integrity (`ForeignKeys: []`)**: Neither `models.py` nor `rovana.db` defines any `FOREIGN KEY` constraint. Deleting or altering a user in `users` leaves orphaned records in `passenger_requests` and `confirmed_trips`.
2. **Broken Trip ↔ Request Link**: In [`matches.py`](file:///c:/Avishkar%20Project/backend/app/routers/matches.py#L149), `accept_match` sets `request_id=f"req_{current_user.id[:6]}"` instead of referencing an actual `passenger_requests.id`, completely severing relational traceability between a booking request and its resulting trip.
3. **Inability to Model Shared Rides (`1 Trip : N Passengers`)**: Because `confirmed_trips` stores a single `user_id`, `user_solo_fare`, and `user_pooled_fare` on the parent trip row, two real co-passengers sharing one vehicle cannot join the same trip record without duplicating the entire cab/driver entity.
4. **Missing Core Domain Entities**: Drivers (`FICTIONAL_DRIVERS`), locations (`LOCATIONS`), vehicles, candidate match offers (`CACHE_MATCHES`), stops (`stops_json`), and passenger fare ledgers are either hardcoded in Python memory or embedded as untyped JSON blobs rather than normalized database tables.
5. **Seeded Anonymous Ownership Leak**: [`seed_initial_demo_data()`](file:///c:/Avishkar%20Project/backend/app/main.py#L24-L165) creates `ROV-UP714` and `ROV-CP209` with default `user_id = 'usr_anonymous'`, and [`trips.py`](file:///c:/Avishkar%20Project/backend/app/routers/trips.py#L120-L163) explicitly permits any commuter to view and **cancel** any `'usr_anonymous'` row—allowing Commuter A to cancel demo rows visible to Commuter B.

---

## 5. DATA FLOW ANALYSIS

```
[Frontend Page] ──(Bearer JWT)──▶ [FastAPI Router] ──▶ [Engine / SQLite] ──▶ [Response]
```

| Workflow | Actual Observed Data Flow & State Flaws |
| :--- | :--- |
| **Registration & OTP Login** | `POST /auth/send-code` → writes plaintext PIN to `email_verifications` → sync `smtplib` (8s timeout) or redacted log → `POST /auth/verify-code` validates PIN + writes/updates `users` + returns HS256 JWT → Frontend stores JWT in `localStorage`. |
| **User Profile** | `GET /auth/me` queries `users` via validated JWT `sub`. Update/phone persistence endpoints do not exist. |
| **Create Ride Request** | `POST /trips/requests` validates pickup != drop, calls `find_or_create_location()` (silently defaults unknown IDs to `(19.0760, 72.8777)`), inserts `passenger_requests` with `status="active"`. |
| **Search & Generate Matches** | `POST /matches/run` loads user request (if `request_id` supplied) → calls `MatchingEngine.find_matches_for_request()` → **ignores SQLite `passenger_requests` pool**, runs solely against 14 dicts in `DEMO_PASSENGER_REQUESTS` → overwrites global `CACHE_MATCHES` & `LAST_RUN_MATCHES`. |
| **Retrieve Matches (`GET`)** | `GET /api/v1/matches` (`matches.py` L91-112) returns process-global `LAST_RUN_MATCHES` **without filtering by user**. User B calling `GET /matches` can view User A's last search results. |
| **Accept Match & Confirm** | `POST /matches/{match_id}/accept` looks up `CACHE_MATCHES[match_id]` (returns **404** after any server restart) → saves flat row to `confirmed_trips` with `distance_km = m.detour_km + 10.0` (ignoring real calculated route distance) and dummy `request_id` → **never updates original `passenger_requests.status`** or co-passenger availability. |
| **Cancel Trip** | `POST /trips/{trip_id}/cancel` flips `confirmed_trips.status = "cancelled"`. Does not release seats, update any request row, or recalculate co-passenger fares. |
| **Fare Calculation** | Computed accurately per candidate pair inside `fare_calculator.py` (`allocation_reconciled == True`); granular `passenger_breakdowns` array is returned in match response but discarded on `accept_match`. |
| **Admin Analytics** | `GET /analytics/summary` adds raw `COUNT(*)` from `confirmed_trips`/`passenger_requests` onto hardcoded constants in `SIMULATION_STATE`, returning static arrays for all charts. `POST /analytics/demo/reset` updates in-memory `SIMULATION_STATE` only (`simulation_snapshots` table remains empty). |

---

## 6. MATCHING ENGINE ANALYSIS (`engine/matcher.py`, `geo.py`, `fare_calculator.py`)

### Confirmed Strengths
- Exact mathematical penny-reconciliation invariant (`sum(pooled_fares) == total_pooled_fare`) enforced in [`fare_calculator.py`](file:///c:/Avishkar%20Project/backend/app/engine/fare_calculator.py#L158-L165).
- Strict pickup-before-dropoff precedence verification in [`solve_optimal_sequence()`](file:///c:/Avishkar%20Project/backend/app/engine/matcher.py#L82-L121).
- Transparent, explainable match score formula (40% corridor overlap, 30% detour savings, 20% time alignment, 10% fare savings).

### Critical & High Weaknesses (Unsuitable for Live Multi-User Production)
1. **Hardcoded Mock Pool Only**: [`MatchingEngine.__init__`](file:///c:/Avishkar%20Project/backend/app/engine/matcher.py#L124-L126) pulls from `DEMO_PASSENGER_REQUESTS`. Two real authenticated commuters searching the same route at the same time will **never match with each other**.
2. **Volatile Non-Unique Match IDs**: `match_id = f"match_{idx+1}_{cand['id']}"` ([`matcher.py`](file:///c:/Avishkar%20Project/backend/app/engine/matcher.py#L326)) is neither scoped to `user_id` nor globally unique. Concurrent searches by two users pairing with the same mock candidate generate identical IDs (`match_1_req_01`), causing silent cache overwrites and race conditions in `CACHE_MATCHES`.
3. **Strictly Limited to 2-Party Grouping**: Lines 184–205 build a fixed 4-stop pair (`usr_me` + 1 candidate). Despite advertising 4-seat Sedans and 6-seat SUVs, the engine cannot group 3 or 4 independent passengers.
4. **Factorial Complexity Explosion**: `solve_optimal_sequence` brute-forces `itertools.permutations(stops_input)`. Extending beyond 2 passengers hits $6! = 720$, $8! = 40,320$, and $12! = 479\text{M}$ permutations, causing severe CPU blocking. Moreover, it never validates **in-vehicle occupancy** mid-route (whether simultaneous pickups exceed capacity before the first drop-off).
5. **Driver Double-Booking**: Line 241 selects `self.drivers[idx % len(self.drivers)]` deterministically by loop index with zero fleet availability, shift, or overlapping-time checks.
6. **Constraint Blind Spots & Bugs**:
   - **Capacity Pre-Filter Bug**: Line 165 hard-caps `total_riders > 4` *before* checking if the selected vehicle on line 242 is a 6-seater `SUV`.
   - **Midnight Wraparound Failure**: `time_str_to_minutes("23:55")` (`1435`) vs `"00:05"` (`5`) computes `abs(1430) > u_window + 10`, failing all midnight-spanning matches.
   - **Asymmetric Time Window**: Line 170 checks only `u_window + 10` without honoring the co-passenger's `time_window_mins`, while `start_mins = min(u_time, c_time) + 5` (line 247) can schedule pickup earlier than a passenger's requested departure.
   - **Ignored Request Fields**: `luggage` volume compatibility and `accessibility_needed` constraints collected by [`schemas.py`](file:///c:/Avishkar%20Project/backend/app/schemas.py#L25-L26) are completely ignored during matching and driver selection.
   - **Flat Road Circuity Heuristic**: `geo.py` applies a uniform `1.28 * haversine` factor, misestimating actual road distances across Mumbai bridges, coastal corridors, and creeks.

---

## 7. TRIP LIFECYCLE & CONSISTENCY AUDIT

1. **Creation**: `POST /trips/requests` creates a `PassengerRequestModel` row (`status="active"`).
2. **Matching**: `POST /matches/run` evaluates candidate pairs in memory, leaving DB unchanged.
3. **Acceptance**: `POST /matches/{id}/accept` writes to `confirmed_trips` with `status="upcoming"`. However:
   - Original `passenger_requests.status` stays `"active"` permanently (never transitions to `"matched"`).
   - No concurrency guard / row lock prevents double-accepting the same passenger or vehicle seat across concurrent requests.
   - Conflicting fallback distance (`distance_km = m.detour_km + 10.0`) persists inaccurate trip mileage vs the calculated `fare_summary.total_pooled_distance_km`.
4. **Completion**: There is **NO endpoint or job** in the entire backend capable of transitioning a trip from `"upcoming"` to `"in_progress"` or `"completed"`. Only the hardcoded seed row `ROV-CP209` has `"completed"` status.
5. **Cancellation**: `POST /trips/{id}/cancel` transitions `"upcoming"` → `"cancelled"` (`400` if already cancelled or completed). It never notifies or updates co-passenger bookings or reverts request states.
6. **Re-acceptance Anomaly**: [`matches.py`](file:///c:/Avishkar%20Project/backend/app/routers/matches.py#L139-L144) allows re-activating a `"cancelled"` trip if `accept_match` is called again with the same `match_id`, without re-checking time expiry, driver availability, or co-passenger status.

---

## 8. PERSISTENCE & STORAGE AUDIT

| Artifact / State | Storage Mechanism | Survives Server Restart? | Risk Level |
| :--- | :--- | :---: | :--- |
| Users & Email Verifications | SQLite (`backend/app/rovana.db`) | **Yes** | Low (lacks automated backups / WAL) |
| Requests & Confirmed Trips | SQLite (`backend/app/rovana.db`) | **Yes** | Medium (lacks FK integrity & indexes) |
| **Pending Match Offers** (`CACHE_MATCHES`) | Python `dict` in RAM | **No** ❌ | **Critical** (active user checkout returns 404 after reload) |
| **Recent Match Search** (`LAST_RUN_MATCHES`) | Python `list` in RAM | **No** ❌ | **High** (shared cross-user leak + lost on restart) |
| **Analytics Benchmarks** (`SIMULATION_STATE`) | Python `dict` in RAM | **No** ❌ | **Medium** (resets to static defaults on restart) |
| **Runtime SMTP Settings** (`mailer.py` globals) | Python module globals in RAM | **No** ❌ | **Medium** (lost across restarts & workers) |
| **Location Presets & Drivers** | Static Python lists | Static code | Low (requires code edit & redeploy to add hubs/drivers) |

- **Database Path Fragility**: `rovana.db` sits inside `backend/app/rovana.db` (source code directory) instead of an isolated data volume, and there is zero automated backup, WAL checkpointing, or disaster recovery mechanism.

---

## 9. API & DATABASE PERFORMANCE AUDIT

1. **Missing Indexes on Active Filter Columns**:
   - Live SQLite `PRAGMA index_list` confirmed `passenger_requests.user_id` and `confirmed_trips.user_id`, `match_id`, `status`, and `request_id` have **no database indexes**—every `GET /trips` or `GET /trips/requests` forces a full table scan (`O(N)`).
2. **Unbounded Queries & Missing Pagination**:
   - `list_trips()`, `list_trip_requests()`, and `get_locations()` execute `.all()` with zero `LIMIT` / `OFFSET` pagination or `status` defaults, risking unbounded memory and payload growth over time.
3. **Unexpired Record Accumulation**:
   - `email_verifications` rows are marked `is_used = True` and never pruned or purged by any cleanup routine.
4. **Blocking SMTP Socket Call**:
   - `smtplib.SMTP` (up to 8s timeout) executes synchronously inside `send_code`, tying up an ASGI worker thread per registration/login attempt.
5. **SQLite Concurrency Constraints**:
   - Default `journal_mode = delete` blocks concurrent readers during writes and risks `SQLITE_BUSY` errors under even moderate concurrent traffic (`create_trip_request` + `verify_code` + `accept_match`).
6. **Match Engine Compute Scaling**:
   - Currently iterates linearly (`O(M)` over 14 candidates) with `O(K!)` stop permutations; without bounding boxes / geohash / R-tree pre-filtering or heuristic insertion, latency will degrade nonlinearly as active DB requests grow past hundreds of concurrent users.

---

## 10. DATABASE MIGRATION READINESS

- **Migration Framework**: **None** (`alembic.ini` and `alembic/` do not exist).
- **Schema Evolution State**: Currently handled by `Base.metadata.create_all(bind=engine)` at startup (`main.py` L22), which skips tables that already exist—causing **silent drift** between `models.py` ORM definitions (which declare indexes on `user_id`) and live `rovana.db` DDL (which lacks those indexes).
- **MVP Suitability vs Production**:
  - **SQLite** (with `WAL` mode, `PRAGMA foreign_keys=ON`, and proper indexes managed via **Alembic**) is sufficient for local development and single-node competition evaluation.
  - **PostgreSQL (+ PostGIS)** is strongly recommended for multi-worker cloud deployment to gain row-level locking (`SELECT ... FOR UPDATE`), native timezone-aware timestamps (`TIMESTAMPTZ`), real connection pooling, concurrent writes, and spatial bounding-box indexing.
- **Portability Traps Observed**: Raw `ALTER TABLE` scripts, `DATETIME` stored without timezone offsets (causing naive/aware Python comparisons noted in `auth.py`), and JSON column usage must be standardized cleanly via SQLAlchemy types + Alembic revisions prior to PostgreSQL cutover.

---

## 11. CRITICAL & HIGH-PRIORITY FINDINGS

| ID | Finding Title | Severity | Affected Modules / Evidence | Status | Impact & Recommended Solution |
| :---: | :--- | :---: | :--- | :--- | :--- |
| **ARCH-01** | **Matching Engine Operates on Static Mock Pool Only** | **CRITICAL** | [`matcher.py`](file:///c:/Avishkar%20Project/backend/app/engine/matcher.py#L125) (`DEMO_PASSENGER_REQUESTS`), [`matches.py`](file:///c:/Avishkar%20Project/backend/app/routers/matches.py#L81) | **Confirmed** (Code Inspection) | Real user requests never match with one another. **Fix**: Feed active DB `passenger_requests` (within time/spatial corridor filters) into `MatchingEngine` behind a `PoolService`, keeping mock data strictly as an explicit opt-in seeder. |
| **DB-01** | **Single-Rider Denormalized Trip Table Prevents True Ride Sharing** | **CRITICAL** | [`models.py`](file:///c:/Avishkar%20Project/backend/app/models.py#L31-L61) (`ConfirmedTripModel`) | **Confirmed** (DDL & ORM) | Cannot represent multiple real users sharing one vehicle, dynamic seat occupancy, or partial cancellations. **Fix**: Split into `trips`, `trip_passengers`, `trip_stops`, `drivers`, and `vehicles` tables. |
| **ARCH-02** | **Volatile In-Memory Match Cache & Cross-User Match Leak** | **CRITICAL** | [`matches.py`](file:///c:/Avishkar%20Project/backend/app/routers/matches.py#L20-L21), L103-112 (`CACHE_MATCHES`, `LAST_RUN_MATCHES`), [`matcher.py`](file:///c:/Avishkar%20Project/backend/app/engine/matcher.py#L326) | **Confirmed** (Code Inspection) | Server restarts cause `404` on match accept; duplicate `match_id` keys collide across users; `GET /matches` exposes another user's last search. **Fix**: Persist `match_offers` table in DB scoped by `user_id`, unique UUID `id`, and `expires_at` TTL. |
| **DB-02** | **Complete Absence of Foreign Keys & `PRAGMA foreign_keys = 0`** | **HIGH** | [`rovana.db`](file:///c:/Avishkar%20Project/backend/app/rovana.db) (`PRAGMA foreign_keys = 0`, `ForeignKeys: []`), [`database.py`](file:///c:/Avishkar%20Project/backend/app/database.py) | **Confirmed** (Live DB PRAGMA) | Orphaned requests/trips, zero cascade guarantees, and unvalidated `user_id` links. **Fix**: Enable SQLite `PRAGMA foreign_keys=ON` via SQLAlchemy `connect` event listener and define real `ForeignKey(...)` constraints via Alembic rebuild. |
| **LIFE-01** | **Broken Request-to-Trip Transition & Missing State Machine** | **HIGH** | [`matches.py`](file:///c:/Avishkar%20Project/backend/app/routers/matches.py#L149-L176), [`trips.py`](file:///c:/Avishkar%20Project/backend/app/routers/trips.py) | **Confirmed** (Code Inspection) | `accept_match` sets synthetic `request_id=f"req_{id}"`, leaves `passenger_requests.status="active"`, writes wrong `distance_km = detour + 10.0`, and no endpoint completes active trips. **Fix**: Require `request_id` on accept, enforce atomic transaction locking seat + marking request `"matched"`, and add trip lifecycle transitions. |
| **DATA-01** | **Shared `'usr_anonymous'` Access Permits Cross-User Demo Cancellation** | **HIGH** | [`main.py`](file:///c:/Avishkar%20Project/backend/app/main.py#L31), [`trips.py`](file:///c:/Avishkar%20Project/backend/app/routers/trips.py#L120-L163) | **Confirmed** (Code & DDL) | Any commuter can cancel `'usr_anonymous'` demo trips affecting all other commuters. **Fix**: Make seed data read-only demo templates or clone per-user onboarding sample trips, and remove `'usr_anonymous'` from shared write/cancel permissions. |
| **DB-03** | **No Database Migration Framework & Observed Live Schema Drift** | **HIGH** | No `alembic/` present; `rovana.db` lacks `user_id` indexes declared in [`models.py`](file:///c:/Avishkar%20Project/backend/app/models.py#L13-L32) | **Confirmed** (Live DB PRAGMA) | Schema changes cannot evolve safely across environments. **Fix**: Adopt **Alembic** and generate an authoritative baseline migration sync. |
| **ALG-01** | **Matching Logic Gaps: Driver Double-Booking, `SUV` Block, Midnight Wrap & `O(K!)` Scaling** | **HIGH** | [`matcher.py`](file:///c:/Avishkar%20Project/backend/app/engine/matcher.py#L94-L248) | **Confirmed** (Code Inspection) | Driver `idx % 5` double-books vehicles; capacity hard-cap `> 4` blocks 6-seat SUVs; midnight rides fail `abs()` check; factorial permutations freeze beyond 4 passengers. **Fix**: Check driver shifts, compute capacity per vehicle tier, use circular midnight-safe time diff, and use insertion heuristics for >2 riders. |

---

## 12. MEDIUM, LOW & INFORMATIONAL FINDINGS

| ID | Finding Title | Severity | Affected Files / Evidence | Status | Recommendation |
| :---: | :--- | :---: | :--- | :--- | :--- |
| **SEC-RES-01** | **Plaintext OTP Stored at Rest in `email_verifications`** | **MEDIUM** | [`models.py`](file:///c:/Avishkar%20Project/backend/app/models.py#L90), [`auth.py`](file:///c:/Avishkar%20Project/backend/app/routers/auth.py#L161) | **Confirmed** (DDL & Code) | Hash OTP PINs using SHA-256 + per-record salt (or HMAC with server secret) before storing in DB. |
| **PERF-01** | **Synchronous Blocking `smtplib` I/O on Request Thread** | **MEDIUM** | [`mailer.py`](file:///c:/Avishkar%20Project/backend/app/mailer.py#L130-L150), [`auth.py`](file:///c:/Avishkar%20Project/backend/app/routers/auth.py#L150) | **Confirmed** (Code Inspection) | Offload SMTP dispatch to FastAPI `BackgroundTasks` or async mailer (`aiosmtplib`) with retry queue. |
| **ARCH-03** | **Static Analytics Dictionary & Unused `simulation_snapshots` Table** | **MEDIUM** | [`analytics.py`](file:///c:/Avishkar%20Project/backend/app/routers/analytics.py#L20-L92), [`models.py`](file:///c:/Avishkar%20Project/backend/app/models.py#L63-L77) | **Confirmed** (Live DB rows=0) | Compute SQL aggregations (`SUM`, `AVG`, `GROUP BY`) from real trip/passenger records and persist simulation runs to `simulation_snapshots`. |
| **VAL-01** | **No-Op Schema Validator & Silent Custom Location Fallback** | **MEDIUM** | [`schemas.py`](file:///c:/Avishkar%20Project/backend/app/schemas.py#L28-L32), [`locations.py`](file:///c:/Avishkar%20Project/backend/app/locations.py#L152-L167), [`matcher.py`](file:///c:/Avishkar%20Project/backend/app/engine/matcher.py#L23-L29) | **Confirmed** (Code Inspection) | Validate `pickup != dropoff` and `HH:MM` regex at Pydantic schema level (`@model_validator`), and require valid DB locations or explicit client coordinates. |
| **PERF-02** | **Unbounded Query Sets & SQLite `DELETE` Journal Mode** | **MEDIUM** | [`trips.py`](file:///c:/Avishkar%20Project/backend/app/routers/trips.py#L118), [`rovana.db`](file:///c:/Avishkar%20Project/backend/app/rovana.db) (`journal_mode=delete`) | **Confirmed** (Live DB PRAGMA) | Add pagination (`limit`/`offset`) on list endpoints and enable `PRAGMA journal_mode=WAL` + `busy_timeout=5000` for SQLite. |
| **MAINT-01** | **Missing Python `requirements.txt` & Import-Time DB Side Effects** | **MEDIUM** | `backend/` directory, [`main.py`](file:///c:/Avishkar%20Project/backend/app/main.py#L22-L167) | **Confirmed** (Filesystem & Code) | Generate pinned `backend/requirements.txt`; move DB init/seeding into `@asynccontextmanager async def lifespan(app)`. |
| **MAINT-02** | **Legacy SQLAlchemy `declarative_base()` & Pydantic v1 `class Config:`** | **LOW** | [`database.py`](file:///c:/Avishkar%20Project/backend/app/database.py#L6), [`schemas.py`](file:///c:/Avishkar%20Project/backend/app/schemas.py#L50) | **Confirmed** (Code Inspection) | Migrate to `sqlalchemy.orm.DeclarativeBase` and `model_config = ConfigDict(from_attributes=True)`. |
| **ARCH-04** | **Code Duplication & Unstructured `print()` Logging** | **LOW** | [`trips.py`](file:///c:/Avishkar%20Project/backend/app/routers/trips.py), [`matcher.py`](file:///c:/Avishkar%20Project/backend/app/engine/matcher.py#L214-L235), `mailer.py` | **Confirmed** (Code Inspection) | Extract ownership/polyline helpers and adopt Python `logging` with JSON formatting. |
| **INFO-01** | **Verified Core Invariants & Absence of WebSockets** | **INFO** | [`fare_calculator.py`](file:///c:/Avishkar%20Project/backend/app/engine/fare_calculator.py), repo grep | **Confirmed** | Fare reconciliation invariant (`sum == total`) is exact; zero WebSocket tracking endpoints exist in source code today. |

---

## 13. RECOMMENDED BACKEND ARCHITECTURE

Preserve FastAPI, SQLAlchemy, Pydantic, and the modular geometric/fare engine (`engine/geo.py`, `engine/fare_calculator.py`), while introducing clean **layered separation**:

```
backend/app/
├── core/
│   ├── config.py           # Typed Pydantic Settings (env validation, CORS, DB URL)
│   ├── security.py         # JWT creation/validation, OTP hashing, RBAC dependencies
│   └── logging.py          # Structured logging configuration
├── db/
│   ├── session.py          # Engine (SQLite WAL+FK pragmas or Postgres pool) & Async/Sync Session
│   ├── base.py             # SQLAlchemy 2.0 DeclarativeBase
│   └── seed.py             # Explicit CLI/dev-only deterministic dataset seeder
├── models/                 # Normalized SQLAlchemy ORM models with explicit ForeignKeys
├── schemas/                # Strict Pydantic v2 validation & response contracts
├── repositories/           # Pure DB CRUD & atomic transactional queries
├── services/               # Business logic orchestration (MatchingService, TripService, AuthService, MailService)
├── engine/                 # Pure stateless math/routing engine (Geo, FareCalculator, StopOptimizer)
├── routers/                # Thin HTTP controllers calling Services only
└── main.py                 # App factory + Lifespan manager + Exception handlers
```

### Key Trade-offs & Justification
- **Keep FastAPI + SQLAlchemy**: Best-in-class speed, native OpenAPI docs, already cleanly integrated with your Python mathematical engine; zero rewrite justified.
- **Database Choice**:
  - *MVP / Local & Small Cloud Demo*: **SQLite + WAL mode + `PRAGMA foreign_keys=ON` + Alembic**. Zero infrastructure cost, preserves current prototype data.
  - *Production Multi-User Scale*: **PostgreSQL 16 (+ PostGIS)** managed via SQLAlchemy URL switch (`DATABASE_URL`). Required once concurrent bookings or multi-worker deployments begin, enabling `SELECT FOR UPDATE` seat locks and geospatial indexes.
- **Background Jobs & Realtime**: Start with FastAPI `BackgroundTasks` for non-blocking OTP email dispatch and expired offer pruning; only introduce Redis/Celery or WebSockets once real driver mobile telemetry is built.

---

## 14 & 15. RECOMMENDED DATABASE ARCHITECTURE & FUTURE SCHEMA IMPROVEMENTS

```mermaid
erDiagram
    USERS ||--o| DRIVERS : "registers as"
    USERS ||--o{ PASSENGER_REQUESTS : submits
    USERS ||--o{ MATCH_OFFERS : receives
    USERS ||--o{ TRIP_BOOKINGS : holds
    LOCATIONS ||--o{ PASSENGER_REQUESTS : "pickup / dropoff"
    DRIVERS ||--o{ VEHICLES : drives
    DRIVERS ||--o{ TRIPS : assigned_to
    VEHICLES ||--o{ TRIPS : operates
    TRIPS ||--|{ TRIP_BOOKINGS : contains
    PASSENGER_REQUESTS ||--o| TRIP_BOOKINGS : fulfills
    TRIPS ||--|{ TRIP_STOPS : routes
    TRIPS ||--o{ FARE_LEDGER : settles

    USERS {
        string id PK
        string email UK
        string full_name
        string phone
        string role "commuter | driver | admin"
        boolean is_verified
        boolean is_active
        datetime created_at
        datetime updated_at
    }
    LOCATIONS {
        string id PK
        string name
        string category
        float lat
        float lng
        string address
        boolean is_popular
    }
    DRIVERS {
        string id PK
        string user_id FK
        string license_number UK
        float rating
        int total_trips
        boolean is_available
    }
    VEHICLES {
        string id PK
        string driver_id FK
        string category "Mini | Sedan | SUV"
        string model
        string plate_number UK
        int seat_capacity
        string fuel_type
        boolean wheelchair_accessible
    }
    PASSENGER_REQUESTS {
        string id PK
        string user_id FK
        string pickup_location_id FK
        string drop_location_id FK
        datetime target_departure_utc
        int time_window_mins
        int seat_count
        float max_detour_km
        string luggage_type
        boolean accessibility_needed
        string status "active | matched | expired | cancelled"
        datetime created_at
    }
    MATCH_OFFERS {
        string id PK
        string requester_id FK
        string candidate_request_id FK
        string driver_id FK
        int match_score
        float overlap_pct
        float estimated_pooled_distance_km
        int estimated_user_fare
        json snapshot_stops
        string status "pending | accepted | rejected | expired"
        datetime expires_at
        datetime created_at
    }
    TRIPS {
        string id PK
        string driver_id FK
        string vehicle_id FK
        string status "upcoming | en_route | in_progress | completed | cancelled"
        int total_seat_capacity
        int seats_occupied
        float total_distance_km
        int total_duration_min
        int total_pooled_fare
        datetime scheduled_start_utc
        datetime created_at
    }
    TRIP_BOOKINGS {
        string id PK
        string trip_id FK
        string user_id FK
        string request_id FK
        string status "confirmed | boarded | dropped | cancelled"
        int seats_booked
        int solo_fare_inr
        int pooled_fare_inr
        int savings_inr
        string cancellation_reason
        datetime created_at
    }
    TRIP_STOPS {
        string id PK
        string trip_id FK
        string booking_id FK
        int sequence_order
        string stop_type "pickup | dropoff"
        string location_name
        float lat
        float lng
        datetime eta_utc
        string status "pending | arrived | completed"
    }
    FARE_LEDGER {
        string id PK
        string trip_id FK
        string booking_id FK
        int amount_inr
        string entry_type "charge | refund | demo_estimate"
        boolean reconciled
        datetime created_at
    }
```

### Essential Structural Upgrades
- Enforce `ON DELETE RESTRICT` for trips/bookings with financial or audit records, and `ON DELETE CASCADE` for ephemeral `email_verifications` / `match_offers`.
- Store all timestamps consistently as timezone-aware UTC (`DateTime(timezone=True)`).
- Store `email_verifications.code_hash` (SHA-256/HMAC) instead of plaintext 6-digit PINs.
- Index foreign keys and hot query predicates: `(user_id, status)`, `(status, target_departure_utc)`, `(email, is_used, created_at)`, and `(match_offers.expires_at)`.

---

## 16 & 17. PRIORITIZED IMPLEMENTATION RECOMMENDATIONS

| Phase | Priority | Deliverable | Addresses Findings |
| :---: | :---: | :--- | :--- |
| **Phase 1** | **CRITICAL** | **Initialize Alembic + Enable SQLite FK/WAL + `requirements.txt`** | `DB-02`, `DB-03`, `PERF-02`, `MAINT-01` |
| **Phase 2** | **CRITICAL** | **Normalize Core Schema (`trips`, `trip_bookings`, `trip_stops`, `drivers`, `locations`, `match_offers`) & Hash OTPs at Rest** | `DB-01`, `DATA-01`, `SEC-RES-01` |
| **Phase 3** | **CRITICAL** | **DB-Backed `MatchingService` & `MatchOffer` TTL Persistence** (Pair real DB requests, fix `match_id` collisions, honor luggage/accessibility/SUV seats/midnight wrap, mark requests `"matched"` atomically) | `ARCH-01`, `ARCH-02`, `LIFE-01`, `ALG-01` |
| **Phase 4** | **HIGH** | **Extract Thin Router + Service/Repository Layer & Async OTP Mailer** (Move startup into `lifespan`, add Pydantic `HH:MM` & distinct-location validators, offload `smtplib` to `BackgroundTasks`) | `PERF-01`, `VAL-01`, `ARCH-04` |
| **Phase 5** | **MEDIUM** | **Real SQL Analytics Aggregation & Pagination** (Query real DB records, persist `simulation_snapshots`, add `?limit=&offset=`) | `ARCH-03`, `PERF-02` |
| **Phase 6** | **PRE-DEPLOY** | **PostgreSQL Switch Readiness** (Point `DATABASE_URL` to managed PostgreSQL with connection pooling and row locks `with_for_update()`) | SQLite scaling limits |

---

## 18. RISKS & UNVERIFIED AREAS

1. **Multi-Worker Runtime Concurrency Not Stress-Tested**: Per audit-only rules, destructive load/concurrency tests against `rovana.db` were intentionally omitted; race conditions (`CACHE_MATCHES` collisions, double bookings, `SQLITE_BUSY`) are verified via code and PRAGMA inspection.
2. **Third-Party OSRM Rate Limits**: While backend `geo.py` uses offline Haversine approximations, frontend road-geometry snapping calls public `router.project-osrm.org`; heavy production traffic would require self-hosting OSRM or caching road polylines in backend DB.
3. **Production SMTP Provider Behavior**: Only local unconfigured SMTP mode was executed in backend test runs; production TLS handshake latency and deliverability across Gmail/SES/SendGrid remain unverified live.
