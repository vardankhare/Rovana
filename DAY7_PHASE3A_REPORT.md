# DAY 7 — PHASE 3A REPORT: FRONTEND INTEGRATION FOR RIDE REQUESTS & MATCHING

**Date:** November 25, 2026  
**Branch:** `day6/phase1-baseline`  
**Phase Scope:** Normalized Frontend API Layer, Ride Request Creation & Management (`/book`), and Database Matching / Persisted Offers (`/matches`) — excluding booking acceptance/cancellation (`Phase 3B`) and PWA/analytics phases.

---

## 1. Pre-Flight & Schema Verification

- Confirmed active branch `day6/phase1-baseline` and preserved all existing working-tree changes without resetting or auto-committing.
- Verified backend FastAPI normalized endpoints and OpenAPI schemas in `backend/app/routers/ride_requests.py`, `backend/app/routers/match_offers.py`, and `backend/app/schemas_normalized.py`:
  - `POST /api/v1/ride-requests` (`NormalizedRideRequestCreate` -> `NormalizedRideRequestResponse`)
  - `GET /api/v1/ride-requests` & `GET /api/v1/ride-requests/{request_id}`
  - `POST /api/v1/match-offers/run` (`MatchOfferRunRequest` -> `MatchOfferRunResponse`)
  - `GET /api/v1/match-offers`, `GET /api/v1/match-offers/{offer_id}`, `POST /api/v1/match-offers/{offer_id}/invalidate`

---

## 2. Implemented Changes

