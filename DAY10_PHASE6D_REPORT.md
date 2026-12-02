# ROVANA — DAY 10 PHASE 6D REPORT
## Deployment Artifacts, Reverse-Proxy Configuration & PostgreSQL Portability Preparation

**Date:** November 26, 2026  
**Branch:** `day6/phase1-baseline`  
**Live Database:** Untouched (`backend/app/rovana.db`, Alembic `a1f3c5d7e901`, SQLite WAL intact)  
**Deployment Status:** Preparation only — `0` services deployed, `0` cloud resources provisioned, `0` auto-commits

---

## 1. Executive Summary

Phase 6D prepared Rovana's isolated production deployment blueprint, container definitions, Nginx reverse-proxy/WebSocket configuration, overwrite-protected SQLite/PostgreSQL backup & restore utilities, deployment environment templates, and empirical PostgreSQL portability analysis—without modifying existing local SQLite data or disrupting the `run_app.py` development flow.

---

## 2. Deployment Architecture & Container Artifacts

- **[backend/Dockerfile](file:///c:/Avishkar%20Project/backend/Dockerfile):** `python:3.14-slim`, non-root user `rovana` (`10001`), copies `backend/` without `.env` or `.db` files, checks `/api/v1/ready` via `HEALTHCHECK`, and **strictly pins `uvicorn ... --workers 1 --proxy-headers`** because WebSocket and diagnostic registries are process-local.
- **[frontend/Dockerfile](file:///c:/Avishkar%20Project/frontend/Dockerfile) & [next.config.ts](file:///c:/Avishkar%20Project/frontend/next.config.ts):** Multi-stage `node:24-alpine` build activating `output: "standalone"` strictly via `NEXT_OUTPUT_STANDALONE=true` (preserving local Windows builds), non-root `nextjs` runner, `HEALTHCHECK` against `/manifest.webmanifest`, and zero `JWT_SECRET_KEY` build args.
- **[.dockerignore](file:///c:/Avishkar%20Project/.dockerignore):** Excludes `.env*`, `*.db`, `*.db-wal`, `*.db-shm`, `backend/backups/`, `node_modules/`, `.next/`, `.git/`, and screenshots.
- **[docker-compose.yml](file:///c:/Avishkar%20Project/docker-compose.yml):** Isolates `frontend`, `backend`, and optional `postgres` (`profiles: ["postgres"]`) on `internal` network (`expose` only, no public DB/backend ports); exposes `proxy` (`nginx:1.27-alpine`) on `:80`; enforces required non-placeholder secrets via `:?`; rotates JSON logs (`10m × 3–5` files); omits Redis and Kubernetes.
- **[deploy/nginx/nginx.conf](file:///c:/Avishkar%20Project/deploy/nginx/nginx.conf):** Routes `/` → Next.js (`Cache-Control: no-cache` on `/sw.js`), `/api/` → FastAPI (`Cache-Control: no-store`), and `/api/v1/trips/*/tracking/ws` → FastAPI with `Upgrade`/`Connection` headers, `3600s` read/send timeouts, and `proxy_buffering off`; sets `server_tokens off`, `client_max_body_size 1m`, forwarded headers, and leaves HTTPS/HSTS cleanly commented behind a future TLS certificate template.
- **[.env.deploy.example](file:///c:/Avishkar%20Project/.env.deploy.example) & [DEPLOYMENT_GUIDE.md](file:///c:/Avishkar%20Project/DEPLOYMENT_GUIDE.md):** Placeholders-only template and end-to-end operations runbook.

---

## 3. PostgreSQL Portability Audit Findings

Inspection of [models.py](file:///c:/Avishkar%20Project/backend/app/models.py), [database.py](file:///c:/Avishkar%20Project/backend/app/database.py), all 6 Alembic revisions, repositories, and SQLAlchemy `postgresql.dialect()` offline DDL compilation established:
- **Already Portable:** Normalized tables (`68846ff7504b`, `9c4a1d7e2f80`, `a1f3c5d7e901`) use `DateTime(timezone=True)`, `Numeric(9, 6, asdecimal=False)`, `JSON`, dual `sqlite_where`/`postgresql_where` partial indexes, `booking_repo.atomic_write_transaction` (`BEGIN IMMEDIATE` skipped cleanly on Postgres), `booking_repo.lock_trip_for_write` (`with_for_update()` on Postgres), `tracking_repo.lock_session_for_write`, and added `pool_pre_ping=True` in `database.py` for non-SQLite engines.
- **Confirmed Migration Blockers Identified (Preserved Untouched in Live Repo):**
  1. `4f8c2a9b1e30` (`users.is_active`): `sa.Boolean()` with `server_default=sa.text('1')` (must use `sa.true()` for PostgreSQL `BOOLEAN`).
  2. `8d2b4e6f9a10` (`notifications.is_read`): `sa.Boolean()` with `server_default=sa.text('0')` (must use `sa.false()`).
  3. `8d2b4e6f9a10` (`ck_notifications_read_timestamp`): `is_read = 0 OR read_at IS NOT NULL` (must use `NOT is_read OR read_at IS NOT NULL` on PostgreSQL).
- **Additional Cutover Notes:** `psycopg` / `psycopg2` is not yet installed in `backend/requirements.txt`; legacy `094e4fa57f7d` tables use naive `DateTime()`; Postgres concurrency should also lock `RideRequestModel` (`with_for_update()`) during concurrent offer acceptance.

---

## 4. Backup & Restore Preparation

- **[scripts/db/backup_sqlite.py](file:///c:/Avishkar%20Project/scripts/db/backup_sqlite.py):** Online WAL-safe `sqlite3.Connection.backup()` via `?mode=ro`, runs `PRAGMA integrity_check`, `PRAGMA foreign_key_check`, and `alembic_version` verification, refuses overwrite without `--force`.
- **[scripts/db/restore_sqlite.py](file:///c:/Avishkar%20Project/scripts/db/restore_sqlite.py):** Validates backup integrity before any action, defaults to dry-run (`verify_only`), requires `--execute --confirm-overwrite` for existing targets, and automatically creates a timestamped pre-restore safety snapshot.
- **[scripts/db/postgres_backup_restore.py](file:///c:/Avishkar%20Project/scripts/db/postgres_backup_restore.py):** Safe `pg_dump --format=custom` / `pg_restore --exit-on-error` command generator requiring explicit `DATABASE_URL` / env credentials.

---

## 5. Verification Results & Tooling Boundaries (Observed After Final Edit)

- **Local Tooling Check:** `docker`, `nginx`, `psql`, `pg_dump`, and `psycopg`/`psycopg2`/`asyncpg` are **not installed** in this Windows environment; live `docker compose config`/`docker build`/`nginx -t` and live PostgreSQL execution remain unexecuted until run on a container host.
- **Backend Full Test Suite (`python -m unittest test_app.py -v`, including [test_phase6d_deployment.py](file:///c:/Avishkar%20Project/backend/test_phase6d_deployment.py)):** **`51 / 51` passed (`OK`, `0` failed, `0` skipped, `135.514s`)** — verified Docker/Compose/Nginx/env structural checks, end-to-end isolated WAL SQLite backup/restore + overwrite safeguards, and SQLAlchemy `postgresql.dialect()` DDL & locking behavior.
- **Frontend Test Suite (`node --test` Phases 3A–6C):** **`63 / 63` passed (`0` failed, `0` skipped, `62927.6468ms`)**.
- **Static & Production Build Checks:** `npx.cmd tsc --noEmit` -> **`exit 0`**; `npm.cmd run lint` -> **`exit 0`** (`0` errors, `3` pre-existing `no-img-element` warnings); `npm.cmd run build` -> **`exit 0`** (`14 / 14` routes).
- **Live SQLite (`backend/app/rovana.db?mode=ro`):** `PRAGMA integrity_check -> [('ok',)]`, `PRAGMA foreign_key_check -> []`, `alembic_version -> [('a1f3c5d7e901',)]` (zero live modifications).
