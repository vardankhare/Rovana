# Rovana — AI-Assisted Shared Cab Pooling Platform

> **Tagline:** Same Direction. Smarter Journeys.  
> **Brand:** Converge Mobility  
> **Edition:** National Student Competition Demonstration Prototype

---

## 1. Executive Summary

**Rovana** is a mobility-tech platform engineered to eliminate empty cab seats, slash urban commuting expenses, and curb carbon emissions through explainable geometric route pooling. 

Unlike traditional ride-hailing aggregators that either charge full solo meter rates or enforce rigid bus-like routes, Rovana unites unrelated commuters traveling along compatible urban corridors. By combining **spatial bearing alignment**, **precedence-constrained stop sequencing**, and **detour-weighted fare reconciliation**, Rovana delivers personal cab comfort at public transit economics.

> [!NOTE]
> **Competition Demonstration Notice:**  
> Rovana is a demonstration prototype developed for a national-level student competition. All passenger requests, vehicle registration numbers, driver profiles, and fare metrics are deterministic demonstration models based on realistic Mumbai transit corridors. No live commercial cab bookings are placed, and no real monetary transactions occur.

---

## 2. Key Capabilities & End-to-End Workflow

1. **Overview & Landing Page**
   - Instant booking panel with Mumbai transit landmarks.
   - Interactive fare splitting demonstrator showing solo vs. shared costs.
   - Core value pillars: Smart Matching, Fair Fare Splitting, and Social Capacity Control.
   - Simulated demonstration performance metrics.

2. **Booking Interface (`/book`)**
   - Origin and destination selection with Mumbai presets (CSMT, Dadar, BKC, Airport T2, Powai, NESCO, Vashi).
   - HTML5 pickup time input with flexible time window slider (±5 to ±45 mins).
   - Passenger count selection (1 to 4 riders).
   - Maximum acceptable detour slider (+1.0 to +8.0 km) with live threshold visualizer.
   - Luggage and accessibility toggles.
   - Live schematic route corridor preview.

3. **Deterministic Shared Ride Matching Engine**
   - **Directional Bearing & Overlap:** Evaluates forward azimuths and route overlap (minimum 30% corridor alignment).
   - **Safe Social Capacity:** Vehicles capped at 2–3 passengers (Sedan/Mini) or 4 (SUV).
   - **Stop Sequencing:** Minimizes total road distance subject to the precedence constraint (Pickup before Drop-off).
   - **Detour Enforcement:** Strictly rejects any match exceeding the passenger's detour threshold.
   - **Explainable Match Scores:** Ranked match suggestions with clear justifications.

4. **Find Shared Rides (`/matches`)**
   - Premium cards with vehicle model, fictional registration, driver avatar, and rating.
   - Working sorting (Recommended Score, Lowest Fare, Shortest Wait, Lowest Detour).
   - Filtering by vehicle category (Sedan, SUV, Mini) and max detour.
   - Interactive "View Route & Stops" and "Accept Ride" actions.

5. **Ride Details Modal**
   - Offline interactive SVG schematic route map with sequence numbers and stop tooltips.
   - Detailed ordered timeline (Pick 1 ➔ Pick 2 ➔ Drop 1 ➔ Drop 2).
   - Fictional driver and vehicle profile.
   - Transparent fare comparison (Solo cab vs. Rovana pooled share).
   - Prototype cancellation rules and one-click confirmation.

6. **Fare Splitting & Mathematical Invariant Guarantee**
   - Distance and detour-weighted proportional allocation.
   - Mathematical Invariant: **$\sum \text{Allocated Shares} \equiv \text{Total Pooled Fare}$** (100% reconciled).
   - Automatic detour rebate for passenger inconvenience.
   - Zero surge pricing policy.

7. **My Trips (`/trips`)**
   - Filterable tabs: **Upcoming**, **Completed**, and **Cancelled**.
   - Persistent across refreshes via local SQLite database.
   - Interactive cancellation dialog with reason selection.
   - Re-activation of previously cancelled trips upon acceptance.

8. **Admin & Analytics Dashboard (`/admin`)**
   - Complete competition evaluation suite with all 9 core metrics.
   - Recharts visualizations:
     - *Requests by Time Window (Total vs. Matched)*
     - *Fare Savings by Transit Corridor (Solo vs. Rovana Share)*
   - Baseline Solo Fleet vs. Rovana Pooled Fleet impact table (41.5% CO₂ reduction).
   - **"Run Demo Simulation"** button that executes repeatable benchmarks with fixed random seed (Seed 42).

---

## 3. Technology Stack

- **Frontend:** Next.js 16 (App Router) with React 19, TypeScript, and Tailwind CSS.
- **Visualizations:** Recharts (responsive analytics charts).
- **Icons & Primitives:** Lucide React icons.
- **Mapping:** Offline-resilient SVG Schematic Route Canvas with coordinate projection.
- **Backend:** Python 3.14 with FastAPI, Pydantic v2, and SQLite via SQLAlchemy.
- **Testing:** Python unittest with FastAPI TestClient.

---

## 4. Quick Start & Execution

### Option A: One-Command Master Launcher (Recommended)

Run the master launcher script from the project root:

```bash
python run_app.py
```

*Or on Windows, simply double-click `start_prototype.bat`.*

