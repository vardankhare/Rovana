"""
Isolated Interactive Demo Ride Journey Service for Rovana Project Presentation.

Demonstrates the complete 9-stage shared cab pooling lifecycle for a realistic
Mumbai Airport -> Andheri East -> Powai shared journey using Rovana's real
geographic (`geo.py`), fare allocation (`fare_calculator.py`), and route progress
(`route_progress.py`) engines without touching the real SQLite/PostgreSQL database,
real user accounts, OTPs, SMS/email gateways, or payment systems.
"""

from collections import OrderedDict
from datetime import datetime, timedelta, timezone
import os
import re
import threading
from typing import Any, Dict, List, Literal, Optional
import uuid

from fastapi import HTTPException, status

from ..engine.fare_calculator import calculate_fare_allocation
from ..engine.geo import (
    angular_difference,
    calculate_bearing,
    calculate_route_overlap,
    estimate_road_distance,
    estimate_travel_time_minutes,
)
from ..engine.route_progress import (
    GpsFixInput,
    RouteWaypoint,
    TripRouteRuntimeState,
    build_planned_route,
    evaluate_route_progress,
)
from ..locations import get_location_by_id

MAX_DEMO_SESSIONS = 100
SESSION_ID_PATTERN = re.compile(r"^[a-zA-Z0-9_-]{4,64}$")

DemoStageKey = Literal[
    "search",
    "discover_match",
    "match_and_accept",
    "booking_confirmed",
    "driver_accepted",
    "pickup_arrival",
    "start_trip",
    "in_trip",
    "completed",
]

DemoActionKey = Literal[
    "find_shared_ride",
    "accept_match",
    "confirm_booking",
    "driver_accept",
    "simulate_arrival",
    "start_ride",
    "advance_trip",
    "complete_ride",
    "report_demo_safety",
    "reset",
]

STAGE_DEFINITIONS: List[Dict[str, Any]] = [
    {
        "index": 1,
        "key": "search",
        "title": "Search for a Ride",
        "short_label": "Search",
        "summary": "Select Mumbai Airport (CSMIA T2) as your pickup and Powai as your destination to search for compatible shared cabs.",
    },
    {
        "index": 2,
        "key": "discover_match",
        "title": "Discover Shared Ride",
        "short_label": "Discover Match",
        "summary": "Aarav Mehta is departing from the same Mumbai Airport terminal toward Andheri East along the same corridor.",
    },
    {
        "index": 3,
        "key": "match_and_accept",
        "title": "Match and Accept",
        "short_label": "Match & Accept",
        "summary": "Review the pooled match offer, stop sequence, overlap score, and estimated savings before reserving your seat.",
    },
    {
        "index": 4,
        "key": "booking_confirmed",
        "title": "Booking Confirmation",
        "short_label": "Booking Confirmed",
        "summary": "Your demo seat reservation is confirmed with pickup bay details and passenger roster locked.",
    },
    {
        "index": 5,
        "key": "driver_accepted",
        "title": "Driver Accepts the Ride",
        "short_label": "Driver Accepts",
        "summary": "Verified demo driver Vikramaditya S. Deshmukh accepts the trip dispatch from the Driver Hub workflow.",
    },
    {
        "index": 6,
        "key": "pickup_arrival",
        "title": "Pickup & Arrival",
        "short_label": "Pickup & Arrival",
        "summary": "The cab arrives at Mumbai Airport T2 Arrivals Pillar 4 where Demo Passenger and Aarav Mehta meet and board.",
    },
    {
        "index": 7,
        "key": "start_trip",
        "title": "Start the Shared Trip",
        "short_label": "Start Trip",
        "summary": "The shared trip transitions to in-progress with live route telemetry and ordered drop-off stops.",
    },
    {
        "index": 8,
        "key": "in_trip",
        "title": "In-Trip Experience",
        "short_label": "In-Trip",
        "summary": "Follow real-time corridor progress, Aarav Mehta's Andheri East drop-off, live ETA updates, and safety tools.",
    },
    {
        "index": 9,
        "key": "completed",
        "title": "End the Ride",
        "short_label": "Completed",
        "summary": "Arrival at Powai, Mumbai. Trip marked completed with final reconciled demo fare split and group savings.",
    },
]

