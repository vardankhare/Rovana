# ROVANA MOBILITY — DEPLOYMENT & OPERATIONS GUIDE
*(Phase 6D Preparation Artifact — Local SQLite Environment Preserved)*

---

## 1. Small-Production Single-Node Architecture

Rovana runs cleanly as a single-origin reverse-proxied stack tailored for small production / competition deployments without Kubernetes or microservices overhead:

```
Client Browser / Mobile PWA
   │  HTTPS (443 when TLS certs mounted) / HTTP (80 local/staging)
   ▼
Nginx Reverse Proxy (deploy/nginx/nginx.conf, public :80 / :443)
   ├── /                     ──▶ Next.js Standalone Frontend (frontend:3000, internal network)
   ├── /sw.js                ──▶ Next.js Frontend (Cache-Control: no-cache, must-revalidate)
   ├── /api/*                ──▶ FastAPI Backend (backend:8000, --workers 1, internal network)
   └── /api/v1/trips/*/tracking/ws ──▶ FastAPI WebSocket Upgrade (3600s timeout, proxy_buffering off)
                                          │
                                          ▼
                             SQLite Volume (/data/rovana.db, WAL mode)
                             OR future PostgreSQL 16 (--profile postgres)
```

### Critical Constraints
- **Single Backend Worker (`--workers 1` Mandatory):** `TrackingWebSocketManager` and `TrackingDiagnosticsRecorder` keep subscriber sockets, sequence counters, and diagnostic ring buffers in-process RAM. **Never scale Uvicorn above `--workers 1`** until live tracking moves onto a shared pub/sub broker (e.g., Redis Pub/Sub).
- **Local Development Untouched:** Running locally via `python run_app.py` (`localhost:3000` + `127.0.0.1:8000`) continues unchanged; `NEXT_OUTPUT_STANDALONE=true` activates only inside `frontend/Dockerfile`.

---

## 2. Environment Configuration

