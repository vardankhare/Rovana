"""
Pydantic v2 Schemas for Phase 3C:
Driver Onboarding, Vehicle Management, Manual Admin Review, and Driver Ride Publishing.
"""

from datetime import datetime, timezone
import re
from typing import List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .schemas_normalized import (
    SharedTripParticipantSummary,
    TripStopPublicResponse,
    TripVehiclePublicResponse,
)

LICENSE_REGEX = re.compile(r"^[A-Za-z0-9][A-Za-z0-9\-\s/]{3,38}[A-Za-z0-9]$")
PLATE_REGEX = re.compile(r"^[A-Za-z0-9][A-Za-z0-9\-\s]{2,38}[A-Za-z0-9]$")


def _ensure_utc_opt(value: Optional[datetime]) -> Optional[datetime]:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def compute_driver_approval_state(status_val: str, verification_status: str) -> str:
    """Derive human-friendly lifecycle state aligned with DB status + verification columns."""
    if status_val == "suspended":
        return "suspended"
    if verification_status == "rejected":
        return "rejected"
    if verification_status in ("pending", "unverified") or status_val == "pending_verification":
        return "pending"
    if verification_status == "verified" and status_val in ("inactive", "offline"):
        return "inactive"
    if verification_status == "verified" and status_val == "active":
        return "approved"
    return "pending"


class FleetApprovalLogResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    entity_type: str
    entity_id: str
    action: str
    previous_status: Optional[str] = None
    new_status: str
    reason: Optional[str] = None
    created_at: datetime


class DriverProfileCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    license_number: str = Field(..., min_length=5, max_length=40)
    license_expiry: Optional[datetime] = None
    experience_years: int = Field(0, ge=0, le=80)
    home_city: str = Field("Mumbai", min_length=2, max_length=80)
    bio: Optional[str] = Field(None, max_length=255)

    @field_validator("license_number")
    @classmethod
    def _validate_license(cls, value: str) -> str:
        cleaned = re.sub(r"\s+", " ", value.strip().upper())
        if not LICENSE_REGEX.match(cleaned):
            raise ValueError(
                "License number must be 5-40 alphanumeric/hyphen characters."
            )
        return cleaned

    @field_validator("license_expiry")
    @classmethod
    def _normalize_expiry(cls, value: Optional[datetime]) -> Optional[datetime]:
        return _ensure_utc_opt(value)

    @field_validator("home_city")
    @classmethod
    def _clean_city(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Home city must be at least 2 characters.")
        return cleaned

    @field_validator("bio")
    @classmethod
    def _clean_bio(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class DriverProfileUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    license_number: Optional[str] = Field(None, min_length=5, max_length=40)
    license_expiry: Optional[datetime] = None
    experience_years: Optional[int] = Field(None, ge=0, le=80)
    home_city: Optional[str] = Field(None, min_length=2, max_length=80)
    bio: Optional[str] = Field(None, max_length=255)
    status: Optional[Literal["active", "inactive", "offline"]] = None
    resubmit_for_review: bool = False

    @field_validator("license_number")
    @classmethod
    def _validate_license(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = re.sub(r"\s+", " ", value.strip().upper())
        if not LICENSE_REGEX.match(cleaned):
            raise ValueError(
                "License number must be 5-40 alphanumeric/hyphen characters."
            )
        return cleaned

    @field_validator("license_expiry")
    @classmethod
    def _normalize_expiry(cls, value: Optional[datetime]) -> Optional[datetime]:
        return _ensure_utc_opt(value)

    @field_validator("home_city")
    @classmethod
    def _clean_city(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Home city must be at least 2 characters.")
        return cleaned

    @field_validator("bio")
    @classmethod
    def _clean_bio(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class DriverPrivateProfileResponse(BaseModel):
    id: str
    license_number: str
    license_expiry: Optional[datetime] = None
    experience_years: int
    home_city: str
    bio: Optional[str] = None
    status: str
    verification_status: str
    approval_state: str
    verified_at: Optional[datetime] = None
    review_notes: Optional[str] = None
    reviewed_at: Optional[datetime] = None
    rating: float
    total_trips: int
    can_publish_rides: bool
    vehicles_count: int = 0
    verified_vehicles_count: int = 0
    created_at: datetime
    updated_at: datetime
    approval_logs: List[FleetApprovalLogResponse] = Field(default_factory=list)


class VehicleCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: Literal["Mini", "Sedan", "SUV", "EV"]
    make_model: str = Field(..., min_length=2, max_length=120)
    plate_number: str = Field(..., min_length=4, max_length=40)
    color: Optional[str] = Field(None, max_length=40)
    fuel_type: str = Field("Petrol", min_length=2, max_length=64)
    total_seat_capacity: int = Field(..., ge=2, le=9)
    passenger_seat_capacity: int = Field(..., ge=1, le=8)
    luggage_capacity: int = Field(2, ge=0, le=10)
    wheelchair_accessible: bool = False

    @field_validator("make_model", "fuel_type")
    @classmethod
    def _clean_text(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Value must contain at least 2 characters.")
        return cleaned

    @field_validator("color")
    @classmethod
    def _clean_color(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None

    @field_validator("plate_number")
    @classmethod
    def _clean_plate(cls, value: str) -> str:
        cleaned = re.sub(r"\s+", " ", value.strip().upper())
        if not PLATE_REGEX.match(cleaned):
            raise ValueError(
                "Plate number must be 4-40 alphanumeric/hyphen characters."
            )
        return cleaned

    @model_validator(mode="after")
    def _validate_capacities(self) -> "VehicleCreate":
        if self.passenger_seat_capacity >= self.total_seat_capacity:
            raise ValueError(
                "Passenger seat capacity must be strictly less than total seat capacity (driver seat excluded)."
            )
        return self


class VehicleUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: Optional[Literal["Mini", "Sedan", "SUV", "EV"]] = None
    make_model: Optional[str] = Field(None, min_length=2, max_length=120)
    plate_number: Optional[str] = Field(None, min_length=4, max_length=40)
    color: Optional[str] = Field(None, max_length=40)
    fuel_type: Optional[str] = Field(None, min_length=2, max_length=64)
    total_seat_capacity: Optional[int] = Field(None, ge=2, le=9)
    passenger_seat_capacity: Optional[int] = Field(None, ge=1, le=8)
    luggage_capacity: Optional[int] = Field(None, ge=0, le=10)
    wheelchair_accessible: Optional[bool] = None
    status: Optional[Literal["active", "maintenance", "inactive", "retired"]] = None

    @field_validator("make_model", "fuel_type")
    @classmethod
    def _clean_text(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Value must contain at least 2 characters.")
        return cleaned

    @field_validator("color")
    @classmethod
    def _clean_color(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None

    @field_validator("plate_number")
    @classmethod
    def _clean_plate(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = re.sub(r"\s+", " ", value.strip().upper())
        if not PLATE_REGEX.match(cleaned):
            raise ValueError(
                "Plate number must be 4-40 alphanumeric/hyphen characters."
            )
        return cleaned


class VehicleOwnerResponse(BaseModel):
    id: str
    driver_id: str
    category: str
    make_model: str
    plate_number: str
    color: Optional[str] = None
    fuel_type: str
    total_seat_capacity: int
    passenger_seat_capacity: int
    luggage_capacity: int
    wheelchair_accessible: bool
    status: str
    verification_status: str
    is_eligible_for_trips: bool
    verified_at: Optional[datetime] = None
    review_notes: Optional[str] = None
    reviewed_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime


class DriverReviewActionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["approve", "reject", "suspend", "reactivate"]
    reason: Optional[str] = Field(None, max_length=255)

    @field_validator("reason")
    @classmethod
    def _clean_reason(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None

    @model_validator(mode="after")
    def _require_reason_for_negative_decision(self) -> "DriverReviewActionRequest":
        if self.decision in ("reject", "suspend") and (
            not self.reason or len(self.reason) < 3
        ):
            raise ValueError(
                "A clear review reason (at least 3 characters) is required when rejecting or suspending."
            )
        return self


class VehicleReviewActionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["approve", "reject"]
    reason: Optional[str] = Field(None, max_length=255)

    @field_validator("reason")
    @classmethod
    def _clean_reason(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None

    @model_validator(mode="after")
    def _require_reason_on_reject(self) -> "VehicleReviewActionRequest":
        if self.decision == "reject" and (not self.reason or len(self.reason) < 3):
            raise ValueError(
                "A rejection reason (at least 3 characters) is required."
            )
        return self


class AdminFleetVehicleBrief(BaseModel):
    id: str
    category: str
    make_model: str
    plate_number: str
    status: str
    verification_status: str
    passenger_seat_capacity: int


class AdminDriverReviewItemResponse(BaseModel):
    id: str
    driver_display_name: str
    home_city: str
    experience_years: int
    license_number: str
    license_expiry: Optional[datetime] = None
    status: str
    verification_status: str
    approval_state: str
    verified_at: Optional[datetime] = None
    review_notes: Optional[str] = None
    reviewed_at: Optional[datetime] = None
    rating: float
    total_trips: int
    vehicles_count: int
    vehicles: List[AdminFleetVehicleBrief] = Field(default_factory=list)
    created_at: datetime
    approval_logs: List[FleetApprovalLogResponse] = Field(default_factory=list)


class AdminVehicleReviewItemResponse(BaseModel):
    id: str
    driver_id: str
    driver_display_name: str
    driver_approval_state: str
    category: str
    make_model: str
    plate_number: str
    color: Optional[str] = None
    fuel_type: str
    total_seat_capacity: int
    passenger_seat_capacity: int
    luggage_capacity: int
    wheelchair_accessible: bool
    status: str
    verification_status: str
    review_notes: Optional[str] = None
    reviewed_at: Optional[datetime] = None
    created_at: datetime
    approval_logs: List[FleetApprovalLogResponse] = Field(default_factory=list)


class DriverTripPublishCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    vehicle_id: str = Field(..., min_length=1, max_length=64)
    origin_location_id: str = Field(..., min_length=1, max_length=64)
    destination_location_id: str = Field(..., min_length=1, max_length=64)
    waypoint_location_ids: List[str] = Field(default_factory=list, max_length=3)
    scheduled_departure_at: datetime
    seat_capacity: int = Field(..., ge=1, le=8)
    luggage_capacity_units: Optional[int] = Field(None, ge=0, le=10)
    accessibility_available: Optional[bool] = None
    driver_notes: Optional[str] = Field(None, max_length=255)

    @field_validator("vehicle_id", "origin_location_id", "destination_location_id")
    @classmethod
    def _clean_ids(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Location and vehicle IDs cannot be empty.")
        return cleaned

    @field_validator("scheduled_departure_at")
    @classmethod
    def _normalize_dep(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)

    @field_validator("waypoint_location_ids")
    @classmethod
    def _clean_waypoints(cls, values: List[str]) -> List[str]:
        cleaned: List[str] = []
        seen = set()
        for v in values:
            item = v.strip()
            if not item:
                continue
            if item.lower() in seen:
                raise ValueError("Intermediate waypoints must be distinct.")
            seen.add(item.lower())
            cleaned.append(item)
        return cleaned

    @field_validator("driver_notes")
    @classmethod
    def _clean_notes(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None

    @model_validator(mode="after")
    def _validate_route(self) -> "DriverTripPublishCreate":
        if self.origin_location_id.lower() == self.destination_location_id.lower():
            raise ValueError("Origin and destination hubs must be distinct.")
        for wp in self.waypoint_location_ids:
            if wp.lower() in (
                self.origin_location_id.lower(),
                self.destination_location_id.lower(),
            ):
                raise ValueError(
                    "Waypoints cannot duplicate origin or destination hubs."
                )
        return self


class DriverTripUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scheduled_departure_at: Optional[datetime] = None
    seat_capacity: Optional[int] = Field(None, ge=1, le=8)
    luggage_capacity_units: Optional[int] = Field(None, ge=0, le=10)
    accessibility_available: Optional[bool] = None
    driver_notes: Optional[str] = Field(None, max_length=255)
    origin_location_id: Optional[str] = Field(None, min_length=1, max_length=64)
    destination_location_id: Optional[str] = Field(None, min_length=1, max_length=64)
    waypoint_location_ids: Optional[List[str]] = Field(None, max_length=3)

    @field_validator("scheduled_departure_at")
    @classmethod
    def _normalize_dep(cls, value: Optional[datetime]) -> Optional[datetime]:
        return _ensure_utc_opt(value)

    @field_validator("driver_notes")
    @classmethod
    def _clean_notes(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class DriverTripCancelRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: Optional[str] = Field("Trip cancelled by driver", max_length=255)

    @field_validator("reason")
    @classmethod
    def _clean_reason(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or "Trip cancelled by driver"


class DriverTripDetailResponse(BaseModel):
    id: str
    vehicle_id: str
    status: str
    origin_location_id: Optional[str] = None
    destination_location_id: Optional[str] = None
    origin_name: Optional[str] = None
    destination_name: Optional[str] = None
    scheduled_departure_at: datetime
    estimated_arrival_at: Optional[datetime] = None
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    cancelled_at: Optional[datetime] = None
    cancellation_reason: Optional[str] = None
    seat_capacity: int
    seats_booked: int
    available_seats: int
    luggage_capacity_units: Optional[int] = None
    accessibility_available: Optional[bool] = None
    driver_notes: Optional[str] = None
    total_distance_km: float
    total_duration_min: int
    total_pooled_fare_inr: int
    vehicle: TripVehiclePublicResponse
    stops: List[TripStopPublicResponse] = Field(default_factory=list)
    passengers: List[SharedTripParticipantSummary] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime
