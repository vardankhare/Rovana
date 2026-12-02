"""
Geographic distance, route detour, and spatial calculations.
Deterministic approximations for urban route planning in the Rovana demo.
"""

import math
from typing import Tuple, List, Dict, Any

EARTH_RADIUS_KM = 6371.0
URBAN_CIRCUITY_FACTOR = 1.28  # Mumbai urban roads are approx 28% longer than straight-line
AVERAGE_CITY_SPEED_KMH = 22.0 # Average city cab speed in Mumbai with traffic

def haversine_distance(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Calculate the great-circle distance between two points in km."""
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    a = (math.sin(dlat / 2) ** 2 +
         math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) *
         math.sin(dlon / 2) ** 2)
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    return EARTH_RADIUS_KM * c

def estimate_road_distance(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Estimated driving distance in km with urban circuity factor."""
    direct = haversine_distance(lat1, lon1, lat2, lon2)
    if direct < 0.1:
        return 0.5
    return round(direct * URBAN_CIRCUITY_FACTOR, 1)

def estimate_travel_time_minutes(distance_km: float) -> int:
    """Estimated travel time in minutes based on urban traffic speed + 3 min buffer."""
    if distance_km <= 0.5:
        return 5
    hours = distance_km / AVERAGE_CITY_SPEED_KMH
    mins = int(round(hours * 60)) + 3
    return max(mins, 6)

def calculate_bearing(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Calculate forward azimuth/bearing in degrees [0, 360)."""
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    delta_lambda = math.radians(lon2 - lon1)

    y = math.sin(delta_lambda) * math.cos(phi2)
    x = math.cos(phi1) * math.sin(phi2) - math.sin(phi1) * math.cos(phi2) * math.cos(delta_lambda)
    bearing = math.degrees(math.atan2(y, x))
    return (bearing + 360) % 360

def angular_difference(deg1: float, deg2: float) -> float:
    """Smallest absolute difference between two angles in degrees [0, 180]."""
    diff = abs(deg1 - deg2) % 360
    return 360 - diff if diff > 180 else diff

def calculate_route_overlap(
    p1_pickup: Tuple[float, float], p1_drop: Tuple[float, float],
    p2_pickup: Tuple[float, float], p2_drop: Tuple[float, float]
) -> float:
    """
    Computes a directional alignment and route corridor overlap score between 0.0 and 1.0.
    1.0 means almost identical corridors and directions.
    0.0 means opposite directions or completely disjoint.
    """
    # 1. Check directional alignment
    bearing1 = calculate_bearing(p1_pickup[0], p1_pickup[1], p1_drop[0], p1_drop[1])
    bearing2 = calculate_bearing(p2_pickup[0], p2_pickup[1], p2_drop[0], p2_drop[1])
    angle_diff = angular_difference(bearing1, bearing2)

    if angle_diff > 90:
        return 0.0  # Divergent or opposite directions

    dir_score = math.cos(math.radians(angle_diff))  # 1.0 for same dir, down to 0 at 90 deg

    # 2. Check pickup proximity
    pickup_dist = estimate_road_distance(p1_pickup[0], p1_pickup[1], p2_pickup[0], p2_pickup[1])
    # 3. Check dropoff proximity
    drop_dist = estimate_road_distance(p1_drop[0], p1_drop[1], p2_drop[0], p2_drop[1])

    # Solo direct distances
    solo1 = estimate_road_distance(p1_pickup[0], p1_pickup[1], p1_drop[0], p1_drop[1])
    solo2 = estimate_road_distance(p2_pickup[0], p2_pickup[1], p2_drop[0], p2_drop[1])
    avg_len = max((solo1 + solo2) / 2.0, 1.0)

    # Detour ratio if visiting both
    # Possible sequence: P1 -> P2 -> D1 -> D2 or P1 -> P2 -> D2 -> D1
    seq1_dist = (
        estimate_road_distance(p1_pickup[0], p1_pickup[1], p2_pickup[0], p2_pickup[1]) +
        estimate_road_distance(p2_pickup[0], p2_pickup[1], p1_drop[0], p1_drop[1]) +
        estimate_road_distance(p1_drop[0], p1_drop[1], p2_drop[0], p2_drop[1])
    )
    seq2_dist = (
        estimate_road_distance(p1_pickup[0], p1_pickup[1], p2_pickup[0], p2_pickup[1]) +
        estimate_road_distance(p2_pickup[0], p2_pickup[1], p2_drop[0], p2_drop[1]) +
        estimate_road_distance(p2_drop[0], p2_drop[1], p1_drop[0], p1_drop[1])
    )
    min_combined = min(seq1_dist, seq2_dist)
    sum_individual = solo1 + solo2

    # Ratio of combined to sum of individual
    # If they share the entire path, min_combined approx avg_len, so ratio ~ 0.55
    # If disjoint, min_combined > sum_individual
    saving_ratio = max(0.0, (sum_individual - min_combined) / sum_individual)

    overlap = (dir_score * 0.4) + (saving_ratio * 0.6)
    return round(min(max(overlap, 0.0), 1.0), 2)
