"""
Pydantic v2 Schemas & WebSocket Protocol Constants for Phase 5B:
Real-Time GPS Delivery & Trip-Scoped WebSocket Tracking.
"""

from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict

from .schemas_phase5a import (
    RouteProgressResponse,
    TrackingFreshnessStatus,
    TrackingSessionStatus,
)


WS_CLOSE_NORMAL = 1000
WS_CLOSE_GOING_AWAY = 1001
WS_CLOSE_UNAUTHORIZED = 4401
WS_CLOSE_FORBIDDEN = 4403
WS_CLOSE_NOT_FOUND = 4404
WS_CLOSE_INVALID_STATE = 4409
WS_CLOSE_RATE_LIMITED = 4429


WebSocketEventType = Literal[
    "auth.ok",
    "tracking.snapshot",
    "tracking.location",
    "tracking.state",
    "tracking.terminated",
    "route_progress",
    "eta_updated",
    "route_deviation",
    "route_recovered",
    "pong",
    "error",
]


class WebSocketLocationProjection(BaseModel):
    """Privacy-safe live GPS coordinate projection (zero driver/user/DB internals)."""

    latitude: float
    longitude: float
    accuracy_m: Optional[float] = None
    heading_deg: Optional[float] = None
    speed_mps: Optional[float] = None
    recorded_at: datetime
    received_at: datetime


class WebSocketTrackingEventPayload(BaseModel):
    """Trip-scoped real-time WebSocket event projection."""

    model_config = ConfigDict(extra="forbid")

    type: WebSocketEventType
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
    location: Optional[WebSocketLocationProjection] = None
    route_progress: Optional[RouteProgressResponse] = None
    message: Optional[str] = None
    event_seq: int = 0


class WebSocketErrorPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["error"] = "error"
    code: str
    detail: str
