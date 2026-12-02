# ROVANA — DAY 12, PHASE 7B IMPLEMENTATION REPORT
**Title:** Production-Like Infrastructure Validation & Deployment Dry Run  
**Date:** November 26, 2026  
**Branch:** `day6/phase1-baseline` (Checkpoint `0d75ab7` preserved, zero commits created)  
**Database Safety:** Live `backend/app/rovana.db` completely untouched (`PRAGMA integrity_check = ok`, `PRAGMA foreign_key_check = []`, `alembic_version = a1f3c5d7e901`, SHA-256 prefix `f7f85734e6f47753` verified identical before and after validation).

---

## 1. Infrastructure Audit

Audited every deployment configuration, container recipe, environment template, database entrypoint, migration script, backup utility, and production guardrail across the repository:
- **Container & Compose Recipes:** `backend/Dockerfile`, `frontend/Dockerfile`, `docker-compose.yml`, `.dockerignore`.
- **Reverse Proxy & Templates:** `deploy/nginx/nginx.conf`, `.env.example`, `.env.deploy.example`, `DEPLOYMENT_GUIDE.md`.
- **Database, Migrations & Concurrency:** `backend/app/database.py`, `backend/app/models.py`, `backend/alembic.ini`, `backend/alembic/env.py`, all 6 migrations under `backend/alembic/versions/`, `backend/app/repositories/booking_repo.py`, `backend/app/services/booking_service.py`.
- **App Security, Health & Rewrites:** `backend/app/main.py`, `backend/app/routers/tracking.py`, `frontend/next.config.ts`, `frontend/src/utils/securityHeaders.ts`.
- **Backup & Restore Tooling:** `scripts/db/backup_sqlite.py`, `scripts/db/restore_sqlite.py`, `scripts/db/postgres_backup_restore.py`.

---

## 2. Tool Availability (Observed on Local Windows Workstation)

| Tool / Runtime | Status | Observed Version / Detail |
| :--- | :---: | :--- |
| **Python** | Installed | `Python 3.14.0` (`FastAPI 0.128.4`, `Uvicorn 0.40.0`, `SQLAlchemy 2.0.51`, `Alembic 1.20.1`, `websockets 16.0`, `httpx 0.28.1`) |
| **Node.js / npm** | Installed | `Node v24.18.0`, `npm 11.16.0` |
| **Docker / Docker Compose** | **NOT INSTALLED** | `docker` command unavailable locally |
| **PostgreSQL (`psql`, `pg_dump`, `pg_restore`, `postgres`)** | **NOT INSTALLED** | No PostgreSQL daemon or client utilities installed locally; no `psycopg`/`psycopg2`/`asyncpg` driver installed |
| **Nginx** | **NOT INSTALLED** | `nginx` binary unavailable locally |

No system-wide packages were installed without approval. All checks lacking local daemons are reported honestly in Section 19.

---

## 3. Environment Architecture

Because Docker, PostgreSQL, and Nginx binaries are not present on this workstation, empirical runtime validation used a **strictly isolated local production-like environment** inside `%TEMP%\rovana_phase7b_infra`:
- **Isolated SQLite DBs:** `infra_primary.db`, `infra_backup.db`, and `infra_restored.db` initialized purely via `alembic upgrade head`.
- **Production-Configured Backend:** Uvicorn (`--workers 1 --proxy-headers` on `127.0.0.1:8121`) booted with `ENVIRONMENT=production`, `ALLOW_RUNTIME_SMTP_CONFIG=false`, `ALLOW_DEV_CONSOLE_OTP=false`, `EXPOSE_API_DOCS=false`, explicit `CORS_ORIGINS=http://127.0.0.1:8120`, and test-only 64-character `JWT_SECRET_KEY`.
- **Next.js Standalone Production Server:** Built cleanly with `NEXT_OUTPUT_STANDALONE=true`, `NEXT_PUBLIC_API_URL=http://127.0.0.1:8120/api/v1`, `ENABLE_HSTS=false`, and executed via `node server.js` (`PORT=3120`, matching `frontend/Dockerfile`).
- **Local Single-Origin Asyncio HTTP/WebSocket Reverse Proxy (`127.0.0.1:8120`):** Routed `/api/*` HTTP + WebSocket upgrades to Uvicorn `:8121` and frontend/PWA traffic to Next.js standalone `:3120` with `X-Real-IP`, `X-Forwarded-For`, and `X-Forwarded-Proto` forwarding headers.

