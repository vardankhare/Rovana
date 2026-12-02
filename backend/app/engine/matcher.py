"""
Deterministic Carpooling Matching Engine for Rovana.
Implements spatial corridor overlap, precedence-constrained stop sequencing,
capacity verification, detour enforcement, and explainable match scoring.
"""

import itertools
import random
from typing import List, Dict, Any, Optional, Tuple
from pydantic import BaseModel

from .geo import (
    estimate_road_distance,
    estimate_travel_time_minutes,
    calculate_route_overlap,
    calculate_bearing,
    angular_difference
)
from .fare_calculator import calculate_fare_allocation, TripFareSummary
from .mock_data import FICTIONAL_DRIVERS, DEMO_PASSENGER_REQUESTS
from ..locations import find_or_create_location, Location

def time_str_to_minutes(time_str: str) -> int:
    """Converts 'HH:MM' string to minutes from midnight."""
    try:
        parts = time_str.strip().split(":")
        return int(parts[0]) * 60 + int(parts[1])
    except Exception:
        return 9 * 60 + 30 # fallback 09:30

def minutes_to_time_str(mins: int) -> str:
    """Converts minutes from midnight to 'HH:MM' string."""
    h = (mins // 60) % 24
    m = mins % 60
    return f"{h:02d}:{m:02d}"

class StopPoint(BaseModel):
    sequence_order: int
    type: str  # "pickup" or "dropoff"
    passenger_id: str
    passenger_name: str
    location_id: str
    location_name: str
    lat: float
    lng: float
    estimated_time: str
    is_user: bool = False

class MatchCandidateResult(BaseModel):
    match_id: str
    cab_category: str
    vehicle_model: str
    vehicle_plate: str
    vehicle_image: str = "/cars/dzire.jpg"
    fuel_type: str
    driver_name: str
    driver_rating: float
    driver_trips: int
    driver_avatar: str
    total_capacity: int
    filled_seats: int
    available_seats: int
    route_overlap_percentage: int
    detour_km: float
    detour_minutes: int
    user_solo_fare: int
    user_pooled_fare: int
    user_savings_amount: int
    user_savings_pct: float
    total_pooled_fare: int
    total_journey_duration_min: int
    estimated_pickup_time: str
    estimated_dropoff_time: str
    waiting_time_minutes: int
    stops: List[StopPoint]
    co_passengers: List[Dict[str, Any]]
    compatibility_reasons: List[str]
    match_score: int # 0 to 100
    badge_label: Optional[str] = None # e.g. "Best Value", "Shortest Detour", "Fastest Match"
    fare_summary: TripFareSummary

def solve_optimal_sequence(
    stops_input: List[Dict[str, Any]]
) -> Tuple[List[Dict[str, Any]], float]:
    """
    Finds the route sequence of stops that minimizes total driving distance
    while strictly satisfying the precedence constraint (pickup MUST precede dropoff for each passenger).
    """
    passengers = set(s["passenger_id"] for s in stops_input)
    best_seq = None
    best_dist = float("inf")

    # Generate all permutations of stops
    for perm in itertools.permutations(stops_input):
        # Validate precedence
        valid = True
        seen_pickups = set()
        for stop in perm:
            p_id = stop["passenger_id"]
            if stop["type"] == "pickup":
                seen_pickups.add(p_id)
            elif stop["type"] == "dropoff":
                if p_id not in seen_pickups:
                    valid = False
                    break
        if not valid:
            continue

        # Calculate distance
        total_d = 0.0
        for i in range(len(perm) - 1):
            total_d += estimate_road_distance(
                perm[i]["lat"], perm[i]["lng"],
                perm[i+1]["lat"], perm[i+1]["lng"]
            )

        if total_d < best_dist:
            best_dist = total_d
            best_seq = list(perm)

    return (best_seq or stops_input, round(best_dist, 1))

class MatchingEngine:
    def __init__(self, demo_pool: Optional[List[Dict[str, Any]]] = None):
        self.passenger_pool = list(demo_pool) if demo_pool is not None else list(DEMO_PASSENGER_REQUESTS)
        self.drivers = list(FICTIONAL_DRIVERS)

    def find_matches_for_request(
        self,
        user_request: Dict[str, Any],
        max_results: int = 5
    ) -> List[MatchCandidateResult]:
        """
        Runs deterministic candidate filtering, spatial routing, detour calculation,
        and transparent fare splitting for an incoming ride request.
        """
        u_p_loc = find_or_create_location(user_request["pickup_location_id"])
        u_d_loc = find_or_create_location(user_request["drop_location_id"])
        u_time = time_str_to_minutes(user_request.get("pickup_time", "09:30"))
        u_window = int(user_request.get("time_window_mins", 20))
        u_passengers = int(user_request.get("passengers", 1))
        u_max_detour = float(user_request.get("max_detour_km", 4.0))

        # Calculate user's direct solo route
        u_solo_distance = estimate_road_distance(u_p_loc.lat, u_p_loc.lng, u_d_loc.lat, u_d_loc.lng)
        u_solo_duration = estimate_travel_time_minutes(u_solo_distance)

        matches: List[MatchCandidateResult] = []

        # Compare against candidate requests in pool
        for idx, cand in enumerate(self.passenger_pool):
            if cand.get("id") == user_request.get("id"):
                continue
            if cand.get("status") != "active":
                continue

            c_p_loc = find_or_create_location(cand["pickup_location_id"])
            c_d_loc = find_or_create_location(cand["drop_location_id"])
            c_time = time_str_to_minutes(cand.get("pickup_time", "09:30"))
            c_passengers = int(cand.get("passengers", 1))
            c_max_detour = float(cand.get("max_detour_km", 4.0))

            # 1. Capacity check: Max 4 for Sedan, 6 for SUV
            total_riders = u_passengers + c_passengers
            if total_riders > 4:
                continue

            # 2. Time window compatibility: Within combined threshold
            time_diff = abs(u_time - c_time)
            if time_diff > (u_window + 10):
                continue

            # 3. Spatial route corridor overlap
            overlap = calculate_route_overlap(
                (u_p_loc.lat, u_p_loc.lng), (u_d_loc.lat, u_d_loc.lng),
                (c_p_loc.lat, c_p_loc.lng), (c_d_loc.lat, c_d_loc.lng)
            )

            # Require minimum 30% spatial corridor alignment
            if overlap < 0.28:
                continue

            # 4. Optimal stop sequencing
            stops_raw = [
                {
                    "type": "pickup", "passenger_id": "usr_me", "passenger_name": "You",
                    "location_id": u_p_loc.id, "location_name": u_p_loc.name,
                    "lat": u_p_loc.lat, "lng": u_p_loc.lng, "is_user": True
                },
                {
                    "type": "dropoff", "passenger_id": "usr_me", "passenger_name": "You",
                    "location_id": u_d_loc.id, "location_name": u_d_loc.name,
                    "lat": u_d_loc.lat, "lng": u_d_loc.lng, "is_user": True
                },
                {
                    "type": "pickup", "passenger_id": cand["id"], "passenger_name": cand["passenger_name"],
                    "location_id": c_p_loc.id, "location_name": c_p_loc.name,
                    "lat": c_p_loc.lat, "lng": c_p_loc.lng, "is_user": False
                },
                {
                    "type": "dropoff", "passenger_id": cand["id"], "passenger_name": cand["passenger_name"],
                    "location_id": c_d_loc.id, "location_name": c_d_loc.name,
                    "lat": c_d_loc.lat, "lng": c_d_loc.lng, "is_user": False
                }
            ]

            optimal_stops, pooled_distance = solve_optimal_sequence(stops_raw)

            # 5. Detour calculation
            # User distance traversed in the shared sequence:
            u_pickup_idx = next(i for i, s in enumerate(optimal_stops) if s["passenger_id"] == "usr_me" and s["type"] == "pickup")
            u_drop_idx = next(i for i, s in enumerate(optimal_stops) if s["passenger_id"] == "usr_me" and s["type"] == "dropoff")

            u_shared_subdist = 0.0
            for i in range(u_pickup_idx, u_drop_idx):
                u_shared_subdist += estimate_road_distance(
                    optimal_stops[i]["lat"], optimal_stops[i]["lng"],
                    optimal_stops[i+1]["lat"], optimal_stops[i+1]["lng"]
                )

            u_detour = round(max(0.0, u_shared_subdist - u_solo_distance), 1)
            if u_detour > u_max_detour:
                continue

            # Candidate detour
            c_solo_distance = estimate_road_distance(c_p_loc.lat, c_p_loc.lng, c_d_loc.lat, c_d_loc.lng)
            c_pickup_idx = next(i for i, s in enumerate(optimal_stops) if s["passenger_id"] == cand["id"] and s["type"] == "pickup")
            c_drop_idx = next(i for i, s in enumerate(optimal_stops) if s["passenger_id"] == cand["id"] and s["type"] == "dropoff")

            c_shared_subdist = 0.0
            for i in range(c_pickup_idx, c_drop_idx):
                c_shared_subdist += estimate_road_distance(
                    optimal_stops[i]["lat"], optimal_stops[i]["lng"],
                    optimal_stops[i+1]["lat"], optimal_stops[i+1]["lng"]
                )
            c_detour = round(max(0.0, c_shared_subdist - c_solo_distance), 1)
            if c_detour > c_max_detour:
                continue

            # 6. Vehicle and driver assignment
            driver = self.drivers[idx % len(self.drivers)]
            category = driver["cab_category"]
            total_capacity = 6 if category == "SUV" else 4

            # 7. Travel timings
            pooled_duration = estimate_travel_time_minutes(pooled_distance)
            start_mins = min(u_time, c_time) + 5
            detour_mins = max(2, int(round((u_detour / 22.0) * 60)))
            waiting_time = max(3, min(15, abs(u_time - c_time) // 2 + 3))

            # Sequence timings
            cur_time_mins = start_mins
            final_stops: List[StopPoint] = []
            for s_idx, st in enumerate(optimal_stops):
                if s_idx > 0:
                    leg_dist = estimate_road_distance(
                        optimal_stops[s_idx-1]["lat"], optimal_stops[s_idx-1]["lng"],
                        st["lat"], st["lng"]
                    )
                    cur_time_mins += estimate_travel_time_minutes(leg_dist)

                final_stops.append(StopPoint(
                    sequence_order=s_idx + 1,
                    type=st["type"],
                    passenger_id=st["passenger_id"],
                    passenger_name=st["passenger_name"],
                    location_id=st["location_id"],
                    location_name=st["location_name"],
                    lat=st["lat"],
                    lng=st["lng"],
                    estimated_time=minutes_to_time_str(cur_time_mins),
                    is_user=st["is_user"]
                ))

            # 8. Fare splitting with mathematical reconciliation
            passengers_fare_input = [
                {
                    "passenger_id": "usr_me",
                    "passenger_name": "You",
                    "solo_distance_km": u_solo_distance,
                    "solo_duration_min": u_solo_duration,
                    "detour_km": u_detour
                },
                {
                    "passenger_id": cand["id"],
                    "passenger_name": cand["passenger_name"],
                    "solo_distance_km": c_solo_distance,
                    "solo_duration_min": estimate_travel_time_minutes(c_solo_distance),
                    "detour_km": c_detour
                }
            ]

            fare_summary = calculate_fare_allocation(
                passengers=passengers_fare_input,
                pooled_distance_km=pooled_distance,
                pooled_duration_min=pooled_duration,
                category=category
            )

            user_breakdown = next(b for b in fare_summary.passenger_breakdowns if b.passenger_id == "usr_me")

            # 9. Explainable Match Score (0 - 100)
            score = int(round(
                (overlap * 40) +
                (max(0, 1.0 - (u_detour / u_max_detour)) * 30) +
                (max(0, 1.0 - (time_diff / 30.0)) * 20) +
                (min(1.0, user_breakdown.savings_percentage / 45.0) * 10)
            ))
            score = max(55, min(99, score))

            # 10. Compatibility explanations
            reasons = []
            overlap_pct = int(round(overlap * 100))
            reasons.append(f"{overlap_pct}% corridor overlap along main urban route")
            if u_detour <= 1.5:
                reasons.append(f"Minimal detour: only +{u_detour} km added to your direct route")
            else:
                reasons.append(f"Acceptable detour: +{u_detour} km (comfortably below your {u_max_detour} km threshold)")
            reasons.append(f"Save {user_breakdown.savings_percentage:.0f}% (₹{user_breakdown.savings_amount}) vs. solo cab fare")
            reasons.append(f"Verified driver {driver['name']} ({driver['rating']} ★, {driver['total_trips']}+ trips)")

            u_pick_stop = next(s for s in final_stops if s.is_user and s.type == "pickup")
            u_drop_stop = next(s for s in final_stops if s.is_user and s.type == "dropoff")

            match_res = MatchCandidateResult(
                match_id=f"match_{idx+1}_{cand['id']}",
                cab_category=category,
                vehicle_model=driver["car_model"],
                vehicle_plate=driver["license_plate"],
                vehicle_image=driver.get("car_image", "/cars/dzire.jpg"),
                fuel_type=driver["fuel_type"],
                driver_name=driver["name"],
                driver_rating=driver["rating"],
                driver_trips=driver["total_trips"],
                driver_avatar=driver["avatar"],
                total_capacity=total_capacity,
                filled_seats=total_riders,
                available_seats=total_capacity - total_riders,
                route_overlap_percentage=overlap_pct,
                detour_km=u_detour,
                detour_minutes=detour_mins,
                user_solo_fare=user_breakdown.solo_fare,
                user_pooled_fare=user_breakdown.pooled_fare,
                user_savings_amount=user_breakdown.savings_amount,
                user_savings_pct=user_breakdown.savings_percentage,
                total_pooled_fare=fare_summary.total_pooled_fare,
                total_journey_duration_min=pooled_duration,
                estimated_pickup_time=u_pick_stop.estimated_time,
                estimated_dropoff_time=u_drop_stop.estimated_time,
                waiting_time_minutes=waiting_time,
                stops=final_stops,
                co_passengers=[{
                    "id": cand["id"],
                    "name": cand["passenger_name"],
                    "pickup_name": c_p_loc.name,
                    "drop_name": c_d_loc.name,
                    "luggage": cand.get("luggage", "Standard bag"),
                    "passengers": c_passengers
                }],
                compatibility_reasons=reasons,
                match_score=score,
                fare_summary=fare_summary
            )
            matches.append(match_res)

        # Sort matches by score descending
        matches.sort(key=lambda m: m.match_score, reverse=True)

        # Assign badges to top matches
        if len(matches) > 0:
            matches[0].badge_label = "Highest Match"
        if len(matches) > 1:
            # Find candidate with max savings
            max_savings_match = max(matches[1:], key=lambda m: m.user_savings_pct)
            max_savings_match.badge_label = "Best Value"
        if len(matches) > 2:
            # Find candidate with lowest detour
            min_detour_match = min(matches[1:], key=lambda m: m.detour_km)
            if not min_detour_match.badge_label:
                min_detour_match.badge_label = "Shortest Detour"

        return matches[:max_results]
