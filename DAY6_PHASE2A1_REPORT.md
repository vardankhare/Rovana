# DAY 6 — PHASE 2A.1 REPORT: LIVE DATABASE MIGRATION BASELINE RECONCILIATION

**Date:** November 25, 2026  
**Branch:** `day6/phase1-baseline` (Parent checkpoint `0d75ab7` on `master`)  
**Scope:** Reconcile missing `user_id` indexes on live `backend/app/rovana.db`, inspect baseline revision `094e4fa57f7d`, verify Alembic metadata compatibility, safely stamp `094e4fa57f7d` without touching existing rows or tables, and re-verify backend integrity & tests.

> [!NOTE]
> Phase 2A.1 strictly avoided trip normalization, new booking tables, matching engine edits, destructive migrations, table drops/rebuilds, or record deletions.

---

## 1. Branch & Git Safety Verification

- **Current Branch:** `day6/phase1-baseline` (confirmed prior to DB actions).
- **Uncommitted Changes Preserved:** All prior Phase 1 and Phase 2A uncommitted files remained untouched.
- **Sensitive & DB Ignore Verification (`git status --short --ignored`):**
  - `.env` (`!! .env`), `backend/app/rovana.db` (`!! backend/app/rovana.db`), and `backend/backups/` (`!! backend/backups/`) remain properly git-ignored.

---

## 2. Backup Verification (Pre-Reconciliation & Post-Stamp)

- **Backup File:** `backend/backups/rovana_pre_phase2a_20261125.db` (`81,920` bytes — preserved unmodified, not overwritten).
- **Integrity Check (Pre- & Post-Reconciliation):** `PRAGMA integrity_check` → `ok`.
- **Backup Baseline Counts:** `confirmed_trips: 3`, `email_verifications: 4`, `passenger_requests: 8`, `simulation_snapshots: 0`, `users: 4`.

---

## 3. Baseline Migration Inspection (`094e4fa57f7d_baseline_schema.py`)

Inspected the full contents of `backend/alembic/versions/094e4fa57f7d_baseline_schema.py` against `backend/app/models.py` and live `backend/app/rovana.db` `PRAGMA table_info(...)` / `PRAGMA index_list(...)`:

- **Tables Covered (5/5):** `confirmed_trips` (28 cols), `email_verifications` (10 cols), `passenger_requests` (15 cols), `simulation_snapshots` (12 cols), `users` (7 cols).
- **Non-Destructive `upgrade()`:** Contains exclusively `op.create_table(...)` and `op.create_index(...)` statements — zero `drop_table`, `drop_column`, `drop_index`, `alter_column`, or data-mutation operations.
- **Column & Constraint Parity:** Exact match on all 5 table names, all column names, nullability (`NOT NULL` vs nullable), primary keys, and unique constraints (`ix_users_email` unique).
- **`downgrade()` Behavior Documented:** Drops all 5 baseline tables and their indexes in reverse dependency order (`users`, `simulation_snapshots`, `passenger_requests`, `email_verifications`, `confirmed_trips`). Because `094e4fa57f7d` has `down_revision = None`, running `alembic downgrade base` would drop all live tables and data; therefore `downgrade()` must **only** be invoked for isolated temporary test database teardown and never against live `rovana.db`.

---

## 4. Index Reconciliation on Live `backend/app/rovana.db`

Pre-reconciliation inspection confirmed neither `user_id` index existed (`ix_confirmed_trips_user_id` absent, `ix_passenger_requests_user_id` absent). Executed idempotent, non-destructive index creation directly on `backend/app/rovana.db` without altering or recreating tables:

```sql
CREATE INDEX IF NOT EXISTS ix_confirmed_trips_user_id ON confirmed_trips (user_id);
CREATE INDEX IF NOT EXISTS ix_passenger_requests_user_id ON passenger_requests (user_id);
```

- Verified post-creation via `PRAGMA index_info(...)`:
  - `ix_confirmed_trips_user_id` → column `'user_id'` (`[(0, 27, 'user_id')]`)
  - `ix_passenger_requests_user_id` → column `'user_id'` (`[(0, 14, 'user_id')]`)
- All 9 application/schema indexes now match `models.py` and `094e4fa57f7d`: `ix_confirmed_trips_id`, `ix_confirmed_trips_user_id`, `ix_email_verifications_email`, `ix_email_verifications_id`, `ix_passenger_requests_id`, `ix_passenger_requests_user_id`, `ix_simulation_snapshots_id`, `ix_users_email`, `ix_users_id`.

---

## 5. Schema Compatibility Comparison Results

Re-ran Alembic metadata comparison against live `backend/app/rovana.db` after adding both indexes:

1. **Structural Comparison (`compare_type=False`):**
   - `compare_metadata(..., opts={"compare_type": False})` → **`0` diffs (`[]`)**.
   - Confirms 100% parity on tables, column names, nullability, primary keys, unique constraints, and all 9 indexes.
