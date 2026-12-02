"""
Pydantic v2 Schemas for Normalized Ride Requests and Persistent Match Offers (Phase 2C).
Excludes private PII (emails, phones, cross-user IDs, driver license numbers) from responses.
"""

from datetime import datetime, timezone
from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


class NormalizedRideRequestCreate(BaseModel):
    """Input payload for creating a normalized user ride request."""

    pickup_location_id: str = Field(..., min_length=1, max_length=64)
    drop_location_id: str = Field(..., min_length=1, max_length=64)
    departure_at: datetime = Field(..., description="Timezone-aware UTC/ISO departure datetime")
    time_window_mins: int = Field(20, ge=5, le=180)
    seat_count: int = Field(1, ge=1, le=6)
    max_detour_km: float = Field(4.0, ge=0.5, le=25.0)
    luggage_tier: str = Field("cabin", description="'none', 'small', 'cabin', or 'large'")
    accessibility_needed: bool = False

    @field_validator("pickup_location_id", "drop_location_id")
    @classmethod
    def _strip_loc_ids(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Location identifier cannot be empty.")
        return cleaned

    @field_validator("departure_at")
    @classmethod
    def _normalize_departure_utc(cls, value: datetime) -> datetime:
        return _ensure_utc(value)

    @model_validator(mode="after")
    def _validate_distinct_locations(self) -> "NormalizedRideRequestCreate":
        if self.pickup_location_id.lower() == self.drop_location_id.lower():
            raise ValueError("Pickup and drop-off locations must be distinct.")
        return self


class LocationSummaryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    code: Optional[str] = None
    name: str
    category: str
    latitude: float
    longitude: float
    address: Optional[str] = None
    city: str


class NormalizedRideRequestResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    pickup_location_id: str
    drop_location_id: str
    pickup_location: Optional[LocationSummaryResponse] = None
    drop_location: Optional[LocationSummaryResponse] = None
    departure_at: datetime
    time_window_mins: int
    seat_count: int
    max_detour_km: float
    luggage_tier: str
    accessibility_needed: bool
    status: str
    created_at: datetime
    updated_at: datetime


class MatchOfferRunRequest(BaseModel):
    """Trigger matching for an existing normalized ride request owned by the caller."""

    request_id: str = Field(..., min_length=1, max_length=64)
    max_results: int = Field(5, ge=1, le=20)

    @field_validator("request_id")
    @classmethod
    def _clean_request_id(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("request_id cannot be empty.")
        return cleaned


class PublicStopPreview(BaseModel):
    sequence_order: int
    stop_type: str
    location_name: str
    latitude: float
    longitude: float
    estimated_time: Optional[str] = None
    is_requester: bool = False


class PublicVehicleSummary(BaseModel):
    category: str
    make_model: str
    wheelchair_accessible: bool
    passenger_seat_capacity: int


class MatchOfferResponse(BaseModel):
    """Public-safe response for persisted match offers (no cross-user PII or internal user IDs)."""

    id: str
    requester_request_id: str
    offer_type: str  # 'peer_request' | 'shared_trip'
    status: str
    match_score: int
    overlap_pct: float
    detour_km: float
    estimated_pooled_distance_km: float
    estimated_pooled_duration_min: int
    estimated_solo_fare_inr: int
    estimated_pooled_fare_inr: int
    estimated_savings_inr: int
    estimated_total_fare_inr: int
    corridor_summary: Optional[str] = None
    vehicle_summary: Optional[PublicVehicleSummary] = None
    stops_preview: List[PublicStopPreview] = Field(default_factory=list)
    expires_at: datetime
    accepted_at: Optional[datetime] = None
    rejected_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime


class MatchOfferRunResponse(BaseModel):
    request_id: str
    offers_count: int
    expired_stale_count: int
    offers: List[MatchOfferResponse]


class MatchOfferInvalidateRequest(BaseModel):
    reason: Optional[str] = Field(None, max_length=200)


class TripVehiclePublicResponse(BaseModel):
    """Privacy-safe vehicle details (omits license plate number)."""

    category: str
    make_model: str
    color: Optional[str] = None
    fuel_type: str
    passenger_seat_capacity: int
    luggage_capacity: int
    wheelchair_accessible: bool


class TripDriverPublicResponse(BaseModel):
    """Privacy-safe driver details (omits driver user_id, phone, email, and license number)."""

    display_name: str
    rating: float
    total_trips: int


class TripStopPublicResponse(BaseModel):
    id: str
    sequence_order: int
    stop_type: str
    location_name: str
    latitude: float
    longitude: float
    estimated_arrival_at: Optional[datetime] = None
    actual_arrival_at: Optional[datetime] = None
    status: str
    is_own_stop: bool = False


class SharedTripSummaryResponse(BaseModel):
    id: str
    status: str
    scheduled_departure_at: datetime
    estimated_arrival_at: Optional[datetime] = None
    seat_capacity: int
    seats_booked: int
    available_seats: int
    total_distance_km: float
    total_duration_min: int
    total_pooled_fare_inr: int
    origin_name: Optional[str] = None
    destination_name: Optional[str] = None
    vehicle: TripVehiclePublicResponse
    driver: TripDriverPublicResponse


class SharedTripParticipantSummary(BaseModel):
    """Anonymized participant seat allocation without cross-user PII or user IDs."""

    label: str
    seats_allocated: int
    status: str
    pickup_name: Optional[str] = None
    drop_name: Optional[str] = None
    is_self: bool = False


class BookingDetailResponse(BaseModel):
    """Normalized booking details scoped safely to the authorized user."""

    id: str
    trip_id: str
    ride_request_id: Optional[str] = None
    match_offer_id: Optional[str] = None
    status: str
    seats_allocated: int
    solo_fare_inr: int
    pooled_fare_inr: int
    savings_amount_inr: int
    savings_pct: float
    cancellation_reason: Optional[str] = None
    cancelled_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime
    trip: SharedTripSummaryResponse
    stops: List[TripStopPublicResponse] = Field(default_factory=list)


class BookingCancelRequest(BaseModel):
    reason: Optional[str] = Field("Change of travel plans", max_length=255)

    @field_validator("reason")
    @classmethod
    def _clean_reason(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or "Change of travel plans"


class TripAbortRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(..., min_length=3, max_length=255)
    mark_vehicle_maintenance: bool = Field(
        False,
        description="Set true when aborting due to vehicle breakdown/mechanical failure to place the vehicle in maintenance.",
    )

    @field_validator("reason")
    @classmethod
    def _clean_abort_reason(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 3:
            raise ValueError("Abort reason must contain at least 3 characters.")
        return cleaned


class SharedTripDetailResponse(BaseModel):
    """Full privacy-safe shared trip view for authorized participants, assigned driver, or admin."""

    id: str
    status: str
    scheduled_departure_at: datetime
    estimated_arrival_at: Optional[datetime] = None
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    cancelled_at: Optional[datetime] = None
    cancellation_reason: Optional[str] = None
    seat_capacity: int
    seats_booked: int
    available_seats: int
    total_distance_km: float
    total_duration_min: int
    total_pooled_fare_inr: int
    origin_name: Optional[str] = None
    destination_name: Optional[str] = None
    vehicle: TripVehiclePublicResponse
    driver: TripDriverPublicResponse
    stops: List[TripStopPublicResponse] = Field(default_factory=list)
    passengers: List[SharedTripParticipantSummary] = Field(default_factory=list)


class TripSafetyReportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    incident_type: Literal[
        "sos_emergency",
        "medical",
        "vehicle_breakdown",
        "safety_concern",
        "route_deviation",
    ] = "sos_emergency"
    severity: Literal["high", "critical"] = "high"
    description: str = Field(..., min_length=5, max_length=500)
    latitude: Optional[float] = Field(None, ge=-90.0, le=90.0)
    longitude: Optional[float] = Field(None, ge=-180.0, le=180.0)

    @field_validator("description")
    @classmethod
    def _clean_desc(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 5:
            raise ValueError("Incident description must contain at least 5 characters.")
        return cleaned


class TripSafetyIncidentResponse(BaseModel):
    id: str
    trip_id: str
    reporter_role: str
    reporter_label: str
    incident_type: str
    severity: str
    description: str
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    status: str
    admins_notified_count: int = 0
    acknowledged_at: Optional[datetime] = None
    resolution_notes: Optional[str] = None
    resolved_at: Optional[datetime] = None
    created_at: datetime
    notice: str = (
        "Safety incident recorded and available administrators notified. "
        "Does not contact police or external emergency services—call local emergency services if in immediate danger."
    )


class AdminSafetyIncidentAckRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["acknowledged", "resolved"] = "acknowledged"
    resolution_notes: Optional[str] = Field(None, max_length=255)

    @field_validator("resolution_notes")
    @classmethod
    def _clean_notes(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None
