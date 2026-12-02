# DAY 6 — PHASE 2A REPORT: DATABASE FOUNDATIONS & INTEGRITY

**Date:** November 25, 2026  
**Branch:** `day6/phase1-baseline` (Parent checkpoint `0d75ab7` on `master`)  
**Scope:** Database reliability (`WAL`, `foreign_keys=ON`, `busy_timeout`), FastAPI `lifespan` startup isolation, Alembic migration scaffolding, baseline schema verification, live schema drift inspection, and cryptographic OTP hashing at rest.

> [!NOTE]
> Phase 2A is strictly limited to database foundations and OTP storage hardening. Normalized `trips` / `trip_bookings` tables, matching engine rewrites, booking/cancellation seat locking, frontend UI changes, PWA work, and destructive database migrations remain out of scope for Phase 2B+.

---

## 1. Git Branch & Repository Safety

- **Active Branch:** `day6/phase1-baseline` (unchanged; verified prior to edits).
- **Secret & Database Ignore Check:** Verified via `git status --short --ignored`:
  - `.env` is ignored (`!! .env`).
  - Live SQLite DB is ignored (`!! backend/app/rovana.db`).
  - Database backups directory is ignored (`!! backend/backups/`).
  - `__pycache__/`, `frontend/.next/`, and `frontend/node_modules/` remain ignored.
- **No Commit Created:** Working tree changes remain uncommitted pending review/approval.

---

## 2. Database Backup Before Modification

- **Source Database:** `backend/app/rovana.db`
- **Backup Mechanism:** Online SQLite backup via Python `sqlite3.Connection.backup()` (WAL-safe, consistent snapshot).
- **Backup Artifact:** `backend/backups/rovana_pre_phase2a_20261125.db` (`81,920` bytes)
- **Original Database Preservation:** `backend/app/rovana.db` was **never** deleted, replaced, or destructively modified.

---

## 3. SQLite Reliability & Integrity Configuration

Updated `backend/app/database.py`:

- Migrated `Base` from deprecated `declarative_base()` to SQLAlchemy 2.0 `DeclarativeBase`.
- Configured `DATABASE_URL` lookup via environment variable (loaded with `python-dotenv`), defaulting to `sqlite:///.../backend/app/rovana.db`.
- Set `connect_args={"check_same_thread": False, "timeout": 10.0}` on the SQLAlchemy engine.
- Added a SQLAlchemy `@event.listens_for(engine, "connect")` listener enforcing per-connection pragmas:
  - `PRAGMA foreign_keys=ON` (enforced per connection; verified `1`)
  - `PRAGMA busy_timeout=5000` (5-second lock wait; verified `5000`)
  - `PRAGMA journal_mode=WAL` (concurrent reader/writer WAL mode; verified `wal`)
  - `PRAGMA synchronous=NORMAL`

---

## 4. Startup Lifecycle Separation (`lifespan`)

Updated `backend/app/main.py`:

- Removed top-level import-time execution of `Base.metadata.create_all(bind=engine)` and `seed_initial_demo_data()`.
- Moved both calls into `@asynccontextmanager async def lifespan(app: FastAPI)` wired into `FastAPI(..., lifespan=lifespan)`.
- Benefits:
  - Importing `backend.app.main` (e.g., by Alembic `env.py`, test runners, or tooling) no longer causes side-effect writes or table creation against `rovana.db`.
  - FastAPI runtime startup cleanly ensures tables exist and idempotently seeds missing demo rows without overwriting existing user data.
- Updated `backend/test_app.py` `TestRovanaAPI.setUp` / `tearDown` to use `TestClient(app)` as a context manager (`__enter__` / `__exit__`) against an isolated temporary SQLite test database so `lifespan` executes deterministically per test without touching `rovana.db`.

---

## 5. Alembic Migration Infrastructure & Live Schema Reconciliation Plan

### Configuration Added