### A. TypeScript Schemas, Utilities & Normalized API Client
- **[`frontend/src/types/index.ts`](file:///c:/Avishkar%20Project/frontend/src/types/index.ts)**:
  - Appended normalized contracts (`NormalizedLuggageTier`, `NormalizedRideRequestStatus`, `NormalizedMatchOfferStatus`, `NormalizedOfferType`, `LocationSummary`, `NormalizedRideRequestCreate`, `NormalizedRideRequest`, `MatchOfferRunRequest`, `PublicStopPreview`, `PublicVehicleSummary`, `NormalizedMatchOffer`, `MatchOfferRunResponse`, `MatchOfferInvalidateRequest`).
  - Kept all existing legacy interfaces (`TripRequestFormInput`, `MatchCandidate`, `ConfirmedTrip`, etc.) intact.
- **[`frontend/src/utils/normalizedUtils.ts`](file:///c:/Avishkar%20Project/frontend/src/utils/normalizedUtils.ts)**:
  - Implemented `formatApiErrorMessage` (flattening FastAPI Pydantic v2 `422` validation arrays cleanly into user-readable messages), `haversineKm`, and `estimateCorridorPreview` (geometric pre-submit distance, travel time, and solo/pooled INR estimates).
  - Implemented `getDefaultDepartureDateAndTime`, `combineLocalDateAndTimeToUtcIso`, `validateRideRequestForm` (enforcing distinct hubs, non-past departure, `seat_count` `1..6`, `time_window_mins` `5..180`, `max_detour_km` `0.5..25.0`, valid `luggage_tier`), `mapStopPreviewToMapPoint` (`PublicStopPreview` -> `StopPoint`), `isOfferExpired`, `getEffectiveOfferStatus`, `formatOfferExpiry`, `formatLocalDateTime`, `projectOfferForSafeDisplay`, and `isRequestEligibleForMatching`.
- **[`frontend/src/services/api.ts`](file:///c:/Avishkar%20Project/frontend/src/services/api.ts)**:
  - Updated `apiFetch` error handling via `formatApiErrorMessage` so array validation errors render cleanly instead of `[object Object]`, while preserving Bearer token injection and `401` `"rovana:auth-expired"` session handling.
  - Added `createNormalizedRideRequest`, `listNormalizedRideRequests`, `getNormalizedRideRequest`, `runNormalizedMatching`, `listNormalizedMatchOffers`, `getNormalizedMatchOffer`, and `invalidateNormalizedMatchOffer` on `api`. All legacy methods remain preserved.

### B. Normalized Ride Request Workflow (`/book` & Home Quick Search)
- **[`frontend/src/app/page.tsx`](file:///c:/Avishkar%20Project/frontend/src/app/page.tsx)**:
  - Added distinct pickup/drop-off inline validation on the home Quick Search form and updated submission routing to `/book?pickup=...&dropoff=...&time=...&passengers=...` instead of legacy simulated quick-matching.
- **[`frontend/src/app/book/page.tsx`](file:///c:/Avishkar%20Project/frontend/src/app/book/page.tsx)**:
  - Integrated real `POST /api/v1/ride-requests` submission with local date + time conversion to UTC ISO `departure_at`, `time_window_mins`, `seat_count` (`1..6`), `max_detour_km` (`0.5..25.0`), canonical `luggage_tier` (`none | small | cabin | large`), and `accessibility_needed`.
  - Replaced hardcoded distance/duration/fare preview values with coordinate-derived `estimateCorridorPreview` + interactive `SchematicRouteMap`.
  - Added submission lock, client/backend inline validation errors, post-creation confirmation card with `"Find Database Matches"` action (`/matches?request_id=...`), and a full **"Your Ride Requests"** panel (`GET /api/v1/ride-requests`, status filters, loading/empty/error states, and live `GET /api/v1/ride-requests/{id}` details modal with accessible `role="dialog"` + `Escape` support).

### C. Real Database Matching & Persisted Offer UI (`/matches`)
- **[`frontend/src/components/OfferCard.tsx`](file:///c:/Avishkar%20Project/frontend/src/components/OfferCard.tsx)** & **[`frontend/src/components/OfferDetailsModal.tsx`](file:///c:/Avishkar%20Project/frontend/src/components/OfferDetailsModal.tsx)**:
  - Created privacy-safe offer card and modal components strictly rendering public fields from `NormalizedMatchOffer` (no invented drivers, license plates, emails, phones, or cross-user IDs).
  - Handled nullable `vehicle_summary` gracefully (`"Vehicle assignment pending driver allocation"`), rendered `SchematicRouteMap` via `mapStopPreviewToMapPoint`, surfaced live expiry countdowns and statuses, wired Dismiss/Invalidate actions, and kept booking acceptance deferred to Phase 3B.
- **[`frontend/src/app/matches/page.tsx`](file:///c:/Avishkar%20Project/frontend/src/app/matches/page.tsx)**:
  - Replaced legacy `runMatching`/`getMatches`/`acceptMatch` workflow with real database endpoints (`GET /api/v1/ride-requests`, `GET /api/v1/ride-requests/{id}`, `POST /api/v1/match-offers/run`, `GET /api/v1/match-offers`, `GET /api/v1/match-offers/{id}`, `POST /api/v1/match-offers/{id}/invalidate`).
  - Added duplicate-run protection (`runInFlightRef`), non-active request explanations, request selector, status filters, sorting (`score`, `fare`, `savings`, `detour`), and `"Include expired & dismissed"` toggle with zero fake fallback offers.

---

## 3. Verification & Test Results

- **Frontend Automated Tests ([`frontend/tests/phase3a.test.mjs`](file:///c:/Avishkar%20Project/frontend/tests/phase3a.test.mjs))**: `node --test tests/phase3a.test.mjs` — **7 / 7 passed, 0 failed**.
- **TypeScript Type Check**: `npx tsc --noEmit` — **Passed (exit 0)**.
- **Targeted ESLint Check (Phase 3A files)**: `npx eslint src/types/index.ts src/utils/normalizedUtils.ts src/app/book/page.tsx src/app/matches/page.tsx src/components/OfferCard.tsx src/components/OfferDetailsModal.tsx tests/phase3a.test.mjs` — **Passed (exit 0, 0 errors, 0 warnings)**. *(Note: global `npm run lint` still flags pre-existing untouched `public/draco/draco_decoder.js`, untouched `src/app/page.tsx:291`, and pre-existing `Promise<any>` at `src/services/api.ts:161-162`.)*
- **Next.js Production Build**: `npm run build` (`Next.js 16.4.6` Turbopack) — **Passed (exit 0, 11 / 11 static pages generated)**.
- **Backend Test Suite**: `python -m unittest test_app.py -v` — **22 / 22 passed (`OK` in 22.604s)**.

---

## 4. Explicit Scope Exclusions (Deferred to Phase 3B / Later)

- Booking acceptance (`POST /api/v1/match-offers/{offer_id}/accept`) and booking cancellation (`POST /api/v1/bookings/{booking_id}/cancel`) remain intentionally unintegrated until **Phase 3B**.
- Real-time WebSockets, live GPS tracking, payment gateways, PWA manifest/service worker, and driver verification remain out of scope for Phase 3A.
