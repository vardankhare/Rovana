"""
Pydantic v2 Schemas for Phase 5A: Live GPS Tracking Infrastructure & Tracking Lifecycle.
Enforces strict finite coordinate bounds, speed/accuracy/heading sanity, and extra='forbid'.
"""

import math
from datetime import datetime, timezone
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .services.tracking_diagnostics import safe_record_tracking_event, tracking_diagnostics


TrackingSessionStatus = Literal["not_started", "active", "paused", "stopped"]
TrackingFreshnessStatus = Literal[
    "live", "stale", "awaiting_signal", "paused", "inactive"
]
RouteDeviationStatus = Literal[
    "on_route",
    "uncertain_signal",
    "potential_deviation",
    "deviated",
    "recovered",
]
RouteSignalQuality = Literal["good", "fair", "low"]


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


class LocationUpdateRequest(BaseModel):
    """Driver live GPS location update payload (strictly forbids client driver_id/trip_id)."""

    model_config = ConfigDict(extra="forbid")

    latitude: float
    longitude: float
    recorded_at: datetime
    accuracy_m: Optional[float] = None
    heading_deg: Optional[float] = None
    speed_mps: Optional[float] = None

    @field_validator("latitude")
    @classmethod
    def validate_latitude(cls, v: float) -> float:
        if not math.isfinite(v) or v < -90.0 or v > 90.0:
            safe_record_tracking_event(
                event_name="tracking_location_rejected",
                category="ingestion",
                severity="warning",
                reason_code="invalid_coordinates",
                participant_role="driver",
                detail_summary="Latitude outside [-90, 90] or non-finite.",
            )
            raise ValueError("Latitude must be a finite number between -90 and 90.")
        return float(v)

    @field_validator("longitude")
    @classmethod
    def validate_longitude(cls, v: float) -> float:
        if not math.isfinite(v) or v < -180.0 or v > 180.0:
            safe_record_tracking_event(
                event_name="tracking_location_rejected",
                category="ingestion",
                severity="warning",
                reason_code="invalid_coordinates",
                participant_role="driver",
                detail_summary="Longitude outside [-180, 180] or non-finite.",
            )
            raise ValueError("Longitude must be a finite number between -180 and 180.")
        return float(v)

    @field_validator("accuracy_m")
    @classmethod
    def validate_accuracy(cls, v: Optional[float]) -> Optional[float]:
        if v is None:
            return None
        if not math.isfinite(v) or v < 0.0 or v > 5000.0:
            safe_record_tracking_event(
                event_name="tracking_location_rejected",
                category="ingestion",
                severity="warning",
                reason_code="invalid_accuracy",
                participant_role="driver",
                detail_summary="GPS accuracy_m outside [0, 5000].",
            )
            raise ValueError("GPS accuracy_m must be finite and between 0 and 5000 meters.")
        return float(v)

    @field_validator("heading_deg")
    @classmethod
    def validate_heading(cls, v: Optional[float]) -> Optional[float]:
        if v is None:
            return None
        if not math.isfinite(v) or v < 0.0 or v > 360.0:
            safe_record_tracking_event(
                event_name="tracking_location_rejected",
                category="ingestion",
                severity="warning",
                reason_code="invalid_heading",
                participant_role="driver",
                detail_summary="GPS heading_deg outside [0, 360].",
            )
            raise ValueError("GPS heading_deg must be finite and between 0 and 360 degrees.")
        return float(v)

    @field_validator("speed_mps")
    @classmethod
    def validate_speed(cls, v: Optional[float]) -> Optional[float]:
        if v is None:
            return None
        if not math.isfinite(v) or v < 0.0 or v > 60.0:
            safe_record_tracking_event(
                event_name="tracking_location_rejected",
                category="ingestion",
                severity="warning",
                reason_code="invalid_speed",
                participant_role="driver",
                detail_summary="GPS speed_mps outside [0, 60].",
            )
            raise ValueError("GPS speed_mps must be finite and between 0 and 60 m/s.")
        return float(v)

    @field_validator("recorded_at")
    @classmethod
    def validate_recorded_at(cls, v: datetime) -> datetime:
        return _ensure_utc(v)

    @model_validator(mode="after")
    def reject_null_island(self) -> "LocationUpdateRequest":
        if abs(self.latitude) < 1e-7 and abs(self.longitude) < 1e-7:
            safe_record_tracking_event(
                event_name="tracking_location_rejected",
                category="ingestion",
                severity="warning",
                reason_code="invalid_coordinates",
                participant_role="driver",
                detail_summary="Coordinate (0, 0) rejected as invalid Null Island fix.",
            )
            raise ValueError("Coordinate (0, 0) is rejected as invalid GPS fix.")
        return self


class TrackingStopRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: Optional[str] = Field(default=None, max_length=120)


class LiveLocationSnapshotResponse(BaseModel):
    """Latest verified live vehicle location returned only for authorized active trips."""

    latitude: float
    longitude: float
    accuracy_m: Optional[float] = None
    heading_deg: Optional[float] = None
    speed_mps: Optional[float] = None
    recorded_at: datetime
    received_at: datetime


class RouteProgressResponse(BaseModel):
    """Derived live route progress, smoothed ETA, and deviation status (Phase 6E)."""

    total_distance_km: float
    distance_travelled_km: float
    remaining_distance_km: float
    completion_pct: float
    eta_minutes: Optional[int] = None
    estimated_arrival_at: Optional[datetime] = None
    eta_is_live: bool = False
    eta_source: str = "baseline_fallback"
    smoothed_speed_kmh: Optional[float] = None
    is_stationary: bool = False
    signal_quality: RouteSignalQuality = "fair"
    deviation_status: RouteDeviationStatus = "on_route"
    is_deviated: bool = False
    distance_from_route_m: float = 0.0
    next_stop_name: Optional[str] = None
    next_stop_distance_km: Optional[float] = None
    next_stop_eta_minutes: Optional[int] = None
    calculated_at: Optional[datetime] = None


class TripTrackingStateResponse(BaseModel):
    """Privacy-safe trip-scoped tracking status and freshness view."""

    trip_id: str
    trip_status: str
    tracking_status: TrackingSessionStatus
    is_active: bool
    freshness_status: TrackingFreshnessStatus
    is_stale: bool
    last_updated_at: Optional[datetime] = None
    age_seconds: Optional[int] = None
    updates_count: int = 0
    started_at: Optional[datetime] = None
    paused_at: Optional[datetime] = None
    stopped_at: Optional[datetime] = None
    location: Optional[LiveLocationSnapshotResponse] = None
    route_progress: Optional[RouteProgressResponse] = None
    recent_points_count: int = 0
    retention_policy: str
    message: Optional[str] = None
