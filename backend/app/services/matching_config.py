"""
Documented, configurable tolerances and pricing helpers for database-backed matching.
"""

from dataclasses import dataclass
import os


LUGGAGE_UNITS = {
    "none": 0,
    "small": 1,
    "cabin": 1,
    "large": 2,
}


def normalize_luggage_tier(raw_value: str) -> str:
    """Map UI/API luggage labels onto canonical normalized tiers or raise ValueError."""
    if not raw_value or not isinstance(raw_value, str):
        raise ValueError("Luggage tier is required.")
    key = raw_value.strip().lower()
    mapping = {
        "none": "none",
        "no bag": "none",
        "small": "small",
        "backpack only": "small",
        "backpack": "small",
        "small bag": "small",
        "cabin": "cabin",
        "cabin bag": "cabin",
        "cabin bag (1 bag)": "cabin",
        "large": "large",
        "large suitcase": "large",
        "check-in suitcase": "large",
    }
    if key not in mapping:
        raise ValueError(
            "Invalid luggage_tier. Allowed canonical values: 'none', 'small', 'cabin', 'large'."
        )
    return mapping[key]


@dataclass(frozen=True)
class MatchingConfig:
    """Geographic, temporal, capacity, and offer lifecycle tolerances."""

    min_route_overlap: float = float(os.getenv("MATCH_MIN_ROUTE_OVERLAP", "0.28"))
    max_bearing_diff_deg: float = float(os.getenv("MATCH_MAX_BEARING_DIFF_DEG", "75.0"))
    max_pickup_separation_km: float = float(os.getenv("MATCH_MAX_PICKUP_SEPARATION_KM", "12.0"))
    max_dropoff_separation_km: float = float(os.getenv("MATCH_MAX_DROPOFF_SEPARATION_KM", "12.0"))
    time_compatibility_buffer_mins: int = int(os.getenv("MATCH_TIME_BUFFER_MINS", "0"))
    candidate_query_horizon_mins: int = int(os.getenv("MATCH_QUERY_HORIZON_MINS", "180"))
    offer_ttl_minutes: int = int(os.getenv("MATCH_OFFER_TTL_MINUTES", "15"))
    default_unassigned_seat_cap: int = int(os.getenv("MATCH_UNASSIGNED_SEAT_CAP", "4"))
    default_unassigned_luggage_cap: int = int(os.getenv("MATCH_UNASSIGNED_LUGGAGE_CAP", "3"))


DEFAULT_MATCHING_CONFIG = MatchingConfig()