---

## 4. Docker Validation

- **Verified Empirically:**
  - Verified `.dockerignore` excludes `.env`, `*.db`, `*.db-wal`, `*.db-shm`, `backend/backups/`, `frontend/node_modules/`, and `frontend/.next/`.
  - Verified `NEXT_OUTPUT_STANDALONE=true npm run build` emits `frontend/.next/standalone/server.js`, matching `frontend/Dockerfile`'s `COPY --from=builder /app/frontend/.next/standalone ./` and `CMD ["node", "server.js"]`.
  - Audited `docker-compose.yml` (`--workers 1`, non-root `USER rovana` / `USER nextjs`, `no-new-privileges:true`, isolated `internal` bridge network, no host port exposure for `backend:8000`, `frontend:3000`, or `postgres:5432`, required secret/origin variable assertions).
- **Not Executed:** Actual `docker compose config`, `docker build`, or container-to-container bridge runtime (`docker` binary unavailable locally).

---

## 5. PostgreSQL Validation

- **PostgreSQL Portability Blockers Resolved & Verified via SQLAlchemy `postgresql.dialect()` DDL Compilation:**
  - Updated `backend/app/models.py`, `4f8c2a9b1e30_admin_user_suspension_phase4a.py`, and `8d2b4e6f9a10_persistent_notifications_phase4b.py`:
    1. `users.is_active`: `server_default=sa.text('1')` -> `server_default=sa.true()`.
    2. `notifications.is_read`: `server_default=sa.text('0')` -> `server_default=sa.false()`.
    3. `ck_notifications_read_timestamp`: `'is_read = 0 OR read_at IS NOT NULL'` -> `'NOT is_read OR read_at IS NOT NULL'`.
  - Compiled `CreateTable` DDL across all **17 ORM tables** using `postgresql.dialect()`: verified `0` `BOOLEAN DEFAULT 0`, `0` `BOOLEAN DEFAULT 1`, and `0` `is_read = 0` incompatibilities (`users.is_active BOOLEAN DEFAULT true NOT NULL`, `notifications.is_read BOOLEAN DEFAULT false NOT NULL`, `CHECK (NOT is_read OR read_at IS NOT NULL)`).
- **PostgreSQL Multi-Connection Row Locking Fixed:**
  - Identified that PostgreSQL rejects `SELECT ... FOR UPDATE` on queries with `LEFT OUTER JOIN` (`joinedload`) unless scoped cleanly with `of=<Model>`. Updated `lock_trip_for_write` (`with_for_update(of=TripModel)`), `get_offer_for_booking(..., for_update=True)` (`with_for_update(of=MatchOfferModel)`), and added `lock_ride_request_for_write` (`with_for_update(of=RideRequestModel)`) in `booking_repo.py` and `booking_service.py`.
- **Not Executed:** Live PostgreSQL 16 TCP connection, live PG migration run, or live PG row-lock contention (`postgres`/`psql`/`psycopg` unavailable locally).

---

## 6. Migration Validation

- Executed full Alembic chain (`upgrade head`, `downgrade -2`, `upgrade head`) against isolated SQLite `%TEMP%\rovana_phase7b_infra\infra_primary.db`:
  - Confirmed all 17 normalized + legacy tables created at `alembic_version = a1f3c5d7e901`, `PRAGMA integrity_check = [('ok',)]`, and `PRAGMA foreign_key_check = []`.
  - Empirically verified `users.is_active` defaults to `1` (`True`), `ck_notifications_read_timestamp` rejects `(is_read=1, read_at=NULL)` with `IntegrityError`, and rollback cleanly reverts uncommitted writes.
- Also fixed `backend/alembic/env.py` so `engine` is imported only inside `run_migrations_online()` (avoiding eager driver resolution errors when `env.py` loads in non-online paths; note `app.database` module import itself still instantiates `engine`, so `alembic --sql` with a `postgresql+psycopg://` URL requires `psycopg` installed or `postgresql.dialect()` compilation).

---

## 7. Nginx Validation

- **Issue Caught & Fixed in `deploy/nginx/nginx.conf`:**
  - Inside `location ~ ^/api/v1/trips/[^/]+/tracking/ws$`, specifying `proxy_set_header Upgrade` and `proxy_set_header Connection` caused Nginx to **stop inheriting** parent `server`-level `proxy_set_header` directives (`Host`, `X-Real-IP`, `X-Forwarded-For`, `X-Forwarded-Proto`). Repeated all 4 forwarding headers explicitly inside the WebSocket location block and asserted them in `test_phase6d_deployment.py`.
