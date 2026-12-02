# ROVANA MOBILITY — COMPLETE WEBSITE AUDIT & TECHNOLOGY ASSESSMENT
**Date:** November 25, 2026  
**Auditor:** Senior Full-Stack Architect & Security Reviewer (Google Antigravity)  
**Project:** Rovana AI-Assisted Shared Cab Pooling Platform  
**Target Window:** 7-Day Production & App Conversion Roadmap  

---

## 1. EXECUTIVE SUMMARY

An exhaustive, non-destructive code inspection and live runtime testing audit was conducted on the **Rovana Mobility** web platform (`c:\Avishkar Project`). 

Rovana is an AI-assisted shared cab pooling platform built to eliminate empty passenger seats and reduce travel expenses across dense metropolitan corridors (modeled on Mumbai, India). The project showcases high-caliber engineering fundamentals: a deterministic, geometric route-matching engine with precedence-constrained TSP sequencing, distance/detour-weighted fare allocation with an exact penny reconciliation invariant, procedural WebGL 3D vehicle visualization, and a keyless, zero-cost GIS mapping integration snapping multi-stop corridors to real highway geometry via OSRM and Esri World Basemaps.

However, the application currently functions in **Demonstration Prototype Mode**. While the user interface and presentation layers appear complete, several foundational production capabilities remain simulated or unhardened:
1. **Critical Security Vulnerabilities**: The 6-digit OTP verification PIN is transmitted in plain text in the public API response of `/api/v1/auth/send-code`; API endpoints lack JWT authorization middleware; and an unauthenticated endpoint allows runtime overwriting of backend SMTP credentials.
2. **Mock Data Isolation & Algorithmic Disconnection**: The matching engine pairs incoming user requests against a hardcoded in-memory pool of 14 fictional demo requests (`mock_data.py`), rather than matching real user requests stored in SQLite against each other.
3. **Missing Relational Data Modeling**: Trip records in SQLite lack a foreign key association to users (`user_id`), causing all confirmed trips to be globally shared across all sessions.
4. **No Version Control**: The repository does not have an active `.git` initialization, creating high operational risk.

Over the next 7 days, this prototype can realistically be transformed into a secure, fully dynamic, and installable Progressive Web App (PWA) and Android application without rewriting the core frontend or ditching the Python backend.

---

## 2. CURRENT TECHNOLOGY STACK

| Layer | Primary Technology | Version | Role in Project |
| :--- | :--- | :--- | :--- |
| **Frontend Framework** | **Next.js** (App Router) | `16.4.0` | React server/client framework, SSR, routing, Turbopack |
| **UI Library** | **React** | `19.3.0` | Component lifecycle, hooks, context state management |
| **Language (Frontend)** | **TypeScript** | `5.x` | Static typing, interface definitions (`src/types/index.ts`) |
| **Styling & CSS** | **Tailwind CSS** (v4) | `4.3.3` | Utility-first styling, frosted glassmorphism, fluid animations |
| **3D Graphics** | **Three.js** | `0.186.1` | Client-side procedural WebGL vehicle rendering (`Car3DViewer.tsx`) |
| **Mapping & GIS** | **Leaflet** + **React Leaflet** | `1.9.4` | Open-source interactive map canvas, road layers, custom markers |
| **Data Visualization** | **Recharts** | `3.10.1` | SVG/HTML5 interactive area curves, bar charts, comparison trends |
| **Iconography** | **Lucide React** | `1.57.0` | Consistent vector iconography |
| **Backend Framework** | **FastAPI** | `0.115+` | High-performance Python ASGI REST API & WebSocket server |
| **Language (Backend)** | **Python** | `3.14.0` | Algorithmic matching, geometric routing, data validation |
| **Database & ORM** | **SQLite** + **SQLAlchemy** | `2.x` | Local relational database file (`rovana.db`) & ORM models |
| **Schema Validation** | **Pydantic** | `v2` | Data serialization, request/response validation schemas |
| **External Routing API** | **OSRM Driving API** | Public | Open Source Routing Machine for real road snapping (Keyless) |
| **External GIS Tiles** | **Esri ArcGIS & OSM HOT** | Public | Keyless high-resolution vector and satellite map tiles |

---

## 3. PROJECT ARCHITECTURE