Copy [`.env.deploy.example`](file:///c:/Avishkar%20Project/.env.deploy.example) to `.env.deploy` (git-ignored) and set **required** variables before container boot:

- **Required Always:** `JWT_SECRET_KEY` (>= 32 chars, non-placeholder), `CORS_ORIGINS` (exact origin list, `*` forbidden), `NEXT_PUBLIC_API_URL`, `ADMIN_EMAILS`.
- **Production Safety Guardrails:** `ENVIRONMENT=production`, `ALLOW_RUNTIME_SMTP_CONFIG=false`, `ALLOW_DEV_CONSOLE_OTP=false`, `EXPOSE_API_DOCS=false`. FastAPI `lifespan` rejects startup if dev toggles, placeholder secrets, missing SMTP config, or inconsistent HTTPS/HSTS settings (`ENABLE_HSTS=true` without `ENABLE_HTTPS=true`, or `http://` origins when `ENABLE_HTTPS=true`) are configured.
- **TLS / HTTPS / HSTS Setup (Required for Real Production):**
  1. Provision real TLS certificates externally (e.g., Let's Encrypt Certbot `fullchain.pem` and `privkey.pem`) — **never** generate fake certificates or commit private keys (`.pem`/`.key`/`.crt` and `deploy/nginx/certs/*` are ignored in `.gitignore` and `.dockerignore`).
  2. Mount the external certificate directory read-only via `TLS_CERTS_DIR` in `.env.deploy` (mapped to `/etc/nginx/certs:ro`, with `TLS_CERT_PATH` and `TLS_KEY_PATH` set cleanly).
  3. Set `ENABLE_HTTPS=true`, `ENABLE_HSTS=true`, `SERVER_NAME=app.your-domain.example`, `CORS_ORIGINS=https://app.your-domain.example`, and `NEXT_PUBLIC_API_URL=https://app.your-domain.example/api/v1`.
  4. `deploy/nginx/start_nginx.sh` renders [`deploy/nginx/nginx.https.conf.template`](file:///deploy/nginx/nginx.https.conf.template) with port `80` `301` redirect to `https://$host$request_uri`, port `443 ssl` + `http2 on`, HSTS strictly on `:443`, `X-Forwarded-Proto $scheme`, and `wss://` WebSocket upgrades on `/api/v1/trips/*/tracking/ws`; if `ENABLE_HTTPS=true` and certificates are missing/empty, Nginx fails closed instead of serving insecurely.
  5. Keep `ENABLE_HTTPS=false` and `ENABLE_HSTS=false` **only** for local HTTP container testing or CI loopback checks (`http://localhost`).
- **SMTP & SMS Credentials:** Configure real Gmail/SMTP credentials (`SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_FROM_EMAIL`, `SMTP_TLS`, `SMTP_SSL`) and MSG91 India SMS credentials (`SMS_PROVIDER=msg91`, `MSG91_AUTH_KEY`, `MSG91_TEMPLATE_ID`, `MSG91_SENDER_ID`, `SMS_ENABLED=true`) in `.env.deploy`. See [`OTP_SETUP_GUIDE.md`](file:///OTP_SETUP_GUIDE.md) for step-by-step setup instructions.

---

## 3. Container Build, Startup & Health Checks

*(Note: Verify `docker` and `nginx` exist in your target deployment host; neither is installed on this local Windows workstation.)*

1. Build & validate configuration safely:
   ```bash
   docker compose --env-file .env.deploy config
   docker compose --env-file .env.deploy build
   ```
2. Apply Alembic migrations explicitly before traffic:
   ```bash
   docker compose --env-file .env.deploy run --rm backend alembic upgrade head
   ```
3. Start services (`proxy` publishes `:80`; `frontend`, `backend`, `postgres` stay strictly on the `internal` bridge network):
   ```bash
   docker compose --env-file .env.deploy up -d
   ```
4. **Health & Readiness Probes:**
   - **Process Liveness:** `GET /api/v1/health` (`200 {"status": "healthy"}`)
   - **Database Readiness:** `GET /api/v1/ready` (`200 {"status": "ready", "database": "connected"}` or `503` without stack/secret leakage) — wired into `backend/Dockerfile` `HEALTHCHECK`.
   - **Frontend PWA Check:** `GET /manifest.webmanifest` (`200`) — wired into `frontend/Dockerfile` `HEALTHCHECK`.
   - **Admin Tracking Observability:** Authenticated admin UI tab `"Tracking Health"` (`GET /api/v1/admin/tracking/health`) inspects active sessions, freshness, WebSocket counts, and sanitized failure reasons.
5. **Graceful Shutdown & Logs:** `docker compose stop` sends `SIGTERM` to Uvicorn, closing open WebSockets via FastAPI `lifespan` cleanup; JSON logs are rotated (`10m × 3–5` files) in `docker-compose.yml`.

---

## 4. Database Backup, Restore & PostgreSQL Migration Notes

### SQLite Online WAL Backups ([scripts/db/backup_sqlite.py](file:///c:/Avishkar%20Project/scripts/db/backup_sqlite.py))
- Uses Python `sqlite3.Connection.backup()` from read-only URI `?mode=ro`, followed by independent `PRAGMA integrity_check`, `PRAGMA foreign_key_check`, and `alembic_version` verification. Refuses overwriting an existing file without `--force`.
```bash
python scripts/db/backup_sqlite.py --source backend/app/rovana.db --dest backend/backups/rovana_backup_YYYYMMDD.db
```

### SQLite Verified Restore ([scripts/db/restore_sqlite.py](file:///c:/Avishkar%20Project/scripts/db/restore_sqlite.py))
- Defaults to read-only verification (`verify_only`). Overwriting an existing target requires explicit `--execute --confirm-overwrite` and creates a pre-restore safety snapshot automatically:
```bash
# 1. Verify archive only (no writes):
python scripts/db/restore_sqlite.py --backup backend/backups/rovana_backup_YYYYMMDD.db --target /tmp/test_restore.db
# 2. Execute restore when target database is stopped:
python scripts/db/restore_sqlite.py --backup backend/backups/rovana_backup_YYYYMMDD.db --target /data/rovana.db --execute --confirm-overwrite
```

### PostgreSQL Cutover Preparation ([scripts/db/postgres_backup_restore.py](file:///c:/Avishkar%20Project/scripts/db/postgres_backup_restore.py))
Prior to running `alembic upgrade head` against a fresh PostgreSQL instance (`--profile postgres`):
1. Install `psycopg[binary]` (`postgresql+psycopg://...` driver not yet in `requirements.txt` while SQLite remains active).
2. Remediate **3 confirmed Boolean SQLite-vs-PostgreSQL portability blockers** in migrations `4f8c2a9b1e30` & `8d2b4e6f9a10` (`sa.text('1')` → `sa.true()`, `sa.text('0')` → `sa.false()`, and `is_read = 0 OR read_at IS NOT NULL` → `NOT is_read OR read_at IS NOT NULL`).
3. Lock `RideRequestModel` alongside `TripModel` during concurrent offer acceptance in `booking_service.py` / `booking_repo.py` when running multi-connection PostgreSQL transactions.

---

## 5. Future Horizontal Scaling Path

To run `--workers > 1` or multiple backend containers safely:
1. Cut over persistent DB to PostgreSQL 16 (with `FOR UPDATE` locking + remediated Boolean defaults).
2. Replace process-local `TrackingWebSocketManager` & `TrackingDiagnosticsRecorder` RAM stores with Redis Pub/Sub channels & shared diagnostic store.
3. Introduce unified reverse-proxy `HttpOnly; Secure; SameSite=Lax` cookie session auth and edge IP rate limiting.