2. **Type-Aware Comparison (`compare_type=True`, Alembic 1.20 default / `alembic check`):**
   - Reported **3 explained SQLite dialect-reflection differences**:
     - `confirmed_trips.user_id`: DB reflects `TEXT` (`DEFAULT usr_anonymous`) vs ORM `sa.String()` (`VARCHAR`)
     - `passenger_requests.user_id`: DB reflects `TEXT` (`DEFAULT usr_anonymous`) vs ORM `sa.String()` (`VARCHAR`)
     - `users.role`: DB reflects `TEXT` (`DEFAULT commuter`) vs ORM `sa.String()` (`VARCHAR`)
   - **Root Cause & Assessment:** These 3 columns were originally added via pre-Alembic Day 2 `ALTER TABLE ... ADD COLUMN ... TEXT DEFAULT ...` statements, whereas SQLAlchemy `CREATE TABLE` emits `VARCHAR` for `sa.String()`. In SQLite, `TEXT` and unbounded `VARCHAR` share the identical **`TEXT` type affinity** and runtime behavior, and changing `TEXT` to `VARCHAR` in SQLite requires a table rebuild (prohibited in Phase 2A.1). Because these 3 diffs are fully explained, non-functional type-spelling equivalences, they do **not** invalidate baseline revision `094e4fa57f7d`.

---

## 6. Alembic Stamping & Data Preservation Verification

- Executed `alembic stamp 094e4fa57f7d` in `backend/` against live `backend/app/rovana.db` (`Running stamp_revision  -> 094e4fa57f7d`, exit `0`; no upgrade/recreation executed).
- **Alembic State:**
  - `alembic_version` table rows: `[('094e4fa57f7d',)]`
  - `alembic current`: `094e4fa57f7d (head)`
  - `alembic history -v`: `Rev: 094e4fa57f7d (head)`, `Parent: <base>`
- **Data Preservation Row Counts (Pre- vs Post-Stamp Exact Match):**

| Table | Before Phase 2A.1 | After Index Reconcile & Stamp |
| :--- | :---: | :---: |
| `confirmed_trips` | `3` | `3` |
| `email_verifications` | `4` | `4` |
| `passenger_requests` | `8` | `8` |
| `simulation_snapshots` | `0` | `0` |
| `users` | `4` | `4` |
| `alembic_version` *(new)* | `—` | `1` (`094e4fa57f7d`) |

---

## 7. Verification Suite Results

- **Database Integrity:** `PRAGMA integrity_check` on live `rovana.db` → `ok`; backup `rovana_pre_phase2a_20261125.db` → `ok` (`81,920` bytes).
- **SQLAlchemy Session PRAGMAs (`SessionLocal()`):**
  - `PRAGMA foreign_keys` → `1`
  - `PRAGMA journal_mode` → `wal`
  - `PRAGMA busy_timeout` → `5000`
- **Backend Startup:** `python -c "import backend.app.main; print('Startup import OK')"` → `Startup import OK` (exit `0`).
- **Backend Unit & Security Tests:** `python -m unittest backend/test_app.py -v` → **12 / 12 tests passed** (`0.487s`).

---

## 8. Files Changed in Phase 2A.1

| Target | Change |
| :--- | :--- |
| `backend/app/rovana.db` *(git-ignored live SQLite DB)* | Added `ix_confirmed_trips_user_id` & `ix_passenger_requests_user_id` non-destructively; stamped `alembic_version = 094e4fa57f7d`. Zero existing records or tables altered/deleted. |
| `DAY6_PHASE2A1_REPORT.md` | Added Phase 2A.1 reconciliation & stamping report. |
| `PROJECT_STATUS.md` | Updated status to reflect completed baseline index reconciliation and live DB stamp. |

*(Zero application Python, frontend TypeScript, ORM model, or Alembic script code changes were required.)*

---

## 9. Remaining Issues for Phase 2B

- **Alembic `compare_type=True` `TEXT` vs `VARCHAR` Reflection Noise:** Running `alembic check` or `alembic revision --autogenerate` against live `rovana.db` currently emits 3 spurious `modify_type` entries (`TEXT()` → `String()`) on `confirmed_trips.user_id`, `passenger_requests.user_id`, and `users.role`. During Phase 2B, either strip those benign `TEXT` → `String` diffs when reviewing/generating the normalization migration (where tables like `confirmed_trips` and `passenger_requests` are normalized anyway) or configure a custom SQLite `compare_type` helper in `backend/alembic/env.py`.
- **Pending Normalized Shared-Trip Architecture:** Shared `trips`, `trip_bookings`, `trip_stops`, persistent `match_offers`, and real multi-user DB matching remain scheduled for **Day 6 — Phase 2B**.