This automatically launches:
- **FastAPI Backend:** [http://127.0.0.1:8000](http://127.0.0.1:8000)
- **Interactive API Documentation:** [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)
- **Next.js Web Application:** [http://localhost:3000](http://localhost:3000)

---

### Option B: Running Services Individually

#### 1. Run Backend Unit and Integration Tests
```bash
python backend/test_app.py
```
*All 9 tests verify spatial distance, corridor overlap, stop sequencing, mathematical fare reconciliation, and full API workflow.*

#### 2. Start FastAPI Backend
```bash
python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

#### 3. Start Next.js Frontend
```bash
cd frontend
npm run start
```
*(Or `npm run dev` for development mode).*

---

## 5. Live Demonstration Scenario for Judges

1. **Homepage:** Open [http://localhost:3000](http://localhost:3000). Review the brand tagline *"Same Direction. Smarter Journeys."* and experiment with the interactive fare slider.
2. **Booking:** Click "Book a Ride", select **Dadar Central ➔ Airport T2** (or use the popular corridor preset pill), set detour to **4.0 km**, and click **"Find Compatible Shared Rides"**.
3. **Review Matches:** Notice the ranked matches with vehicle specifications, driver ratings, detour kilometers, and fare savings. Try sorting by "Lowest Fare" and "Lowest Detour".
4. **Inspect Route:** Click **"View Route & Stops"** on the top match. Observe the interactive schematic route map with ordered stops and the fare division table.
5. **Accept Ride:** Click **"Confirm & Accept Shared Ride"**. Observe the confirmation notice and automatic transition into **My Trips**.
6. **My Trips Management:** View the newly confirmed trip under the **Upcoming** tab. Open the itinerary or test the cancellation modal.
7. **Judge Analytics:** Navigate to **Admin & Analytics**. Inspect the 9 KPI indicators, explore the Recharts charts, and click **"Run Demo Simulation"** to observe benchmark execution in under 15 milliseconds.

---

## 6. Codebase Architecture

```text
c:\Avishkar Project\
├── backend\
│   ├── app\
│   │   ├── engine\
│   │   │   ├── fare_calculator.py   # Proportional allocation & reconciliation invariant
│   │   │   ├── geo.py               # Haversine distance, urban circuity, corridor overlap
│   │   │   ├── matcher.py           # Precedence sequencing & detour filtering
│   │   │   └── mock_data.py         # 14 Mumbai demo passenger requests & drivers
│   │   ├── routers\
│   │   │   ├── analytics.py         # KPI metrics, evaluation charts, simulation reset
│   │   │   ├── locations.py         # 14 Mumbai transit landmarks with coordinates
│   │   │   ├── matches.py           # Matching execution, candidate listing, accept/reject
│   │   │   └── trips.py             # Trip requests, confirmed trips, cancellation
│   │   ├── database.py              # SQLite configuration
│   │   ├── locations.py             # Location definitions & lookups
│   │   ├── main.py                  # FastAPI app with CORS & demo data seeder
│   │   ├── models.py                # SQLAlchemy DB models
│   │   └── schemas.py               # Pydantic v2 request/response schemas
│   └── test_app.py                  # Unit and integration test suite
│
├── frontend\
│   ├── src\
│   │   ├── app\
│   │   │   ├── admin\page.tsx       # Admin & Analytics judge dashboard
│   │   │   ├── book\page.tsx        # Booking interface with live corridor preview
│   │   │   ├── how-it-works\page.tsx# Algorithmic deep dive & interactive FAQ
│   │   │   ├── matches\page.tsx     # Find Shared Rides with sorting & filters
│   │   │   ├── trips\page.tsx       # My Trips (Upcoming, Completed, Cancelled)
│   │   │   ├── globals.css          # Rovana color tokens & liquid glass styles
│   │   │   ├── layout.tsx           # Responsive layout with sidebar & mobile bars
│   │   │   └── page.tsx             # Overview / Landing page
│   │   ├── components\
│   │   │   ├── CancelTripModal.tsx  # Cancellation dialog with reason selection
│   │   │   ├── Footer.tsx           # Disclaimer, prototype notice & credits
│   │   │   ├── Header.tsx           # Page header with breadcrumbs & demo pills
│   │   │   ├── Navigation.tsx       # Desktop sidebar + mobile top & bottom nav
│   │   │   ├── RideCard.tsx         # Shared ride proposal card
│   │   │   ├── RideDetailsModal.tsx # Route itinerary, map, and driver profile
│   │   │   └── SchematicRouteMap.tsx# Offline-resilient interactive SVG route map
│   │   ├── services\
│   │   │   └── api.ts               # Typed API client with graceful fallbacks
│   │   └── types\
│   │       └── index.ts             # Domain interfaces & API contracts
│   ├── next.config.ts               # API proxy rewrites & remote image config
│   └── package.json                 # Next.js, React, Tailwind, Recharts, Lucide
│
├── run_app.py                       # Single-command concurrent launcher
├── start_prototype.bat              # Windows 1-click launcher
└── README.md                        # Project documentation & competition manual
```

---

## 7. License & Credits

Developed by **Converge Mobility** for the national student competition demonstration.  
Built with pride using Python, FastAPI, Next.js, and Tailwind CSS.