The application follows a decoupled client-server architecture with an independent Next.js frontend communicating over HTTP and WebSockets with a Python FastAPI backend:

```
[ Commuter Browser / Mobile Client ]
              │
              ├── HTTP / HTTPS (JSON REST API)
              ├── WSS (Real-Time GPS Tracking Telemetry)
              ▼
┌────────────────────────────────────────────────────────┐
│  Next.js 16.4 Client (Port 3000)                       │
│  ├── AuthContext (Local Session State & Verification)  │
│  ├── API Client Service (api.ts with Fallbacks)        │
│  ├── Leaflet GIS Engine (OSRM + Esri Basemaps)         │
│  ├── Three.js WebGL Engine (Car3DViewer.tsx)           │
│  └── Pages: / (Home), /book, /matches, /trips, /admin  │
└──────────────────────────┬─────────────────────────────┘
                           │
                           ▼
┌────────────────────────────────────────────────────────┐
│  FastAPI Backend Microservice (Port 8000)              │
│  ├── Routers: auth, trips, matches, analytics, locs    │
│  ├── Engine: geo.py (Haversine & Bearing Overlap)      │
│  ├── Engine: matcher.py (TSP Route Sequencer)          │
│  ├── Engine: fare_calculator.py (Reconciled Split)     │
│  └── Storage: SQLite ORM Engine (rovana.db)            │
└────────────────────────────────────────────────────────┘
```

### Key Architectural Strengths:
- **Clean Separation of Concerns**: Strict boundary between presentation logic and algorithmic computation.
- **Fail-Safe Client Architecture**: Frontend API service (`api.ts`) contains local simulation fallbacks, ensuring that if the backend microservice temporarily drops, the interface remains interactive.
- **Zero Third-Party Vendor Billing Lock-in**: Routing and mapping are 100% keyless and open-access, eliminating Google Maps Platform / Mapbox monthly billing liabilities.

---

## 4. UI/UX AUDIT

### 4.1 Design & Visual Identity
- **Color Harmony**: Built on an intentional, modern **White (`#FFFFFF`, `#FAFBF9`), Sage Green (`#8A9E8F`, `#47614F`), and Warm Beige (`#D4C3B3`, `#C2AC99`)** palette. It communicates calm, eco-friendly transit without the aggressive high-contrast neon styling common in legacy ride-hailing apps.
- **Micro-Animations**: Custom hover physics (`.btn-liquid-primary` with `smokeFloat` keyframes and radial gradient pseudo-layers) provide a tangible, tactile feel.
- **Card Styling**: Frosted glassmorphism (`.glass-surface` with `backdrop-filter: blur(16px)`) gives clear visual layering over the background ambient mesh.

### 4.2 Identified UI/UX Flaws & Improvements
1. **Form Validation Feedback Positioning (`/book`)**:
   - *Inspection Finding*: Validation errors (e.g. "Pickup and destination must be distinct") appear solely in a top alert container.
   - *Improvement*: Add contextual inline field highlighting (red border + helper text directly under the invalid select input) so users immediately identify the problem field.
2. **Missing Empty States & Loading Skeletons (`/matches`, `/trips`)**:
   - *Inspection Finding*: While data is fetching, the UI renders a small text spinner or generic loading text. If no matches are found, the UI displays a flat empty card.
   - *Improvement*: Implement animated shimmer skeleton cards matching the exact dimensions of `RideCard` to prevent layout shift (CLS).
3. **Contrast Ratio on Auxiliary Badges (Accessibility)**:
   - *Inspection Finding*: Certain small metadata badges (e.g. text `#617367` on light sage `#F4F8F5`) exhibit a color contrast ratio of ~3.6:1, falling slightly below WCAG AA requirements (4.5:1 for body text).
   - *Improvement*: Darken muted text tokens from `#617367` to `#3E5246` on secondary badges to guarantee full WCAG 2.1 AA compliance.
4. **Modal Viewport Saturation (`RideDetailsModal.tsx`)**:
   - *Inspection Finding*: On laptop viewports (height < 768px), the modal contains the map, itinerary list, driver bio, and fare breakdown all inside a single scrollable container, leading to excessive vertical scrolling.
   - *Improvement*: Introduce a 2-column split on desktop viewports (Map + Itinerary on Left, Fare Breakdown + Action Button pinned on Right).

---

## 5. RESPONSIVENESS AUDIT