- **Not Executed:** Native `nginx -t` binary syntax test and live Nginx container routing (`nginx` binary unavailable locally). Single-origin `/api/*` + frontend routing + forwarding headers were validated through our local Python asyncio proxy instead.

---

## 8. WebSocket Proxy Validation

Validated cleanly against production Uvicorn (`--workers 1 --proxy-headers`, `ENVIRONMENT=production`) behind the local single-origin proxy on `:8120`:
- Verified disallowed `Origin: https://evil.example` WebSocket handshakes are rejected.
- Verified permitted `Origin: http://127.0.0.1:8120` WebSocket connections succeed with first-frame JWT auth (zero token in URL query string), deliver `tracking.snapshot`, push real-time `route_progress` telemetry, survive backend process restart with client reconnect & snapshot resync, and deliver `tracking.terminated` cleanly on trip completion.

---

## 9. End-to-End Deployment Testing (Production-Configured Local Dry-Run Stack)

Executed multi-role end-to-end validation through `http://127.0.0.1:8120` (reverse proxy -> Next.js standalone `:3120` + Uvicorn production `:8121`):
- Verified `/`, `/manifest.webmanifest`, `/sw.js`, `/~offline` return `200` from Next.js standalone `server.js`.
- Verified `/api/v1/health` (`200`), `/api/v1/ready` (`200`), OTP `/auth/send-code` throttling (`200` -> `429`), Admin `/admin/analytics` (`200`), `/admin/tracking/health` (`200`).
- Executed full Passenger + Driver + Admin API & WebSocket journey: driver onboarding -> vehicle registration -> admin approval -> trip publish -> dual passenger matching -> atomic booking accept (`201`) -> competing seat-full accept rejection (`400/409`) -> trip start -> live GPS telemetry -> route progress -> trip complete & WS termination.
- Note: Interactive UI click-through on Next standalone `:3120` via full Playwright browser was not separately run after Phase 7A's full dev-server Playwright suite (`6/6` passed).

---

## 10. Backup and Restore Testing

Executed `scripts/db/backup_sqlite.py` and `scripts/db/restore_sqlite.py` against `%TEMP%\rovana_phase7b_infra\infra_primary.db`:
- `backup_sqlite_database`: passed `PRAGMA integrity_check = [('ok',)]`, `PRAGMA foreign_key_check = []`, `alembic_version = [('a1f3c5d7e901',)]`.
- `restore_sqlite_database`: confirmed read-only `execute=False` left target absent, and `execute=True` restored `infra_restored.db` cleanly.
- Verified table row counts (`users`, `drivers`, `vehicles`, `trips`, `trip_bookings`, `notifications`) match source cleanly, then booted Uvicorn against `infra_restored.db` and confirmed `GET /api/v1/ready` (`200`) and authenticated `GET /api/v1/bookings` (`200`) returned restored rows.
- Verified live `backend/app/rovana.db` SHA-256 remained completely unchanged (`f7f85734e6f47753...`).

---

## 11. Failure & Recovery Testing

- **Fail-Closed Config Guards (`5/5` tested via isolated Python subprocesses):** Confirmed `validate_production_configuration()` rejects startup cleanly under `ENVIRONMENT=production` for empty `JWT_SECRET_KEY`, placeholder `JWT_SECRET_KEY`, wildcard `CORS_ORIGINS=*`, `ALLOW_DEV_CONSOLE_OTP=true`, and `ALLOW_RUNTIME_SMTP_CONFIG=true`.
- **Backend Restart & WebSocket Reconnect Resync:** Terminated running production Uvicorn `:8121`, restarted cleanly on the same isolated DB, reconnected Passenger WebSocket through proxy `:8120`, and confirmed persisted `route_progress` restored accurately via `tracking.snapshot`.
- **Unreachable DB Readiness Probe:** Tested `/api/v1/ready` against an invalid DB path without exposing tracebacks/secrets.
- **Proxy Unavailable:** Verified closed proxy rejects connections cleanly.

---

## 12. Security Validation