- Added `alembic==1.20.1` (`Mako==1.4.3`) to `backend/requirements.txt`.
- Initialized Alembic under `backend/alembic/` and configured `backend/alembic.ini` with an empty `sqlalchemy.url =` (zero hardcoded credentials or filesystem paths).
- Updated `backend/alembic/env.py` to:
  - Load `SQLALCHEMY_DATABASE_URL` dynamically from `app.database` (honoring `DATABASE_URL`).
  - Use `target_metadata = Base.metadata` from `app.models`.
  - Enable `render_as_batch=True` for safe SQLite `ALTER TABLE` operations in future migrations.
- Authored baseline revision `backend/alembic/versions/094e4fa57f7d_baseline_schema.py` covering all 5 current ORM tables (`confirmed_trips`, `email_verifications`, `passenger_requests`, `simulation_snapshots`, `users`) and their indexes.

### Live `rovana.db` Drift Discovery & Reconciliation Plan (Stopped Before Forcing `stamp`)

Comparing `Base.metadata` against the existing live `backend/app/rovana.db` via `alembic.autogenerate.compare_metadata` found **all 5 tables and all columns present**, with **exactly 2 schema differences** (missing non-unique indexes created after Day 2's ad-hoc `ALTER TABLE`):

1. `ix_confirmed_trips_user_id` on `confirmed_trips(user_id)`
2. `ix_passenger_requests_user_id` on `passenger_requests(user_id)`

**Decision Taken:** Per Phase 2A guardrails (*stop and document the reconciliation plan rather than forcing a stamp on a diverging schema*), `alembic stamp` was **NOT** run on `backend/app/rovana.db`. Instead:
- Verified `alembic upgrade 094e4fa57f7d --sql` offline DDL generation.
- Verified `alembic upgrade head` cleanly creates all 5 tables, all expected indexes, and `alembic_version` on a fresh isolated temporary SQLite DB (`094e4fa57f7d (head)`).

**Safe Reconciliation Plan for Phase 2B (Before Normalization Revisions):**
1. Refresh backup of `backend/app/rovana.db` using `sqlite3.Connection.backup()`.
2. Run idempotent, non-destructive index creation on `backend/app/rovana.db` (or via a dedicated pre-stamp SQL reconciliation step):
   ```sql
   CREATE INDEX IF NOT EXISTS ix_confirmed_trips_user_id ON confirmed_trips (user_id);
   CREATE INDEX IF NOT EXISTS ix_passenger_requests_user_id ON passenger_requests (user_id);
   ```
3. Re-run `alembic.autogenerate.compare_metadata` and confirm `[]` (zero drift).
4. Execute `alembic stamp 094e4fa57f7d` on `backend/app/rovana.db`, then proceed with Phase 2B normalization migrations.

---

## 6. Secure OTP Hashing at Rest

Updated `backend/app/auth_jwt.py` and `backend/app/routers/auth.py`:

- Added `hash_otp_code(code: str) -> str`:
  - Generates a fresh 16-byte cryptographic random salt (`secrets.token_hex(16)`).
  - Computes a keyed HMAC-SHA256 digest using `JWT_SECRET_KEY` over `f"{salt}:{code.strip()}"`.
  - Stores format `"hmac_sha256$<salt_hex>$<digest_hex>"`.
- Added `verify_otp_hash(stored_hash: str, candidate_code: str) -> bool`:
  - Validates the `"hmac_sha256"` prefix and 3-part structure (legacy unhashed/plaintext rows are rejected cleanly).
  - Performs constant-time verification via `hmac.compare_digest`.
- Updated `/api/v1/auth/send-code` to persist `hash_otp_code(code)` in `email_verifications.code` while emailing/dispatching the raw PIN out-of-band.
- Updated `/api/v1/auth/verify-code` to call `verify_otp_hash(verification.code, code_clean)` without exposing hashes, salts, or codes in API responses or logs.
- Preserved 60-second resend cooldown (`429`), 5-attempt lockout, 10-minute UTC expiration, and single-use `is_used = True` enforcement.
- **Zero Frontend Contract Change:** Request/response payloads of `/api/v1/auth/*` did not change; OTP hashing is strictly backend storage-level. No frontend code edits were needed.

---

## 7. Files Added & Modified

| File | Action | Purpose |
| :--- | :---: | :--- |
| `backend/app/database.py` | Modified | SQLAlchemy 2.0 `DeclarativeBase`, `DATABASE_URL` env support, `connect` event listener enabling `foreign_keys=ON`, `busy_timeout=5000`, `journal_mode=WAL`, `synchronous=NORMAL`. |
| `backend/app/main.py` | Modified | Moved `create_all` and `seed_initial_demo_data()` from import time into FastAPI `lifespan`. |
| `backend/app/auth_jwt.py` | Modified | Added `hash_otp_code` and `verify_otp_hash` (salted keyed HMAC-SHA256). |
| `backend/app/routers/auth.py` | Modified | Persisted hashed OTP codes at rest and verified via `verify_otp_hash`. |
| `backend/requirements.txt` | Modified | Added `alembic==1.20.1`. |
| `backend/alembic.ini` | Added | Alembic configuration with blank `sqlalchemy.url =`. |
| `backend/alembic/env.py` | Added | Dynamic DB URL / `Base.metadata` wiring and `render_as_batch=True`. |
| `backend/alembic/versions/094e4fa57f7d_baseline_schema.py` | Added | Baseline migration revision for all 5 ORM tables & indexes. |
| `backend/test_app.py` | Modified | Added `TestClient` context-manager lifecycle, OTP hash-at-rest & reuse tests, and PRAGMA + idempotent seeding tests. |
| `backend/backups/rovana_pre_phase2a_20261125.db` | Added (Ignored) | Verified online SQLite pre-Phase 2A backup (`81,920` bytes). |
| `PROJECT_STATUS.md` | Modified | Updated project readiness & Day 6 Phase 2A completion status. |
| `DAY6_PHASE2A_REPORT.md` | Added | Phase 2A implementation & reconciliation report. |

---

## 8. Verification Results

- **Backend Startup Import:** `python -c "import backend.app.main; print('Startup import OK')"` → `Startup import OK` (exit `0`).
- **Backend Unit, Security, OTP & PRAGMA Suite:** `python -m unittest backend/test_app.py -v` → **12 / 12 tests passed** (`0.411s`), covering:
  - JWT auth enforcement, invalid/expired JWT rejection, admin RBAC, public route availability, and BOLA isolation
  - OTP rate limiting, 5-attempt lockout, expiration, single-use replay rejection, and `hmac_sha256$` database-at-rest assertion
  - SQLite `PRAGMA foreign_keys == 1`, `PRAGMA journal_mode == wal`, `PRAGMA busy_timeout == 5000`, and idempotent lifespan demo seeding
  - Core Haversine/road distance, route overlap, precedence-constrained sequencing, and fare reconciliation invariants
- **Alembic Baseline Check:**
  - `alembic history -v` → revision `094e4fa57f7d (head)` confirmed.
  - `alembic upgrade 094e4fa57f7d --sql` → valid SQLite DDL generated for all 5 tables and indexes.
  - `alembic upgrade head` on a fresh temporary SQLite DB (`DATABASE_URL`) → upgraded cleanly to `094e4fa57f7d (head)`.

---

## 9. Remaining Risks & Next Phase (Day 6 — Phase 2B)

- **Existing Unhashed Pending OTPs (Transitional):** Any `email_verifications` row written prior to Phase 2A containing a 6-digit plaintext code fails `verify_otp_hash` (since unhashed values are intentionally rejected); affected users simply request a new OTP code.
- **Schema Normalization Still Pending:** `stops_json` / `co_passengers_json` blobs, candidate match persistence, relational foreign keys across shared trips/bookings, and transaction-safe seat decrement remain scheduled for **Day 6 — Phase 2B** immediately after reconciling the 2 missing `user_id` indexes and stamping `094e4fa57f7d` on `rovana.db`.