# Geographically authentic corridor points in Mumbai:
# Airport T2 (19.0974, 72.8744) -> Andheri East Marol/Chakala (19.1112, 72.8788) -> Powai (19.1176, 72.9060)
ANDHERI_EAST_HUB = {
    "id": "demo_andheri_east",
    "name": "Andheri East, Mumbai (Chakala / Marol Junction)",
    "short_name": "Andheri East, Mumbai",
    "lat": 19.1112,
    "lng": 72.8788,
    "address": "Andheri-Kurla Road, Marol, Andheri East, Mumbai",
}

DEMO_DRIVER_PROFILE = {
    "id": "demo_drv_01",
    "display_name": "Vikramaditya S. Deshmukh",
    "role_label": "Verified Demo Driver",
    "profile_summary": "Airport-Powai Corridor Partner · Bilingual (EN/HI/MR) · Background-verified demo profile",
    "rating": 4.92,
    "rating_label": "4.92 ★ (Demo Data)",
    "total_trips": 1280,
    "license_status": "Demo Verified · Valid through Dec 2028",
    "pickup_bay": "Mumbai Airport (CSMIA T2) · Arrivals Pillar 4 Shared Cab Bay",
    "is_demo": True,
}

DEMO_VEHICLE_PROFILE = {
    "id": "demo_veh_01",
    "category": "Sedan",
    "make_model": "Maruti Suzuki Dzire ZXi",
    "color": "Pearl White",
    "registration_number": "MH-02-DEMO-4821",
    "fuel_type": "CNG Green Hybrid",
    "passenger_seat_capacity": 4,
    "luggage_capacity": 3,
    "wheelchair_accessible": False,
    "car_image": "/cars/dzire.jpg",
    "is_demo": True,
}


def _is_production_environment() -> bool:
    return os.getenv("ENVIRONMENT", "development").strip().lower() == "production"


def _assert_demo_allowed() -> None:
    if _is_production_environment():
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Demo journey mode is disabled in production environments.",
        )


def _normalize_session_id(raw: Optional[str]) -> str:
    clean = (raw or "").strip()
    if clean and SESSION_ID_PATTERN.match(clean):
        return clean
    return f"demo_sess_{uuid.uuid4().hex[:12]}"


def _compute_demo_corridor_metrics() -> Dict[str, Any]:
    """Compute realistic road distances, overlap, and reconciled fares via Rovana engines."""
    airport = get_location_by_id("airport_t2")
    powai = get_location_by_id("powai")
    if not airport or not powai:
        raise RuntimeError("Canonical Airport T2 and Powai hubs must exist.")

    andheri_lat = float(ANDHERI_EAST_HUB["lat"])
    andheri_lng = float(ANDHERI_EAST_HUB["lng"])

    solo_a_dist = estimate_road_distance(airport.lat, airport.lng, powai.lat, powai.lng)
    solo_a_dur = estimate_travel_time_minutes(solo_a_dist)

    solo_b_dist = estimate_road_distance(airport.lat, airport.lng, andheri_lat, andheri_lng)
    solo_b_dur = estimate_travel_time_minutes(solo_b_dist)

    leg1_dist = solo_b_dist
    leg1_dur = solo_b_dur
    leg2_dist = estimate_road_distance(andheri_lat, andheri_lng, powai.lat, powai.lng)
    leg2_dur = estimate_travel_time_minutes(leg2_dist)

    pooled_dist = round(leg1_dist + leg2_dist, 1)
    pooled_dur = leg1_dur + leg2_dur + 2  # +2 min passenger alighting dwell at Andheri East
    detour_a_km = round(max(0.0, pooled_dist - solo_a_dist), 1)

    bearing_a = calculate_bearing(airport.lat, airport.lng, powai.lat, powai.lng)
    bearing_b = calculate_bearing(airport.lat, airport.lng, andheri_lat, andheri_lng)
    angle_diff = round(angular_difference(bearing_a, bearing_b), 1)

    overlap_raw = calculate_route_overlap(
        (airport.lat, airport.lng),
        (powai.lat, powai.lng),
        (airport.lat, airport.lng),
        (andheri_lat, andheri_lng),
    )
    overlap_pct = round(overlap_raw * 100.0, 1)
    match_score = max(72, min(98, int(round(60 + (overlap_raw * 45)))))

    fare_summary = calculate_fare_allocation(
        passengers=[
            {
                "passenger_id": "demo_pax_a",
                "passenger_name": "Demo Passenger (You)",
                "solo_distance_km": solo_a_dist,
                "solo_duration_min": solo_a_dur,
                "detour_km": detour_a_km,
            },
            {
                "passenger_id": "demo_pax_b",
                "passenger_name": "Aarav Mehta",
                "solo_distance_km": solo_b_dist,
                "solo_duration_min": solo_b_dur,
                "detour_km": 0.0,
            },
        ],
        pooled_distance_km=pooled_dist,
        pooled_duration_min=pooled_dur,
        category="Sedan",
    )

    return {
        "airport": airport,
        "powai": powai,
        "andheri_east": ANDHERI_EAST_HUB,
        "solo_a_dist": solo_a_dist,
        "solo_a_dur": solo_a_dur,
        "solo_b_dist": solo_b_dist,
        "solo_b_dur": solo_b_dur,
        "leg1_dist": leg1_dist,
        "leg1_dur": leg1_dur,
        "leg2_dist": leg2_dist,
        "leg2_dur": leg2_dur,
        "pooled_dist": pooled_dist,
        "pooled_dur": pooled_dur,
        "detour_a_km": detour_a_km,
        "bearing_a": round(bearing_a, 1),
        "bearing_b": round(bearing_b, 1),
        "angle_diff": angle_diff,
        "overlap_pct": overlap_pct,
        "match_score": match_score,
        "fare_summary": fare_summary.model_dump(),
    }


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


