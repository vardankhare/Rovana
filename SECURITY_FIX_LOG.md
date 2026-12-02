# ROVANA MOBILITY — DAY 2 SECURITY FIX LOG
**Date:** November 25, 2026  
**Engineer:** Senior Backend Security Engineer (Google Antigravity)  
**Scope:** Security Hardening, OTP Protection, RFC 7519 JWT Authentication, RBAC & Frontend Auth Integration

---

## 1. ISSUES FIXED

1. **Git Version Control & Secret Protection Initialized**:
   - Safely initialized Git repository (`git init`) with zero unapproved commits.
   - Created comprehensive root [`.gitignore`](file:///c:/Avishkar%20Project/.gitignore) excluding `.env`, `rovana.db`, `__pycache__/`, `node_modules/`, and `.next/`.
2. **Plain-Text OTP API Exposure & Brute-Force Eliminated**:
   - Removed `demo_verification_code` from `POST /api/v1/auth/send-code` JSON responses.
   - Replaced pseudo-random `random.randint` with cryptographically secure `secrets.randbelow`.
   - Enforced 60-second cooldown rate limiting (`HTTP 429`), 5-attempt invalidation lockout, constant-time `hmac.compare_digest` verification, single-use invalidation (`is_used=True`), and 10-minute UTC expiration.
   - Redacted plaintext OTPs from default server stdout logs (`code=[REDACTED]`).
3. **Cryptographic RFC 7519 JWT Authentication Implemented**:
   - Replaced unsigned `rovana_token_<uuid>` dummy strings with standard HMAC-SHA256 (`HS256`) signed JWTs containing `sub`, `email`, `role`, `name`, `iat`, and `exp` claims.
   - Enforced fail-safe startup check requiring `JWT_SECRET_KEY` (>= 32 chars) from `.env` — never invents weak fallback secrets.
4. **Backend API Route Protection & BOLA/IDOR Mitigation**:
   - Added `user_id` ownership columns to `passenger_requests` and `confirmed_trips`, plus `role` column on `users`.
   - Protected `/auth/me`, `/trips/*`, and `/matches/*` with `Depends(get_current_user)` and strict resource ownership checks (`403 Forbidden` on cross-user access/cancellation).
   - Protected `/analytics/summary` and `/analytics/demo/reset` with `Depends(get_current_admin)`.
   - Tightened CORS policy from `allow_origins=["*"]` to explicit `CORS_ORIGINS` env configuration.
5. **SMTP Configuration Hardened**:
   - Protected `POST /api/v1/auth/smtp-config` behind `Depends(get_current_admin)` and gated runtime mutation behind `ALLOW_RUNTIME_SMTP_CONFIG` (defaults to `false` in `.env.example`).
   - Sanitized public `GET /api/v1/auth/smtp-status` so only `{ is_configured, delivery_mode }` is exposed publicly (hiding host, port, masked user, and sender address).
   - Removed the unauthenticated SMTP configuration modal from [`frontend/src/app/login/page.tsx`](file:///c:/Avishkar%20Project/frontend/src/app/login/page.tsx).
6. **Frontend Bearer Auth & Session Validation Integrated**:
   - Updated [`apiFetch`](file:///c:/Avishkar%20Project/frontend/src/services/api.ts) to attach `Authorization: Bearer <token>` on requests and clear sessions globally on `401 Unauthorized` responses (`rovana:auth-expired`).
   - Updated [`AuthContext`](file:///c:/Avishkar%20Project/frontend/src/context/AuthContext.tsx) to verify persisted tokens against `/api/v1/auth/me` on load.
   - Added [`AuthGuard`](file:///c:/Avishkar%20Project/frontend/src/components/AuthGuard.tsx) on `/book`, `/matches`, `/trips`, and `/admin` (`requireAdmin`), and removed misleading fake-success catch fallbacks.

---

## 2. FILES CREATED & MODIFIED

| File | Action | Purpose |
| :--- | :---: | :--- |
| [`.gitignore`](file:///c:/Avishkar%20Project/.gitignore) | Created | Excludes `.env`, SQLite DBs, caches, and build artifacts from Git |
| `.env` | Created | Holds local `JWT_SECRET_KEY`, `CORS_ORIGINS`, `ADMIN_EMAILS` (git-ignored) |
| [`.env.example`](file:///c:/Avishkar%20Project/.env.example) | Modified | Documents required security, JWT, CORS, and SMTP environment variables |
| [`backend/app/auth_jwt.py`](file:///c:/Avishkar%20Project/backend/app/auth_jwt.py) | Created | Pure-Python RFC 7519 HS256 JWT engine & FastAPI auth/RBAC dependencies |
| [`backend/app/models.py`](file:///c:/Avishkar%20Project/backend/app/models.py) | Modified | Added `user_id`, `role`, `attempts`, `max_attempts`; fixed UTC defaults |
| [`backend/app/mailer.py`](file:///c:/Avishkar%20Project/backend/app/mailer.py) | Modified | Secure `secrets` OTP generation, log redaction, sanitized `get_smtp_status` |
| [`backend/app/routers/auth.py`](file:///c:/Avishkar%20Project/backend/app/routers/auth.py) | Modified | Rate limiting, attempt limits, JWT issuance, removed OTP leak, admin RBAC |
| [`backend/app/routers/trips.py`](file:///c:/Avishkar%20Project/backend/app/routers/trips.py) | Modified | Enforced JWT authentication & BOLA ownership verification |
| [`backend/app/routers/matches.py`](file:///c:/Avishkar%20Project/backend/app/routers/matches.py) | Modified | Protected matching & acceptance endpoints with `get_current_user` |
| [`backend/app/routers/analytics.py`](file:///c:/Avishkar%20Project/backend/app/routers/analytics.py) | Modified | Locked analytics summary & simulation reset to `get_current_admin` |
| [`backend/app/main.py`](file:///c:/Avishkar%20Project/backend/app/main.py) | Modified | Explicit `CORS_ORIGINS`, env loading, UTC `/health` timestamp |
| [`backend/test_app.py`](file:///c:/Avishkar%20Project/backend/test_app.py) | Modified | Expanded suite to 11 unit, integration, JWT, OTP, BOLA & RBAC tests |
| [`frontend/src/types/index.ts`](file:///c:/Avishkar%20Project/frontend/src/types/index.ts) | Modified | Added `role`, removed `demo_verification_code`, updated `SmtpStatus` |
| [`frontend/src/services/api.ts`](file:///c:/Avishkar%20Project/frontend/src/services/api.ts) | Modified | Injects `Authorization: Bearer` headers, handles `401` session expiration |
| [`frontend/src/context/AuthContext.tsx`](file:///c:/Avishkar%20Project/frontend/src/context/AuthContext.tsx) | Modified | Verifies stored tokens against `/auth/me` on mount; handles auth expiry |
| [`frontend/src/components/AuthGuard.tsx`](file:///c:/Avishkar%20Project/frontend/src/components/AuthGuard.tsx) | Created | Reusable client route & admin role protection guard |
| [`frontend/src/app/login/page.tsx`](file:///c:/Avishkar%20Project/frontend/src/app/login/page.tsx) | Modified | Removed OTP code preview/auto-fill & public SMTP modal; safe `?next=` redirect |
| [`frontend/src/app/signup/page.tsx`](file:///c:/Avishkar%20Project/frontend/src/app/signup/page.tsx) | Modified | Removed OTP code preview/auto-fill; synced 60s cooldown & `?next=` redirect |
| [`frontend/src/app/book/page.tsx`](file:///c:/Avishkar%20Project/frontend/src/app/book/page.tsx) | Modified | Protected with `AuthGuard`; removed fallback error bypass |
| [`frontend/src/app/matches/page.tsx`](file:///c:/Avishkar%20Project/frontend/src/app/matches/page.tsx) | Modified | Protected with `AuthGuard`; replaced fake confirmation fallback with errors |
| [`frontend/src/app/trips/page.tsx`](file:///c:/Avishkar%20Project/frontend/src/app/trips/page.tsx) | Modified | Protected with `AuthGuard`; replaced fake cancel notice with error banner |
| [`frontend/src/app/admin/page.tsx`](file:///c:/Avishkar%20Project/frontend/src/app/admin/page.tsx) | Modified | Protected with `AuthGuard requireAdmin`; real error notices |

---

## 3. AUTHENTICATION & JWT ARCHITECTURE

- **Algorithm**: HMAC-SHA256 (`HS256`), RFC 7519 standard (`header.payload.signature`) implemented via Python standard library (`hmac`, `hashlib`, `base64`, `json`).
- **Header Validation**: Explicitly rejects tokens whose header does not specify `{"alg": "HS256", "typ": "JWT"}` (blocks `alg: none` bypasses).
- **Signature Verification**: Uses constant-time `hmac.compare_digest` against `JWT_SECRET_KEY` loaded from `.env`.
- **Expiration**: Default TTL `10080` minutes (7 days), strictly checked on every authenticated request via numeric `exp` claim.
- **FastAPI Dependencies**:
  - `get_current_user`: Requires valid Bearer JWT + verified `UserModel` in SQLite (`401 Unauthorized` otherwise).
  - `get_current_admin`: Requires `get_current_user` + `user.role == "admin"` (`403 Forbidden` otherwise).

---

## 4. ROUTE AUTHORIZATION MATRIX

| Route | Method | Access Level | Enforcement |
| :--- | :---: | :--- | :--- |
| `/`, `/api/v1/health`, `/api/v1/locations` | `GET` | Public | Open |
| `/api/v1/auth/send-code`, `/verify-code` | `POST` | Public | Rate-limited / attempt-limited |
| `/api/v1/auth/smtp-status` | `GET` | Public | Sanitized boolean status only |
| `/api/v1/auth/me` | `GET` | Authenticated User | `Depends(get_current_user)` |
| `/api/v1/trips/requests`, `/requests/{id}` | `GET/POST` | Authenticated Owner | `get_current_user` + `user_id` ownership check |
| `/api/v1/trips`, `/trips/{id}`, `/{id}/cancel`, `/{id}/fare` | `GET/POST` | Authenticated Owner | `get_current_user` + `user_id` ownership check |
| `/api/v1/matches`, `/run`, `/{id}`, `/{id}/accept`, `/reject` | `GET/POST` | Authenticated User | `Depends(get_current_user)` |
| `/api/v1/analytics/summary`, `/analytics/demo/reset` | `GET/POST` | Administrator Only | `Depends(get_current_admin)` |
| `/api/v1/auth/smtp-config` | `POST` | Administrator Only | `Depends(get_current_admin)` + `ALLOW_RUNTIME_SMTP_CONFIG` |

---

## 5. OTP SECURITY & VERIFICATION PROCESS

- **Development Verification Process (Without Live SMTP)**:
  - API responses never return verification PINs.
  - By default, server console logs redact PINs (`code=[REDACTED]`).
  - Developers testing locally without an SMTP server can explicitly set `ALLOW_DEV_CONSOLE_OTP=true` in local `.env` (alongside `ENVIRONMENT=development`) OR use a sandbox SMTP service (e.g., Mailtrap / Ethereal / Gmail App Password) so codes are delivered exclusively through an out-of-band channel.
- **Production Verification Process**:
  - Set `ENVIRONMENT=production`, `ALLOW_DEV_CONSOLE_OTP=false`, `ALLOW_RUNTIME_SMTP_CONFIG=false`, and configure real `SMTP_*` credentials in `.env`.
  - Users receive their 6-digit PIN strictly in their email inbox.

---

## 6. SMTP ARCHITECTURAL LIMITATION NOTE

The legacy `POST /api/v1/auth/smtp-config` mutates global variables in Python runtime memory (`mailer.py`), meaning updates do not persist across worker processes or server restarts. It has now been locked behind `Depends(get_current_admin)` AND disabled unless `ALLOW_RUNTIME_SMTP_CONFIG=true`. In production deployments, configure SMTP exclusively via environment variables (`.env` / cloud secret manager) and leave `ALLOW_RUNTIME_SMTP_CONFIG=false`.

---

## 7. TESTING RESULTS

- **Backend Unit & Security Test Suite (`python -m unittest backend/test_app.py -v`)**:
  - **Passed**: **11 / 11 tests** (`Ran 11 tests in 0.634s — OK`).
  - Verified:
    1. Unauthenticated `GET` & `POST` requests to all protected routes rejected with `401 Unauthorized`.
    2. Tampered and expired JWT tokens rejected with `401 Unauthorized`.
    3. OTP send response never exposes PIN; console logs redact PIN (`code=[REDACTED]`).
    4. Repeating OTP request within 60s returns `429 Too Many Requests`.
    5. 5 failed OTP verification attempts permanently invalidate the code; expired OTP rejected (`400`).
    6. Authenticated User A request/match/accept/cancel workflow succeeds; User B attempts to view or cancel User A's request/trip rejected with `403 Forbidden` (BOLA mitigated).
    7. Standard commuter blocked (`403`) from `/analytics/summary`, `/analytics/demo/reset`, and `/auth/smtp-config`; verified admin succeeds (`200`).
- **Frontend TypeScript Check (`npx.cmd tsc --noEmit`)**: Passed with 0 errors.
- **Frontend Production Build (`npm.cmd run build`)**: Compiled and generated all 11 static App Router pages cleanly; stopped at Next.js built-in security check advisory noting Next.js `16.4.0` has a known advisory (see Remaining Vulnerabilities).

---

## 8. REMAINING VULNERABILITIES & SCHEDULED REMEDIATION

1. **Next.js Framework Security Advisory (`16.4.0`)**: Next.js flagged a known security vulnerability during `next build` recommending `next upgrade`. Preserved `16.4.0` per Day 2 constraint ("Do not replace Next.js"); awaiting user confirmation to run `next upgrade`.
2. **Client-Side Token Storage (`localStorage`)**: JWT is stored in `localStorage` to maintain compatibility with decoupled port `3000` -> `8000` architecture. Susceptible to XSS if untrusted scripts ever ran; migrating to `HttpOnly; Secure; SameSite=Lax` cookies is recommended prior to public launch.
3. **Plaintext OTP at Rest in DB**: `email_verifications.code` is compared via constant-time HMAC, but stored unhashed in SQLite (`rovana.db`). Hashing OTPs with SHA-256 + salt at rest is scheduled alongside Day 3 DB normalization.
4. **In-Memory Match Cache (`CACHE_MATCHES`)**: Candidate matches remain in memory; scheduled for database persistence with TTL on Day 3.
5. **Admin Analytics / Multi-User Matching**: Scheduled for real SQL aggregation and active DB request pairing on Days 3–5.

---

## 9. ENVIRONMENT CONFIGURATION GUIDE

Required variables in root `.env` (refer to [`.env.example`](file:///c:/Avishkar%20Project/.env.example)):

```env
JWT_SECRET_KEY=<64-char-random-hex-secret>
ACCESS_TOKEN_EXPIRE_MINUTES=10080
ENVIRONMENT=development
CORS_ORIGINS=http://localhost:3000,http://127.0.0.1:3000
ADMIN_EMAILS=admin@rovana-mobility.com
ALLOW_RUNTIME_SMTP_CONFIG=false
ALLOW_DEV_CONSOLE_OTP=false
```

Generate a fresh secret anytime using:
```bash
python -c "import secrets; print(secrets.token_hex(32))"
```
