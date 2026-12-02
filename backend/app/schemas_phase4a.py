"""
Pydantic v2 Schemas for Phase 4A:
Admin Platform Analytics, Trip Management, User Account Oversight,
Booking & Match Offer Oversight, and Vehicle Status Operations.
All responses omit passwords, OTP hashes, tokens, phones, raw emails, and secrets.
"""

from datetime import datetime
from typing import List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .schemas_normalized import TripStopPublicResponse


class StatusCountItem(BaseModel):
    status: str
    count: int


class AdminPlatformAnalyticsResponse(BaseModel):
    """Authoritative counts and normalized financial/seat metrics aggregated from live SQL tables."""

    # Users
    total_users: int
    total_passenger_accounts: int
    total_driver_accounts: int
    total_admin_accounts: int
    active_users: int
    suspended_users: int

    # Drivers
    total_driver_profiles: int
    approved_drivers: int
    pending_driver_approvals: int
    rejected_drivers: int
    suspended_drivers: int
    rejected_or_suspended_drivers: int

    # Vehicles
    total_vehicles: int
    approved_vehicles: int
    pending_vehicle_verifications: int
    rejected_vehicles: int
    active_vehicles: int

    # Trips
    total_published_trips: int
    upcoming_trips: int
    active_trips: int
    completed_trips: int
    cancelled_trips: int

    # Bookings & Ride Requests
    total_bookings: int
    confirmed_bookings: int
    boarded_bookings: int
    completed_bookings: int
    cancelled_bookings: int
    total_ride_requests: int
    active_ride_requests: int
    matched_ride_requests: int

    # Match Offers
    total_match_offers: int
    pending_match_offers: int
    accepted_match_offers: int
    expired_match_offers: int

    # Normalized Capacity & Economics
    total_seats_capacity: int
    total_seats_booked: int
    occupancy_rate_pct: float
    total_pooled_fare_inr: int
    total_passenger_savings_inr: int

    trips_by_status: List[StatusCountItem] = Field(default_factory=list)
    bookings_by_status: List[StatusCountItem] = Field(default_factory=list)
    generated_at: datetime


class AdminDriverSummaryBrief(BaseModel):
    id: str
    display_name: str
    status: str
    verification_status: str
    approval_state: str
    rating: float


class AdminVehicleSummaryBrief(BaseModel):
    id: str
    category: str
    make_model: str
    status: str
    verification_status: str
    passenger_seat_capacity: int
    luggage_capacity: int
    wheelchair_accessible: bool


class AdminBookingsCountsBrief(BaseModel):
    total_count: int
    active_count: int
    confirmed_count: int
    boarded_count: int
    completed_count: int
    cancelled_count: int


class AdminTripBookingOversightItem(BaseModel):
    id: str
    passenger_label: str
    status: str
    seats_allocated: int
    solo_fare_inr: int
    pooled_fare_inr: int
    savings_amount_inr: int
    pickup_name: Optional[str] = None
    drop_name: Optional[str] = None
    cancellation_reason: Optional[str] = None
    cancelled_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    created_at: datetime


class AdminTripSummaryResponse(BaseModel):
    id: str
    status: str
    scheduled_departure_at: datetime
    estimated_arrival_at: Optional[datetime] = None
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    cancelled_at: Optional[datetime] = None
    cancellation_reason: Optional[str] = None
    origin_name: Optional[str] = None
    destination_name: Optional[str] = None
    is_driver_published: bool
    seat_capacity: int
    seats_booked: int
    available_seats: int
    occupancy_pct: float
    total_distance_km: float
    total_duration_min: int
    total_pooled_fare_inr: int
    driver_summary: AdminDriverSummaryBrief
    vehicle_summary: AdminVehicleSummaryBrief
    bookings_summary: AdminBookingsCountsBrief
    created_at: datetime
    updated_at: datetime


class AdminTripDetailResponse(AdminTripSummaryResponse):
    driver_notes: Optional[str] = None
    stops: List[TripStopPublicResponse] = Field(default_factory=list)
    bookings: List[AdminTripBookingOversightItem] = Field(default_factory=list)


class PaginatedAdminTripsResponse(BaseModel):
    items: List[AdminTripSummaryResponse]
    total: int
    limit: int
    offset: int


class AdminTripCancelRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(..., min_length=3, max_length=255)

    @field_validator("reason")
    @classmethod
    def _clean_reason(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 3:
            raise ValueError("Cancellation reason must contain at least 3 characters.")
        return cleaned


class AdminUserDriverSummary(BaseModel):
    id: str
    status: str
    verification_status: str
    approval_state: str
    rating: float
    total_trips: int
    vehicles_count: int


class AdminUserItemResponse(BaseModel):
    id: str
    full_name: str
    email_masked: str
    role: str
    is_verified: bool
    is_active: bool
    account_status: str
    suspended_at: Optional[datetime] = None
    suspension_reason: Optional[str] = None
    created_at: Optional[datetime] = None
    ride_requests_count: int = 0
    bookings_count: int = 0
    driver_profile: Optional[AdminUserDriverSummary] = None


class PaginatedAdminUsersResponse(BaseModel):
    items: List[AdminUserItemResponse]
    total: int
    limit: int
    offset: int


class AdminUserSuspendRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(..., min_length=3, max_length=255)

    @field_validator("reason")
    @classmethod
    def _clean_reason(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 3:
            raise ValueError("Suspension reason must contain at least 3 characters.")
        return cleaned


class AdminUserReactivateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    note: Optional[str] = Field(None, max_length=255)

    @field_validator("note")
    @classmethod
    def _clean_note(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class AdminBookingOversightResponse(BaseModel):
    id: str
    trip_id: str
    trip_status: str
    trip_scheduled_departure_at: datetime
    origin_name: Optional[str] = None
    destination_name: Optional[str] = None
    passenger_label: str
    ride_request_id: Optional[str] = None
    match_offer_id: Optional[str] = None
    status: str
    seats_allocated: int
    trip_seats_booked: int
    trip_seat_capacity: int
    solo_fare_inr: int
    pooled_fare_inr: int
    savings_amount_inr: int
    savings_pct: float
    pickup_name: Optional[str] = None
    drop_name: Optional[str] = None
    cancellation_reason: Optional[str] = None
    cancelled_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime


class PaginatedAdminBookingsResponse(BaseModel):
    items: List[AdminBookingOversightResponse]
    total: int
    limit: int
    offset: int


class AdminMatchOfferOversightResponse(BaseModel):
    id: str
    requester_request_id: str
    candidate_request_id: Optional[str] = None
    target_trip_id: Optional[str] = None
    offer_type: str
    status: str
    effective_status: str
    corridor_summary: Optional[str] = None
    requester_label: str
    match_score: int
    overlap_pct: float
    detour_km: float
    estimated_solo_fare_inr: int
    estimated_pooled_fare_inr: int
    expires_at: datetime
    accepted_at: Optional[datetime] = None
    rejected_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime


class PaginatedAdminMatchOffersResponse(BaseModel):
    items: List[AdminMatchOfferOversightResponse]
    total: int
    limit: int
    offset: int


class AdminVehicleStatusRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["active", "maintenance", "inactive", "retired"]
    reason: str = Field(..., min_length=3, max_length=255)

    @field_validator("reason")
    @classmethod
    def _clean_reason(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 3:
            raise ValueError("Reason must contain at least 3 characters.")
        return cleaned