### 5.1 Desktop (1440px+) & Laptop (1024px – 1366px)
- **Status**: **Excellent**.
- Fixed left sidebar (`w-64`) with smooth content offset (`lg:pl-64`) provides natural widescreen utilization. Maximum content width is capped at `max-w-7xl` to prevent uncomfortably long line lengths on ultra-wide monitors.

### 5.2 Tablet (768px – 1023px)
- **Status**: **Good**.
- Sidebar smoothly transitions into a sticky mobile header with a slide-out navigation overlay. Grid layouts shift from 3-column to 2-column or stacked 1-column cards.

### 5.3 Mobile (360px – 430px) & Small Mobile (320px)
- **Issues Identified**:
  1. **Map Layer Pill Stacking**: In `RealLeafletMap.tsx`, the 3 map-layer buttons ("Mumbai Roads", "Urban Transit", "Satellite Hybrid") wrap awkwardly into 2 uneven lines on screens under 380px width, obscuring the upper 25% of the map viewport.
  2. **Chart Label Crowding**: In `admin/page.tsx`, Recharts X-axis time slot strings (`"08:00 - 08:30"`, `"08:30 - 09:00"`) overlap on screens under 400px.
  3. **Touch Target Dimensions**: Some secondary interactive filter chips measure ~32px in height, below the recommended 48px minimum touch target for mobile usability.
  4. **OTP Input Viewport Zoom on iOS**: Numeric input fields missing explicit font size >= 16px can trigger unintended auto-zoom behavior on iOS Safari.

---

## 6. FUNCTIONALITY AUDIT

| Feature / Component | Status | Mechanism | Gaps / Missing Links |
| :--- | :---: | :--- | :--- |
| **Ride Request Creation** | **Functional** | POST `/api/v1/trips/requests` writes to SQLite | Missing authenticated `user_id` linkage. |
| **Geometric Route Snapping** | **Functional** | OSRM Driving API GeoJSON | Excellent road alignment; needs local retry cache. |
| **Interactive GIS Basemaps** | **Functional** | Leaflet with Esri Street/Satellite & OSM HOT | Layer toggle works; needs mobile pill cleanup. |
| **Procedural 3D Car Viewer** | **Functional** | Three.js WebGL dynamic mesh | Works smoothly; needs auto-dispose on unmount. |
| **Candidate Match Generation** | **Simulated** | In-memory `matcher.py` over 14 demo profiles | Does not query real passenger requests from database. |
| **Match Acceptance** | **Partially Functional** | In-memory `CACHE_MATCHES` -> SQLite | Server restart wipes cache, causing 404 on accept. |
| **Stop Precedence Sequencing** | **Functional** | TSP permutation heuristic in `matcher.py` | Strict pickup-before-dropoff constraint holds. |
| **Fare Allocation Invariant** | **Functional** | Proportional split in `fare_calculator.py` | Mathematical penny reconciliation verified by tests. |
| **Trip Cancellation** | **Functional** | POST `/api/v1/trips/{id}/cancel` | Missing authorization check (anyone can cancel any trip). |
| **Admin Analytics Dashboard** | **Simulated** | Fixed dictionary in `analytics.py` | Metrics do not aggregate dynamically from real trips. |
| **Email Verification** | **Simulated / Hybrid** | SMTP client with JSON demo code fallback | Plain text OTP returned in API response. |
| **Session Persistence** | **Simulated** | `localStorage` storing dummy UUID token | Token is never sent to or verified by backend. |
| **Live Driver Tracking** | **Simulated** | WebSocket endpoint registered in FastAPI | No active GPS feed or live driver client app. |

---

## 7. TECHNICAL & CODE QUALITY AUDIT

1. **Build & Type Safety**:
   - **Result**: `npx tsc --noEmit` passed with **0 errors**. Type definitions in `frontend/src/types/index.ts` are comprehensive and well-synchronized with backend schemas.
2. **Backend Unit & Integration Tests**:
   - **Result**: `python -m unittest backend/test_app.py` passed **9 out of 9 tests in 0.198s**.
   - Verified invariants: Haversine distance bounds, route corridor overlap calculations, stop order precedence, and exact fare reconciliation.
