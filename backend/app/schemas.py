"""
Pydantic Schemas for Request Validation and Responses in Rovana API.
"""

from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field, field_validator
from datetime import datetime

class LocationResponse(BaseModel):
    id: str
    name: str
    category: str
    lat: float
    lng: float
    address: str
    popular: bool = False

class TripRequestCreate(BaseModel):
    pickup_location_id: str = Field(..., description="Pickup location ID or name")
    drop_location_id: str = Field(..., description="Drop-off destination ID or name")
    pickup_time: str = Field("09:30", description="Desired pickup time in HH:MM format")
    time_window_mins: int = Field(20, ge=5, le=60, description="Acceptable time window in minutes (5-60)")
    passengers: int = Field(1, ge=1, le=4, description="Number of passengers (1-4)")
    max_detour_km: float = Field(4.0, ge=0.5, le=10.0, description="Max acceptable detour in km (0.5 - 10.0)")
    luggage: str = Field("Cabin Bag", description="Luggage volume preference")
    accessibility_needed: bool = Field(False, description="Special physical assistance / wheelchair accessible vehicle")

    @field_validator("drop_location_id")
    @classmethod
    def validate_different_locations(cls, v, values):
        # We can also check in handler or validator
        return v

class TripRequestResponse(BaseModel):
    id: str
    passenger_name: str
    pickup_location_id: str
    pickup_name: str
    drop_location_id: str
    drop_name: str
    pickup_time: str
    time_window_mins: int
    passengers: int
    max_detour_km: float
    luggage: str
    accessibility_needed: bool
    status: str
    created_at: datetime

    class Config:
        from_attributes = True

class MatchRunRequest(BaseModel):
    request_id: Optional[str] = None
    custom_request: Optional[TripRequestCreate] = None

class MatchAcceptRequest(BaseModel):
    match_id: str
    request_id: str

class MatchRejectRequest(BaseModel):
    match_id: str
    request_id: str
    reason: Optional[str] = "Prefer different time or driver"

class TripCancelRequest(BaseModel):
    reason: Optional[str] = "Change of travel plans"

class TripResponse(BaseModel):
    id: str
    request_id: str
    match_id: str
    status: str # upcoming, completed, cancelled
    cab_category: str
    vehicle_model: str
    vehicle_plate: str
    driver_name: str
    driver_avatar: Optional[str]
    driver_rating: float
    pickup_name: str
    drop_name: str
    pickup_time: str
    dropoff_time: str
    duration_min: int
    distance_km: float
    user_solo_fare: int
    user_pooled_fare: int
    user_savings_amount: int
    user_savings_pct: float
    total_pooled_fare: int
    passengers_count: int
    stops_json: Optional[List[Dict[str, Any]]] = None
    co_passengers_json: Optional[List[Dict[str, Any]]] = None
    cancellation_reason: Optional[str] = None
    created_at: datetime

    class Config:
        from_attributes = True

class AnalyticsSummaryResponse(BaseModel):
    is_simulated_data: bool = True
    total_requests: int
    matched_groups_formed: int
    match_success_rate_pct: float
    total_passenger_savings_inr: int
    average_fare_reduction_pct: float
    average_detour_km: float
    average_waiting_time_mins: float
    total_vehicle_distance_reduced_km: float
    algorithm_execution_time_ms: float
    baseline_vs_pooled_emissions_kg_co2: Dict[str, float]
    requests_by_time_window: List[Dict[str, Any]]
    success_rate_by_group_size: List[Dict[str, Any]]
    savings_distribution: List[Dict[str, Any]]
    comparison_metrics: List[Dict[str, Any]]
