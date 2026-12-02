"""
Pydantic v2 Schemas for Phase 5D: Tracking Operational Readiness, Observability & Diagnostics.
Strictly aggregated, privacy-safe operational structures containing ZERO GPS coordinates,
emails, JWTs, phone numbers, or personal passenger/driver identities.
"""

from datetime import datetime
from typing import List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


TrackingHealthOverallStatus = Literal["healthy", "warning", "degraded"]


class TrackingDiagnosticReasonCount(BaseModel):
    reason_code: str
    count: int


class TrackingDiagnosticEventSummary(BaseModel):
    event_name: str
    category: Literal["lifecycle", "ingestion", "websocket", "cleanup"]
    severity: Literal["info", "warning", "error"]
    reason_code: Optional[str] = None
    trip_ref: Optional[str] = None
    participant_role: Optional[str] = None
    detail_summary: str
    occurred_at: datetime


class TrackingSessionChannelHealth(BaseModel):
    trip_id: str
    trip_status: str
    tracking_status: str
    freshness_status: str
    age_seconds: Optional[int] = None
    subscriber_count: int = 0
    updates_count: int = 0


class AdminTrackingHealthResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    overall_status: TrackingHealthOverallStatus
    generated_at: datetime
    freshness_threshold_seconds: int
    in_progress_trips_count: int
    active_sessions_count: int
    paused_sessions_count: int
    not_started_sessions_count: int
    stopped_sessions_total: int
    live_sessions_count: int
    stale_sessions_count: int
    awaiting_gps_sessions_count: int
    total_active_ws_connections: int
    active_ws_trip_channels: int
    sessions_with_subscribers_count: int
    sessions_without_subscribers_count: int
    recent_gps_rejections_count: int
    recent_ws_rejections_count: int
    recent_ws_broadcast_failures_count: int
    recent_cleanup_failures_count: int
    gps_rejection_reasons: List[TrackingDiagnosticReasonCount] = Field(
        default_factory=list
    )
    ws_rejection_reasons: List[TrackingDiagnosticReasonCount] = Field(
        default_factory=list
    )
    active_session_channels: List[TrackingSessionChannelHealth] = Field(
        default_factory=list
    )
    recent_events: List[TrackingDiagnosticEventSummary] = Field(
        default_factory=list
    )
    event_buffer_size: int
    event_buffer_capacity: int
    single_process_note: str