3. **Deprecation Warnings**:
   - *Finding*: `datetime.datetime.utcnow()` is used across `models.py`, `mailer.py`, and `main.py`. This is deprecated in Python 3.14.
   - *Remediation*: Migrate to `datetime.datetime.now(datetime.timezone.utc)`.
4. **State Management**:
   - React state is managed cleanly with standard hooks (`useState`, `useEffect`, `useMemo`, `useRef`) and React Context (`AuthContext`). No unnecessary Redux bloat.
5. **Version Control Missing**:
   - *Critical Finding*: The workspace is currently **NOT a git repository**. Any accidental file corruption or untested modification risks permanent data loss.
   - *Remediation*: Execute `git init`, configure `.gitignore`, and create an initial commit immediately.

---

## 8. SECURITY AUDIT

### 8.1 Critical Vulnerabilities (Immediate Remediation Required)

#### VULN-01: Plain-Text OTP Disclosure in Public API Response
- **Location**: [`backend/app/routers/auth.py`](file:///c:/Avishkar%20Project/backend/app/routers/auth.py#L116-L118)
- **Code**:
  ```python
  return {
      "success": True,
      "email": email_clean,
      "demo_verification_code": code,  # <-- VULNERABILITY
  }
  ```
- **Risk**: An attacker who requests a PIN for any email address immediately receives the 6-digit code in the HTTP JSON response, allowing complete account takeover without accessing the target's email inbox.
- **Remediation**: Strip `demo_verification_code` from production API responses. Restrict code logging strictly to the backend terminal stdout in development mode.

#### VULN-02: Missing Authentication Middleware on Backend APIs
- **Location**: [`backend/app/routers/trips.py`](file:///c:/Avishkar%20Project/backend/app/routers/trips.py#L24-L100) & [`frontend/src/services/api.ts`](file:///c:/Avishkar%20Project/frontend/src/services/api.ts#L16-L37)
- **Risk**: None of the backend endpoints enforce JWT or session validation. Furthermore, `apiFetch` in `api.ts` does not attach `Authorization: Bearer <token>` headers. Any anonymous caller can read, create, or cancel trips.
- **Remediation**: Implement a standard FastAPI `HTTPBearer` dependency validating signed JWTs. Inject the token from `localStorage` in `apiFetch`.

#### VULN-03: Unrestricted Runtime SMTP Credential Mutation
- **Location**: [`backend/app/routers/auth.py`](file:///c:/Avishkar%20Project/backend/app/routers/auth.py#L50-L64)
- **Risk**: `POST /api/v1/auth/smtp-config` allows any unauthenticated user to overwrite the backend's SMTP server host, username, and password in runtime memory. An attacker could redirect outgoing emails to a rogue mail server.
- **Remediation**: Remove this dynamic endpoint or restrict it strictly to authenticated administrators.

### 8.2 High & Medium Vulnerabilities

#### VULN-04: Broken Object-Level Authorization (BOLA / IDOR) on Trip Cancellation
- **Location**: [`backend/app/routers/trips.py`](file:///c:/Avishkar%20Project/backend/app/routers/trips.py#L86-L100)
- **Risk**: Any user can cancel any trip (`POST /trips/{id}/cancel`) by providing its ID, because trips are not verified against the authenticated user's ownership.
- **Remediation**: Store `user_id` on each trip and assert `trip.user_id == current_user.id`.

#### VULN-05: Predictable Pseudo-Random Number Generation for PINs
- **Location**: [`backend/app/mailer.py`](file:///c:/Avishkar%20Project/backend/app/mailer.py#L56)
- **Risk**: Uses `random.randint(100000, 999999)` (Mersenne Twister), which is cryptographically predictable if an attacker observes consecutive values.
- **Remediation**: Use Python's built-in cryptographically secure module: `secrets.randbelow(900000) + 100000`.

#### VULN-06: Permissive CORS Configuration
- **Location**: [`backend/app/main.py`](file:///c:/Avishkar%20Project/backend/app/main.py#L167-L172)
- **Risk**: `allow_origins=["*"]` combined with credentials allows any external website to make cross-origin requests.
- **Remediation**: Restrict origins to explicitly configured environment domains (e.g. `http://localhost:3000` and production URLs).

---

## 9. BACKEND & DATABASE REQUIREMENTS

To transition from a static prototype to a live multi-user application, the backend must support real user-to-user pairing and authenticated data isolation.

### 9.1 Features Requiring Backend Logic
1. **Dynamic Match Pool Execution**: Match real passenger requests in the database against each other based on spatial corridor overlap and departure time windows.
2. **Persistent Match Offers**: Store match proposals in the database with a 15-minute expiration timestamp so server restarts do not cause 404 errors on acceptance.
3. **User Identity & JWT Issuance**: Issue cryptographically signed JSON Web Tokens with expiry claims upon successful 6-digit OTP verification.
4. **Driver Fleet Assignment**: Assign trips to registered vehicle drivers and update vehicle seat capacity dynamically.
5. **Dynamic Metric Aggregation**: Aggregate actual database rows for vehicle km reduced, passenger savings, and CO2 emissions instead of returning static dictionaries.

### 9.2 Normalized Database Schema Design (SQLite / PostgreSQL)

```mermaid
erDiagram
    USERS ||--o{ PASSENGER_REQUESTS : creates
    USERS ||--o{ CONFIRMED_TRIPS : books
    DRIVERS ||--o{ CONFIRMED_TRIPS : conducts
    CONFIRMED_TRIPS ||--|{ TRIP_STOPS : contains
    CONFIRMED_TRIPS ||--|{ TRIP_PASSENGERS : includes
    USERS ||--o{ EMAIL_VERIFICATIONS : verifies

    USERS {
        string id PK
        string email UK
        string full_name
        string phone
        string role "commuter | driver | admin"
        boolean is_verified
        datetime created_at
    }

    DRIVERS {
        string id PK
        string user_id FK
        string vehicle_model
        string vehicle_plate UK
        string cab_category "Sedan | SUV | Mini"
        int total_capacity
        string fuel_type
        float rating
        boolean is_active
    }

    PASSENGER_REQUESTS {
        string id PK
        string user_id FK
        string pickup_location_id
        string drop_location_id
        string pickup_time
        int time_window_mins
        int passengers
        float max_detour_km
        string status "active | matched | cancelled"
        datetime created_at
    }

    CONFIRMED_TRIPS {
        string id PK
        string driver_id FK
        string status "upcoming | in_progress | completed | cancelled"
        string cab_category
        float total_distance_km
        int total_duration_min
        int total_pooled_fare
        datetime created_at
    }

    TRIP_PASSENGERS {
        string id PK
        string trip_id FK
        string user_id FK
        string request_id FK
        int solo_fare
        int pooled_fare
        int savings_amount
        float savings_pct
        string payment_status "pending | paid | refunded"
    }

    TRIP_STOPS {
        string id PK
        string trip_id FK
        int sequence_order
        string stop_type "pickup | dropoff"
        string passenger_id
        string location_name
        float lat
        float lng
        string estimated_time
        boolean is_completed
    }

    EMAIL_VERIFICATIONS {
        string id PK
        string email
        string code_hash
        string verification_type
        datetime expires_at
        boolean is_used
    }
```

---

## 10. TECHNOLOGY RECOMMENDATIONS

| Technology | Action | Detailed Assessment & Justification |
| :--- | :---: | :--- |
| **Next.js 16 + React 19** | **KEEP** | Modern, fast, excellent SSR architecture. Turbopack provides near-instant local recompiles. |
| **Tailwind CSS 4** | **KEEP** | Outstanding developer velocity. Perfect for maintaining the White/Sage/Beige visual identity. |
| **FastAPI (Python 3.14)** | **KEEP** | Highly performant async REST framework. Native Swagger docs and Pydantic validation are superior for rapid delivery. |
| **Leaflet + Esri / OSRM** | **KEEP** | 100% free, high precision, zero API billing liabilities. Proven stability during prototype testing. |
| **Recharts & Three.js** | **KEEP** | Lightweight, responsive, and provide high visual engagement for judging and presentations. |
| **In-Memory `CACHE_MATCHES`** | **REPLACE** | Replace with SQLite/Redis persistent records. Eliminates 404 errors after server reloads. |
| **UUID Pseudo-Tokens** | **REPLACE** | Replace with signed, expiring JWTs (`PyJWT` / `python-jose`). Essential for secure user isolation. |
| **`random.randint` OTP** | **REPLACE** | Replace with Python `secrets` module to ensure cryptographic unpredictability. |
| **Plain Text Demo Code in API** | **REPLACE** | Remove from API response. Direct output strictly to backend server console for local testing. |
| **Web App Manifest & SW** | **ADD** | Add PWA configuration (`manifest.json` + Service Worker) for 1-click desktop and mobile installation. |
| **Git Version Control** | **ADD** | Initialize `git` repository immediately to track all 7-day iterations safely. |
| **Dynamic SMTP Config API** | **REMOVE** | Remove `/api/v1/auth/smtp-config` to close dangerous remote credential manipulation vector. |

---

## 11. APPLICATION CONVERSION ANALYSIS

### Option 1: Progressive Web App (PWA) — **HIGHLY RECOMMENDED (100% Viable in 7 Days)**
- **How It Works**: Standard Web App Manifest (`manifest.json`) + Service Worker caching + Web App icons.
- **Windows Desktop**: Users can install directly from Chrome/Edge via the browser URL bar install button. Launches in a standalone borderless desktop window with native desktop icon and taskbar pinning.
- **Android**: Chrome prompts "Add to Home screen" / installs a native WebAPK with full offline launch capability.
- **iOS**: Safari users can tap "Share" -> "Add to Home Screen" for a full-screen, standalone app experience.
- **Time Required**: **1 Day** (Day 6).
- **Cost / Friction**: **$0**, no app store approval delays, instant live updates.

### Option 2: Android Native Wrapper (Capacitor / TWA) — **VIABLE (Day 6 - 7)**
- **How It Works**: Package the web application into an Android `.apk` using Capacitor or Google Trusted Web Activities (Bubblewrap).
- **Benefits**: Can be distributed directly as an `.apk` file for Android devices.
- **Time Required**: **1 to 2 Days**.

### Option 3: iOS Native App (Xcode / App Store) — **NOT REALISTIC WITHIN 7 DAYS**
- **Limitations**: Requires macOS hardware, Xcode compilation, Apple Developer Account enrollment ($99/year), and manual App Store review (3-7 days).
- **Decision**: Defer native iOS binary packaging; leverage PWA on iOS Safari immediately.

### Option 4: Windows Desktop Native (Tauri / Electron) — **SECONDARY OPTION**
- **Limitations**: Electron binaries are heavy (150MB+). Tauri requires local Rust toolchain installation.
- **Decision**: PWA delivers 95% of native desktop UX on Windows with zero binary weight.

---

## 12. PRIORITIZED FINDINGS & ISSUES MATRIX

| ID | Issue Description | File / Location | Priority | Source | Recommended Remediation |
| :---: | :--- | :--- | :---: | :---: | :--- |
| **SEC-01** | OTP verification code leaked in public API response | [`backend/app/routers/auth.py`](file:///c:/Avishkar%20Project/backend/app/routers/auth.py#L117) | **CRITICAL** | Confirmed by API Test | Remove `demo_verification_code` from API response. |
| **SEC-02** | Missing JWT authorization middleware on API routes | [`backend/app/routers/trips.py`](file:///c:/Avishkar%20Project/backend/app/routers/trips.py#L24) | **CRITICAL** | Code Inspection | Enforce `Depends(get_current_user)` across all protected endpoints. |
| **SEC-03** | Unauthenticated SMTP runtime config mutation | [`backend/app/routers/auth.py`](file:///c:/Avishkar%20Project/backend/app/routers/auth.py#L50) | **CRITICAL** | Code Inspection | Delete endpoint; read SMTP credentials strictly from `.env`. |
| **DAT-01** | No user foreign key on confirmed trips or requests | [`backend/app/models.py`](file:///c:/Avishkar%20Project/backend/app/models.py#L9-L57) | **HIGH** | Code Inspection | Add `user_id` column and enforce user-specific queries. |
| **ALG-01** | Matching engine only evaluates 14 static mock records | [`backend/app/engine/matcher.py`](file:///c:/Avishkar%20Project/backend/app/engine/matcher.py#L125) | **HIGH** | Code Inspection | Query active `passenger_requests` from database during matching. |
| **DAT-02** | Candidate matches cached in-memory instead of DB | [`backend/app/routers/matches.py`](file:///c:/Avishkar%20Project/backend/app/routers/matches.py#L20) | **HIGH** | Confirmed by Test | Persist match proposals in database with 15-minute TTL. |
| **SEC-04** | Broken Object-Level Authorization on trip cancellation | [`backend/app/routers/trips.py`](file:///c:/Avishkar%20Project/backend/app/routers/trips.py#L86) | **HIGH** | Confirmed by API Test | Restrict trip cancellation strictly to the trip owner or admin. |
| **DEV-01** | Missing git repository / version control | Root directory | **HIGH** | CLI Check | Run `git init`, configure `.gitignore`, commit baseline code. |
| **SEC-05** | Cryptographically insecure PRNG used for OTP | [`backend/app/mailer.py`](file:///c:/Avishkar%20Project/backend/app/mailer.py#L56) | **MEDIUM** | Code Inspection | Replace `random.randint` with `secrets.randbelow`. |
| **UI-01** | Leaflet map layer buttons wrap poorly on small mobile | [`frontend/src/components/RealLeafletMap.tsx`](file:///c:/Avishkar%20Project/frontend/src/components/RealLeafletMap.tsx#L32) | **MEDIUM** | Code Inspection | Use compact dropdown or horizontal scroll on screens < 400px. |
| **UI-02** | Color contrast on secondary badges below WCAG AA | [`frontend/src/app/globals.css`](file:///c:/Avishkar%20Project/frontend/src/app/globals.css#L185) | **LOW** | Code Inspection | Darken text tokens on secondary badges to guarantee 4.5:1 ratio. |
| **DEP-01** | Deprecated `datetime.utcnow()` used in backend | [`backend/app/models.py`](file:///c:/Avishkar%20Project/backend/app/models.py#L25) | **LOW** | Test Warning | Replace with `datetime.now(datetime.timezone.utc)`. |

---

## 13. REALISTIC 7-DAY EXECUTION ROADMAP

```
Day 1: Comprehensive Audit & Security Assessment [COMPLETED]
  │
Day 2: Critical Security Hardening & Version Control
  ├── Initialize Git repository and create production baseline branch
  ├── Remove plain-text OTP leaks from auth API response
  ├── Implement signed JSON Web Tokens (PyJWT) and auth middleware
  └── Wire Authorization Bearer header into frontend apiFetch client
  │
Day 3: Relational Database Normalization & Dynamic Matching Pool
  ├── Add user_id foreign keys to PassengerRequestModel and ConfirmedTripModel
  ├── Persist candidate match offers into database table with 15-min TTL
  └── Upgrade MatchingEngine to query active database passenger requests
  │
Day 4: Frontend State Integration & User Data Isolation
  ├── Filter 'My Trips' strictly by authenticated user session
  ├── Implement contextual inline form validation on /book
  └── Add animated shimmer skeleton loaders on /matches and /trips
  │
Day 5: Admin RBAC, Dynamic Metrics & Test Expansion
  ├── Protect /admin route and backend analytics endpoints with admin role
  ├── Replace static analytics dictionary with real SQL aggregated KPIs
  └── Expand test suite covering token validation and multi-passenger pairing
  │
Day 6: PWA Application Conversion & Mobile Polish
  ├── Create Web App Manifest (manifest.json), service worker, and app icons
  ├── Verify 1-click standalone desktop installation on Windows (Chrome/Edge)
  ├── Verify mobile installation on Android and iOS Safari
  └── Clean up mobile map layer controls on narrow viewports (< 380px)
  │
Day 7: Final End-to-End Verification, Security Audit & Deployment
  ├── Full multi-device verification (Desktop, Tablet, Android, iOS)
  ├── Automated penetration sanity check (OWASP Top 10 checklist)
  └── Deploy backend (Render/Cloud Run) and frontend (Vercel)
```

---

## 14. RISKS & LIMITATIONS

1. **Email Deliverability (SMTP)**: Real SMTP delivery (Gmail App Passwords or SendGrid) requires valid domain SPF/DKIM records in production to prevent spam folder placement. In demo or evaluation environments, the backend debug terminal log should remain the primary verification receipt.
2. **Real Traffic Congestion**: OSRM routes are based on free-flow road geometries. Real-time Mumbai monsoon congestion or flyover blockages would require live traffic telemetry (pluggable via Google Maps Distance Matrix API in commercial stages).
3. **Hardware-Specific 3D Capabilities**: While Three.js runs smoothly on modern browsers, low-power entry-level mobile devices can experience minor battery drain if `Car3DViewer` rotates indefinitely without idle pause.