class DemoSessionRecord:
    """Ephemeral per-session container holding isolated demo journey state."""

    def __init__(self, session_id: str) -> None:
        self.session_id = session_id
        self.metrics = _compute_demo_corridor_metrics()
        self.reset()

    def reset(self) -> None:
        now = datetime.now(timezone.utc)
        self.created_at = now
        self.updated_at = now
        self.departure_at = now + timedelta(minutes=10)
        self.stage_index = 1
        self.stage_key: DemoStageKey = "search"
        self.in_trip_step = 0  # 0=not started, 1=Sahar/Andheri-Kurla, 2=Andheri East Dropoff, 3=JVLR/IIT approach
        self.driver_acceptance_status = "pending"
        self.booking_status = "not_booked"
        self.trip_status = "not_started"
        self.pickup_confirmed = False
        self.aarav_dropped_off = False
        self.safety_reports: List[Dict[str, Any]] = []
        self.activity_log: List[Dict[str, str]] = [
            {
                "timestamp": _iso(now),
                "stage": "search",
                "message": "DEMO MODE initialized — ready to search Mumbai Airport (T2) to Powai.",
            }
        ]
        self.runtime_state: Optional[TripRouteRuntimeState] = None
        self.live_location: Optional[Dict[str, Any]] = None
        self.route_progress: Optional[Dict[str, Any]] = None
        self.completed_at: Optional[datetime] = None

    def _log(self, stage: str, message: str) -> None:
        self.updated_at = datetime.now(timezone.utc)
        self.activity_log.append(
            {
                "timestamp": _iso(self.updated_at),
                "stage": stage,
                "message": message,
            }
        )

    def _build_stops(self) -> List[Dict[str, Any]]:
        airport = self.metrics["airport"]
        andheri = self.metrics["andheri_east"]
        powai = self.metrics["powai"]

        dep_t = self.departure_at
        t_leg1 = dep_t + timedelta(minutes=self.metrics["leg1_dur"])
        t_leg2 = dep_t + timedelta(minutes=self.metrics["pooled_dur"])

        s1_status = "pending"
        if self.stage_index == 6:
            s1_status = "arrived"
        elif self.stage_index >= 7:
            s1_status = "completed"

        s2_status = "pending"
        if self.stage_index == 8 and self.in_trip_step == 2:
            s2_status = "completed"
        elif self.stage_index == 8 and self.in_trip_step >= 3:
            s2_status = "completed"
        elif self.stage_index == 9:
            s2_status = "completed"

        s3_status = "completed" if self.stage_index == 9 else "pending"

        return [
            {
                "id": "demo_stp_1",
                "sequence_order": 1,
                "type": "pickup",
                "stop_type": "pickup",
                "stop_role": "origin",
                "passenger_id": "demo_pax_a",
                "passenger_name": "Demo Passenger (You) + Aarav Mehta",
                "location_id": airport.id,
                "location_name": "Mumbai Airport (CSMIA T2)",
                "lat": airport.lat,
                "lng": airport.lng,
                "latitude": airport.lat,
                "longitude": airport.lng,
                "estimated_time": dep_t.strftime("%H:%M"),
                "estimated_arrival_at": _iso(dep_t),
                "actual_arrival_at": _iso(dep_t) if self.stage_index >= 6 else None,
                "status": s1_status,
                "is_user": True,
                "is_own_stop": True,
            },
            {
                "id": "demo_stp_2",
                "sequence_order": 2,
                "type": "dropoff",
                "stop_type": "dropoff",
                "stop_role": "dropoff",
                "passenger_id": "demo_pax_b",
                "passenger_name": "Aarav Mehta [DEMO]",
                "location_id": andheri["id"],
                "location_name": "Andheri East, Mumbai (Chakala / Marol)",
                "lat": andheri["lat"],
                "lng": andheri["lng"],
                "latitude": andheri["lat"],
                "longitude": andheri["lng"],
                "estimated_time": t_leg1.strftime("%H:%M"),
                "estimated_arrival_at": _iso(t_leg1),
                "actual_arrival_at": _iso(t_leg1) if s2_status == "completed" else None,
                "status": s2_status,
                "is_user": False,
                "is_own_stop": False,
            },
            {
                "id": "demo_stp_3",
                "sequence_order": 3,
                "type": "dropoff",
                "stop_type": "dropoff",
                "stop_role": "destination",
                "passenger_id": "demo_pax_a",
                "passenger_name": "Demo Passenger (You)",
                "location_id": powai.id,
                "location_name": "Powai, Mumbai (Hiranandani / IIT)",
                "lat": powai.lat,
                "lng": powai.lng,
                "latitude": powai.lat,
                "longitude": powai.lng,
                "estimated_time": t_leg2.strftime("%H:%M"),
                "estimated_arrival_at": _iso(t_leg2),
                "actual_arrival_at": _iso(t_leg2) if s3_status == "completed" else None,
                "status": s3_status,
                "is_user": True,
                "is_own_stop": True,
            },
        ]

    def _evaluate_gps_checkpoint(
        self,
        lat: float,
        lng: float,
        speed_mps: float,
        heading_deg: float,
        minutes_offset: int,
    ) -> None:
        stops = self._build_stops()
        waypoints = [
            RouteWaypoint(
                sequence_order=s["sequence_order"],
                name=s["location_name"],
                latitude=s["latitude"],
                longitude=s["longitude"],
                stop_type=s["stop_type"],
                status=s["status"],
                stop_id=s["id"],
            )
            for s in stops
        ]
        planned = build_planned_route(
            waypoints,
            trip_total_distance_km=self.metrics["pooled_dist"],
            trip_total_duration_min=self.metrics["pooled_dur"],
        )
        if not planned:
            return
        if self.runtime_state is None:
            self.runtime_state = TripRouteRuntimeState(trip_id="DEMO-TR-2041")

        recorded_at = self.departure_at + timedelta(minutes=minutes_offset)
        fix = GpsFixInput(
            latitude=lat,
            longitude=lng,
            recorded_at=recorded_at,
            accuracy_m=10.0,
            speed_mps=speed_mps,
            heading_deg=heading_deg,
        )
        eval_res = evaluate_route_progress(
            planned,
            fix,
            self.runtime_state,
            now_utc=recorded_at,
            is_stale_or_paused=False,
        )
        snap = eval_res.snapshot
        self.live_location = {
            "latitude": lat,
            "longitude": lng,
            "accuracy_m": 10.0,
            "speed_mps": speed_mps,
            "heading_deg": heading_deg,
            "recorded_at": _iso(recorded_at),
        }
        self.route_progress = {
            "total_distance_km": snap.total_distance_km,
            "distance_travelled_km": snap.distance_travelled_km,
            "remaining_distance_km": snap.remaining_distance_km,
            "completion_pct": snap.completion_pct,
            "eta_minutes": snap.eta_minutes,
            "estimated_arrival_at": _iso(snap.estimated_arrival_at) if snap.estimated_arrival_at else None,
            "eta_is_live": snap.eta_is_live,
            "eta_source": snap.eta_source,
            "smoothed_speed_kmh": snap.smoothed_speed_kmh,
            "is_stationary": snap.is_stationary,
            "signal_quality": snap.signal_quality,
            "deviation_status": snap.deviation_status,
            "is_deviated": snap.is_deviated,
            "distance_from_route_m": snap.distance_from_route_m,
            "next_stop_name": snap.next_stop_name,
            "next_stop_distance_km": snap.next_stop_distance_km,
            "next_stop_eta_minutes": snap.next_stop_eta_minutes,
            "calculated_at": _iso(snap.calculated_at) if snap.calculated_at else _iso(recorded_at),
        }

    def apply_action(
        self,
        action: DemoActionKey,
        *,
        safety_note: Optional[str] = None,
    ) -> None:
        if action == "reset":
            self.reset()
            return

        if action == "find_shared_ride":
            if self.stage_index != 1:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Search action applies only at Stage 1 (Search for a Ride).",
                )
            self.stage_index = 2
            self.stage_key = "discover_match"
            self._log(
                "discover_match",
                f"Matched with Aarav Mehta (Mumbai Airport T2 -> Andheri East): {self.metrics['overlap_pct']:.0f}% corridor overlap, +{self.metrics['detour_a_km']:.1f} km detour.",
            )
            return

        if action == "accept_match":
            if self.stage_index != 2:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Accept Match requires being on Stage 2 (Discover Shared Ride).",
                )
            self.stage_index = 3
            self.stage_key = "match_and_accept"
            self._log(
                "match_and_accept",
                "Selected shared offer DEMO-OFR-7721. Presenting pre-booking confirmation review.",
            )
            return

        if action == "confirm_booking":
            if self.stage_index != 3:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Confirm Booking requires being on Stage 3 (Match and Accept).",
                )
            self.stage_index = 4
            self.stage_key = "booking_confirmed"
            self.booking_status = "confirmed"
            self.trip_status = "scheduled"
            self._log(
                "booking_confirmed",
                "Booking DEMO-BK-8421 confirmed. Seat reserved alongside Aarav Mehta; awaiting driver acceptance.",
            )
            return

        if action == "driver_accept":
            if self.stage_index != 4:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Driver Acceptance requires Stage 4 (Booking Confirmation).",
                )
            self.stage_index = 5
            self.stage_key = "driver_accepted"
            self.driver_acceptance_status = "accepted"
            # Driver approaches Terminal 2 from Sahar Road
            self.live_location = {
                "latitude": 19.0928,
                "longitude": 72.8712,
                "accuracy_m": 12.0,
                "speed_mps": 6.8,
                "heading_deg": 32.0,
                "recorded_at": _iso(datetime.now(timezone.utc)),
            }
            self._log(
                "driver_accepted",
                "Demo driver Vikramaditya S. Deshmukh accepted dispatch (Maruti Suzuki Dzire ZXi · MH-02-DEMO-4821).",
            )
            return

        if action == "simulate_arrival":
            if self.stage_index != 5:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Simulate Driver Arrival requires Stage 5 (Driver Accepts).",
                )
            self.stage_index = 6
            self.stage_key = "pickup_arrival"
            self.pickup_confirmed = True
            airport = self.metrics["airport"]
            self.live_location = {
                "latitude": airport.lat,
                "longitude": airport.lng,
                "accuracy_m": 8.0,
                "speed_mps": 0.0,
                "heading_deg": float(self.metrics["bearing_a"]),
                "recorded_at": _iso(datetime.now(timezone.utc)),
            }
            self._log(
                "pickup_arrival",
                "Cab arrived at Mumbai Airport (CSMIA T2) Arrivals Pillar 4. Demo Passenger and Aarav Mehta met at the pickup bay.",
            )
            return

        if action == "start_ride":
            if self.stage_index != 6:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Start Ride requires Stage 6 (Pickup & Arrival).",
                )
            self.stage_index = 7
            self.stage_key = "start_trip"
            self.booking_status = "boarded"
            self.trip_status = "in_progress"
            airport = self.metrics["airport"]
            self.runtime_state = TripRouteRuntimeState(trip_id="DEMO-TR-2041")
            self._evaluate_gps_checkpoint(
                lat=airport.lat,
                lng=airport.lng,
                speed_mps=5.8,
                heading_deg=float(self.metrics["bearing_b"]),
                minutes_offset=0,
            )
            self._log(
                "start_trip",
                "Shared trip DEMO-TR-2041 started. Both passengers onboard; navigating toward Andheri East then Powai.",
            )
            return

        if action == "advance_trip":
            if self.stage_index == 7:
                self.stage_index = 8
                self.stage_key = "in_trip"
                self.in_trip_step = 1
                self._evaluate_gps_checkpoint(
                    lat=19.1038,
                    lng=72.8764,
                    speed_mps=7.5,
                    heading_deg=18.0,
                    minutes_offset=3,
                )
                self._log(
                    "in_trip",
                    "In-trip checkpoint 1/3: Proceeding north on Sahar Elevated & Andheri-Kurla Road toward Andheri East.",
                )
                return

            if self.stage_index == 8:
                if self.in_trip_step < 2:
                    self.in_trip_step = 2
                    self.aarav_dropped_off = True
                    andheri = self.metrics["andheri_east"]
                    self._evaluate_gps_checkpoint(
                        lat=float(andheri["lat"]),
                        lng=float(andheri["lng"]),
                        speed_mps=4.5,
                        heading_deg=65.0,
                        minutes_offset=max(4, self.metrics["leg1_dur"]),
                    )
                    self._log(
                        "in_trip",
                        "In-trip checkpoint 2/3: Arrived at Andheri East, Mumbai. Aarav Mehta alighted; continuing toward Powai via JVLR.",
                    )
                    return
                if self.in_trip_step < 3:
                    self.in_trip_step = 3
                    self._evaluate_gps_checkpoint(
                        lat=19.1154,
                        lng=72.8958,
                        speed_mps=8.2,
                        heading_deg=76.0,
                        minutes_offset=max(7, self.metrics["pooled_dur"] - 3),
                    )
                    self._log(
                        "in_trip",
                        "In-trip checkpoint 3/3: Cruising along Jogeshwari-Vikhroli Link Rd (JVLR) approaching Powai, Mumbai.",
                    )
                    return
                # Already at step 3 -> transition directly to completion
                self._complete_journey()
                return

            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Advance Trip applies at Stage 7 (Start Trip) or Stage 8 (In-Trip).",
            )

        if action == "complete_ride":
            if self.stage_index not in (7, 8):
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Complete Ride requires an active in-progress trip (Stage 7 or 8).",
                )
            self._complete_journey()
            return

        if action == "report_demo_safety":
            if self.stage_index not in (7, 8):
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Demo safety reporting is available while the shared trip is active.",
                )
            note = (safety_note or "Simulated route check / passenger assistance check").strip()[:180]
            incident = {
                "id": f"DEMO-INC-{len(self.safety_reports) + 1:02d}",
                "incident_type": "safety_concern",
                "severity": "high",
                "description": f"[DEMO] {note}",
                "status": "open",
                "created_at": _iso(datetime.now(timezone.utc)),
                "notice": "Demo safety event recorded only in isolated demo session state — zero real admin alerts sent.",
            }
            self.safety_reports.append(incident)
            self._log(
                "in_trip",
                f"Recorded isolated demo safety test ({incident['id']}) without touching production incident tables.",
            )
            return

        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported demo action: '{action}'.",
        )

    def _complete_journey(self) -> None:
        self.stage_index = 9
        self.stage_key = "completed"
        self.in_trip_step = 3
        self.aarav_dropped_off = True
        self.booking_status = "completed"
        self.trip_status = "completed"
        self.completed_at = datetime.now(timezone.utc)
        powai = self.metrics["powai"]
        self._evaluate_gps_checkpoint(
            lat=powai.lat,
            lng=powai.lng,
            speed_mps=0.0,
            heading_deg=float(self.metrics["bearing_a"]),
            minutes_offset=self.metrics["pooled_dur"],
        )
        self._log(
            "completed",
            "Arrived at Powai, Mumbai (Hiranandani Gardens / IIT). Trip DEMO-TR-2041 completed & demo fare summary reconciled.",
        )

    def serialize(self) -> Dict[str, Any]:
        m = self.metrics
        fare_summary = m["fare_summary"]
        pax_a_fare = fare_summary["passenger_breakdowns"][0]
        pax_b_fare = fare_summary["passenger_breakdowns"][1]
        stops = self._build_stops()

        driver_visible = self.stage_index >= 4
        accepted_by_driver = self.stage_index >= 5

        next_action_map = {
            1: {"action": "find_shared_ride", "label": "Find Shared Ride"},
            2: {"action": "accept_match", "label": "Accept Match"},
            3: {"action": "confirm_booking", "label": "Confirm Booking"},
            4: {"action": "driver_accept", "label": "Driver Accepts"},
            5: {"action": "simulate_arrival", "label": "Simulate Driver Arrival"},
            6: {"action": "start_ride", "label": "Start Ride"},
            7: {"action": "advance_trip", "label": "Advance Trip"},
            8: (
                {"action": "advance_trip", "label": "Advance Trip"}
                if self.in_trip_step < 3
                else {"action": "complete_ride", "label": "Complete Ride"}
            ),
            9: {"action": "reset", "label": "Reset Demo"},
        }

        booking_obj = None
        if self.stage_index >= 4:
            booking_obj = {
                "id": "DEMO-BK-8421",
                "trip_id": "DEMO-TR-2041",
                "ride_request_id": "DEMO-REQ-1001",
                "match_offer_id": "DEMO-OFR-7721",
                "status": self.booking_status,
                "trip_status": self.trip_status,
                "seats_allocated": 1,
                "solo_fare_inr": pax_a_fare["solo_fare"],
                "pooled_fare_inr": pax_a_fare["pooled_fare"],
                "savings_amount_inr": pax_a_fare["savings_amount"],
                "savings_pct": pax_a_fare["savings_percentage"],
                "origin_name": "Mumbai Airport (CSMIA T2)",
                "destination_name": "Powai, Mumbai (Hiranandani / IIT)",
                "scheduled_departure_at": _iso(self.departure_at),
                "estimated_arrival_at": _iso(self.departure_at + timedelta(minutes=m["pooled_dur"])),
                "driver": DEMO_DRIVER_PROFILE if driver_visible else None,
                "vehicle": DEMO_VEHICLE_PROFILE if driver_visible else None,
                "driver_acceptance_status": self.driver_acceptance_status,
                "pickup_bay": DEMO_DRIVER_PROFILE["pickup_bay"],
                "stops": stops,
                "co_passengers": [
                    {
                        "passenger_id": "demo_pax_b",
                        "passenger_label": "Aarav Mehta [DEMO]",
                        "pickup_name": "Mumbai Airport (CSMIA T2)",
                        "drop_name": "Andheri East, Mumbai",
                        "seats_allocated": 1,
                        "status": "completed" if self.aarav_dropped_off else self.booking_status,
                    }
                ],
                "is_demo": True,
            }

        offer_obj = None
        if self.stage_index >= 2:
            offer_obj = {
                "id": "DEMO-OFR-7721",
                "requester_request_id": "DEMO-REQ-1001",
                "offer_type": "peer_request",
                "status": "accepted" if self.stage_index >= 4 else "pending",
                "match_score": m["match_score"],
                "overlap_pct": m["overlap_pct"],
                "detour_km": m["detour_a_km"],
                "estimated_pooled_distance_km": m["pooled_dist"],
                "estimated_pooled_duration_min": m["pooled_dur"],
                "estimated_solo_fare_inr": pax_a_fare["solo_fare"],
                "estimated_pooled_fare_inr": pax_a_fare["pooled_fare"],
                "estimated_savings_inr": pax_a_fare["savings_amount"],
                "estimated_total_fare_inr": fare_summary["total_pooled_fare"],
                "corridor_summary": "Mumbai Airport (T2) -> Andheri East -> Powai, Mumbai",
                "vehicle_summary": {
                    "category": DEMO_VEHICLE_PROFILE["category"],
                    "make_model": DEMO_VEHICLE_PROFILE["make_model"],
                    "wheelchair_accessible": DEMO_VEHICLE_PROFILE["wheelchair_accessible"],
                    "passenger_seat_capacity": DEMO_VEHICLE_PROFILE["passenger_seat_capacity"],
                },
                "stops_preview": [
                    {
                        "sequence_order": s["sequence_order"],
                        "stop_type": s["stop_type"],
                        "location_name": s["location_name"],
                        "latitude": s["latitude"],
                        "longitude": s["longitude"],
                        "estimated_time": s["estimated_time"],
                        "is_requester": s["is_user"],
                    }
                    for s in stops
                ],
                "expires_at": _iso(self.departure_at + timedelta(minutes=20)),
                "accepted_at": _iso(self.updated_at) if self.stage_index >= 4 else None,
                "rejected_at": None,
                "created_at": _iso(self.created_at),
                "updated_at": _iso(self.updated_at),
            }

        return {
            "is_demo": True,
            "demo_banner": "DEMO MODE — Interactive Mumbai Airport Shared Ride Walkthrough (isolated from real accounts, rides, GPS, SMS, and payments)",
            "session_id": self.session_id,
            "stage_index": self.stage_index,
            "stage_key": self.stage_key,
            "in_trip_step": self.in_trip_step,
            "total_stages": len(STAGE_DEFINITIONS),
            "stages": STAGE_DEFINITIONS,
            "current_stage": STAGE_DEFINITIONS[self.stage_index - 1],
            "next_recommended_action": next_action_map[self.stage_index],
            "scenario": {
                "title": "Mumbai Airport Shared Cab Pooling",
                "subtitle": "Two passengers departing Mumbai Airport (CSMIA T2) along an overlapping corridor toward Andheri East and Powai.",
                "passenger_a": {
                    "id": "demo_pax_a",
                    "name": "Demo Passenger (You)",
                    "role": "Passenger A — Primary Demo Rider",
                    "pickup": "Mumbai Airport (CSMIA T2)",
                    "destination": "Powai, Mumbai (Hiranandani / IIT)",
                    "seats": 1,
                    "luggage": "1 Cabin Suitcase",
                    "solo_distance_km": m["solo_a_dist"],
                    "solo_duration_min": m["solo_a_dur"],
                    "solo_fare_inr": pax_a_fare["solo_fare"],
                    "pooled_fare_inr": pax_a_fare["pooled_fare"],
                    "savings_inr": pax_a_fare["savings_amount"],
                    "savings_pct": pax_a_fare["savings_percentage"],
                    "is_demo": True,
                },
                "passenger_b": {
                    "id": "demo_pax_b",
                    "name": "Aarav Mehta",
                    "role": "Passenger B — Co-Rider",
                    "pickup": "Mumbai Airport (CSMIA T2)",
                    "destination": "Andheri East, Mumbai (Chakala / Marol)",
                    "seats": 1,
                    "luggage": "1 Cabin Bag",
                    "solo_distance_km": m["solo_b_dist"],
                    "solo_duration_min": m["solo_b_dur"],
                    "solo_fare_inr": pax_b_fare["solo_fare"],
                    "pooled_fare_inr": pax_b_fare["pooled_fare"],
                    "savings_inr": pax_b_fare["savings_amount"],
                    "savings_pct": pax_b_fare["savings_percentage"],
                    "alighted": self.aarav_dropped_off,
                    "is_demo": True,
                },
                "corridor": {
                    "overlap_pct": m["overlap_pct"],
                    "match_score": m["match_score"],
                    "detour_km": m["detour_a_km"],
                    "bearing_alignment_deg": m["angle_diff"],
                    "total_pooled_distance_km": m["pooled_dist"],
                    "total_pooled_duration_min": m["pooled_dur"],
                },
            },
            "driver": DEMO_DRIVER_PROFILE,
            "vehicle": DEMO_VEHICLE_PROFILE,
            "driver_acceptance_status": self.driver_acceptance_status,
            "accepted_by_driver": accepted_by_driver,
            "pickup_confirmed": self.pickup_confirmed,
            "booking_status": self.booking_status,
            "trip_status": self.trip_status,
            "match_offer": offer_obj,
            "booking": booking_obj,
            "stops": stops if self.stage_index >= 2 else [stops[0], stops[2]],
            "live_location": self.live_location,
            "route_progress": self.route_progress,
            "fare_summary": fare_summary,
            "safety_reports": self.safety_reports,
            "activity_log": self.activity_log[-12:],
            "updated_at": _iso(self.updated_at),
        }


_DEMO_LOCK = threading.Lock()
_DEMO_SESSIONS: "OrderedDict[str, DemoSessionRecord]" = OrderedDict()


def _get_or_create_session(session_id: Optional[str]) -> DemoSessionRecord:
    norm_id = _normalize_session_id(session_id)
    with _DEMO_LOCK:
        rec = _DEMO_SESSIONS.get(norm_id)
        if rec is None:
            rec = DemoSessionRecord(norm_id)
            _DEMO_SESSIONS[norm_id] = rec
            if len(_DEMO_SESSIONS) > MAX_DEMO_SESSIONS:
                _DEMO_SESSIONS.popitem(last=False)
        else:
            _DEMO_SESSIONS.move_to_end(norm_id)
        return rec


def get_demo_journey_state(session_id: Optional[str] = None) -> Dict[str, Any]:
    """Return isolated demo journey state for the caller's demo session."""
    _assert_demo_allowed()
    rec = _get_or_create_session(session_id)
    with _DEMO_LOCK:
        return rec.serialize()


def execute_demo_journey_action(
    action: DemoActionKey,
    *,
    session_id: Optional[str] = None,
    safety_note: Optional[str] = None,
) -> Dict[str, Any]:
    """Advance or reset the caller's isolated demo journey state."""
    _assert_demo_allowed()
    rec = _get_or_create_session(session_id)
    with _DEMO_LOCK:
        rec.apply_action(action, safety_note=safety_note)
        return rec.serialize()