- **Swagger/OpenAPI Disabled in Production:** Confirmed `/docs` -> `404`, `/openapi.json` -> `404`, and fixed `GET /` `root()` in `backend/app/main.py` so `"docs_url"` returns `null` (previously hardcoded `"/docs"`).
- **HTTP Security Headers (Next Standalone `:8120` & Uvicorn `:8121`):**
  - `Content-Security-Policy` excludes `'unsafe-eval'`, includes `'self'`, `ws://127.0.0.1:8120`, `geolocation=(self)` via `Permissions-Policy`.
  - `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `x-powered-by` absent, `Strict-Transport-Security` absent over HTTP, `Cache-Control: no-store` on `/api/v1/*`.
- **CORS & WebSocket Origin:** Disallowed `Origin: https://attacker.example` omitted from CORS response; disallowed WebSocket `Origin: https://evil.example` rejected cleanly.
- **Log Hygiene:** Inspected captured Uvicorn & Next standalone logs — confirmed test JWT secret and OTP codes never appeared.
- **Container & DB Privileges:** Verified `USER rovana` (`backend/Dockerfile`), `USER nextjs` (`frontend/Dockerfile`), `no-new-privileges:true` and internal network isolation (`docker-compose.yml`).

---

## 13. Regression Test Results (Executed After Final Edit)

| Check | Command | Outcome |
| :--- | :--- | :--- |
| **Backend Test Suite** | `cd backend; python -m unittest test_app.py -v` | **58 passed (`86.838s`), 0 failed, 0 skipped** |
| **Alembic Head Check** | `cd backend; alembic -c alembic.ini heads` | **`a1f3c5d7e901 (head)`** |
| **Live DB Read-Only Check** | `PRAGMA integrity_check; PRAGMA foreign_key_check; alembic_version` | `integrity: [('ok',)]`, `fk: []`, `alembic: [('a1f3c5d7e901',)]` |
| **Frontend Unit & SSR Suite** | `cd frontend; node --test <tests/*.test.mjs>` | **69 passed (`17938.1ms`), 0 failed, 0 skipped** |
| **TypeScript Check** | `cd frontend; npx.cmd tsc --noEmit` | **0 errors** |
| **ESLint Check** | `cd frontend; npm.cmd run lint` | **0 errors** (3 pre-existing `<img>` warnings) |
| **Production Next.js Build** | `cd frontend; npm.cmd run build` | **Succeeded** (`14/14` routes) |
| **Playwright E2E Suite** | `cd frontend; npx.cmd playwright test` | **6 passed (`2.6m`), 0 failed, 0 skipped** |

---

## 14. Issues Discovered

1. `deploy/nginx/nginx.conf`: WebSocket `location` block overrode `proxy_set_header` without repeating `Host`, `X-Real-IP`, `X-Forwarded-For`, and `X-Forwarded-Proto`.
2. `backend/app/models.py` + Alembic `4f8c2a9b1e30` & `8d2b4e6f9a10`: SQLite Boolean defaults (`text("1")`, `text("0")`) and check constraint (`is_read = 0 OR read_at IS NOT NULL`) failed PostgreSQL type rules.
3. `backend/app/repositories/booking_repo.py` & `booking_service.py`: `lock_trip_for_write` used unbounded `.with_for_update()` alongside `LEFT OUTER JOIN` (`joinedload`), which PostgreSQL rejects without `of=...`, and `accept_match_offer` did not row-lock `MatchOfferModel` / `RideRequestModel` on PostgreSQL.
4. `backend/app/main.py`: `root()` returned `"docs_url": "/docs"` even when production mode disabled `/docs`.
5. `frontend/next.config.ts`: API rewrite destination hardcoded `http://127.0.0.1:8000` with no env override for containerized standalone usage.
6. `backend/alembic/env.py`: Top-level `engine` import prevented offline execution when driver isn't loaded yet (`app.database` module import still creates default engine).

---

## 15. Fixes Implemented

- `deploy/nginx/nginx.conf`: Repeated `Host`, `X-Real-IP`, `X-Forwarded-For`, and `X-Forwarded-Proto` headers inside the `/api/v1/trips/[^/]+/tracking/ws` location block.
- `backend/app/models.py`, `backend/alembic/versions/4f8c2a9b1e30_admin_user_suspension_phase4a.py`, `backend/alembic/versions/8d2b4e6f9a10_persistent_notifications_phase4b.py`: Replaced SQLite Boolean integers cleanly with `sa.true()`, `sa.false()`, and `NOT is_read OR read_at IS NOT NULL`.
- `backend/app/repositories/booking_repo.py`, `backend/app/services/booking_service.py`: Scoped PostgreSQL row locking with `.with_for_update(of=TripModel)`, added `for_update=True` (`of=MatchOfferModel`) on `get_offer_for_booking`, and added `lock_ride_request_for_write` (`of=RideRequestModel`).
- `backend/test_phase6d_deployment.py`: Updated assertions to verify Nginx WebSocket forwarding headers, PostgreSQL-portable Boolean DDL (`true`/`false`/`NOT is_read`), and targeted `with_for_update(of=...)` locks.
- `backend/app/main.py`: Set `"docs_url": "/docs" if _expose_docs else None`.
- `backend/alembic/env.py`: Scoped `engine` import inside `run_migrations_online()`.
- `frontend/next.config.ts`: Added configurable `INTERNAL_API_ORIGIN` (defaulting cleanly to `http://127.0.0.1:8000`).

---

## 16. Remaining Blockers

1. **Docker/PostgreSQL/Nginx Host Availability:** Actual container builds, Docker networking isolation tests, native `nginx -t` validation, and live PostgreSQL 16 execution require a host with Docker, PostgreSQL, and Nginx installed.
2. **PostgreSQL Python Driver (`psycopg[binary]`):** Still omitted intentionally from `backend/requirements.txt` while SQLite remains the active database; must be added when activating `--profile postgres`.
3. **Single-Worker Scalability:** Multi-worker (`--workers > 1`) horizontal scaling still requires Redis Pub/Sub for WebSocket fan-out.
4. **TLS Certificates & Live SMTP:** Real HTTPS TLS mounting (`ENABLE_HSTS=true`, Nginx `:443` server block) and live SMTP credentials (`SMTP_*`) remain staging/production provisioning items.

---

## 17. Deployment Readiness Assessment

Rovana is **meaningfully closer to production deployment readiness**: all known static PostgreSQL Boolean migration blockers, PostgreSQL `FOR UPDATE` outer-join traps, Nginx WebSocket forwarding-header drops, and production `/docs` metadata leaks have been fixed and verified locally alongside Next.js standalone builds (`server.js`) and Uvicorn `--workers 1 --proxy-headers` dry runs. Remaining readiness hinges strictly on executing the untouched Docker Compose + Nginx + PostgreSQL container smoke test on an actual Linux/Docker staging host.

---

## 18. Exact Commands Executed

- `foreach ($cmd in @("docker","psql","pg_dump","pg_restore","postgres","nginx","python","node","npm")) ...`
- `$env:DATABASE_URL="postgresql+psycopg://..."; alembic -c backend/alembic.ini upgrade head --sql` (confirmed `ModuleNotFoundError: No module named 'psycopg'` when `database.py` creates PostgreSQL engine)
- `python -c "... CreateTable(t).compile(dialect=postgresql.dialect()) ..."` (verified all 17 models compile with `true`/`false`/`NOT is_read`)
- `cd frontend; $env:NEXT_OUTPUT_STANDALONE="true"; $env:NEXT_PUBLIC_API_URL="http://127.0.0.1:8120/api/v1"; $env:ENABLE_HSTS="false"; npm.cmd run build`
- `python "<scratch>/dry_run_validate.py"`
- `cd frontend; node --test <tests/*.test.mjs>; npx.cmd tsc --noEmit; npm.cmd run lint; npm.cmd run build`
- `cd backend; python -m unittest test_app.py -v; alembic -c alembic.ini heads; python -c "import sqlite3 ..."`
- `cd frontend; npx.cmd playwright test`

---

## 19. Tests Not Executed & Why

- `docker compose config` / `docker build` / `docker compose up`: `docker` and Compose are not installed on this Windows workstation.
- Live PostgreSQL 16 `alembic upgrade head`, live `pg_dump`/`pg_restore`, and multi-connection PostgreSQL row-lock contention: PostgreSQL server, client tools, and `psycopg` driver are not installed locally.
- Live Nginx daemon `nginx -t`, Nginx `443` TLS termination, and HTTP->HTTPS redirects: `nginx` binary is not installed locally.
- Real external SMTP email dispatch: intentionally avoided using real SMTP credentials.

---

## 20. Live Database Untouched Confirmation

Verified via SHA-256 checksum (`f7f85734e6f47753...`), read-only SQLite URI query (`file:app/rovana.db?mode=ro`), `PRAGMA integrity_check = [('ok',)]`, `PRAGMA foreign_key_check = []`, and `alembic_version = [('a1f3c5d7e901',)]` that [backend/app/rovana.db](file:///c:/Avishkar%20Project/backend/app/rovana.db) was neither written nor migrated during Phase 7B.
