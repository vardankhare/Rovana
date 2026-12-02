"""
Privacy-Safe Tracking Observability, Error Classification & Diagnostic Service (Phase 5D).

Design Guarantees:
- Bounded in-memory event ring buffer (`MAX_DIAGNOSTIC_EVENTS = 120`) and bounded reason counters.
- Strict privacy allowlist: NEVER stores or logs raw GPS coordinates, JWTs, OTPs, passwords,
  user emails, phone numbers, driver license numbers, or passenger names/IDs.
- Complete fault isolation: diagnostic recording errors are caught cleanly and NEVER interrupt
  GPS ingestion, WebSocket broadcasting, or trip/booking lifecycle transitions.
- Single-process scope: metrics reflect this FastAPI/Uvicorn worker's runtime state cleanly.
"""

from collections import Counter, deque
from datetime import datetime, timezone
import logging
import threading
from typing import Deque, Dict, List, Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

from ..models import TripModel, TripTrackingSessionModel
from ..schemas_phase5d import (
    AdminTrackingHealthResponse,
    TrackingDiagnosticEventSummary,
    TrackingDiagnosticReasonCount,
    TrackingHealthOverallStatus,
    TrackingSessionChannelHealth,
)


obs_logger = logging.getLogger("rovana.tracking.obs")

MAX_DIAGNOSTIC_EVENTS = 120
MAX_RETURNED_DIAGNOSTIC_EVENTS = 25
MAX_INSPECTED_ACTIVE_TRIPS = 200
MAX_RETURNED_CHANNEL_SUMMARIES = 20
MAX_REASON_BUCKETS = 32
FRESHNESS_STALE_SECONDS = 45

SINGLE_PROCESS_SCOPE_NOTE = (
    "Runtime WebSocket metrics and diagnostic event buffers reflect this single FastAPI process. "
    "Multi-worker deployments require a shared pub/sub broker and centralized telemetry store."
)

VALID_EVENT_CATEGORIES = frozenset({"lifecycle", "ingestion", "websocket", "cleanup"})
VALID_SEVERITIES = frozenset({"info", "warning", "error"})

SAFE_REASON_CODES = frozenset(
    {
        "auth_failure",
        "authorization_failure",
        "gps_permission_failure",
        "gps_timeout",
        "invalid_coordinates",
        "invalid_accuracy",
        "invalid_speed",
        "invalid_heading",
        "invalid_timestamp",
        "gps_jump_rejected",
        "duplicate_update",
        "rate_limited",
        "lifecycle_rejected",
        "ws_protocol_error",
        "ws_broadcast_failure",
        "network_failure",
        "cleanup_failure",
        "server_failure",
    }
)


def mask_trip_ref(trip_id: Optional[str]) -> Optional[str]:
    if not trip_id:
        return None
    clean = str(trip_id).strip()
    if len(clean) <= 10:
        return f"tr_***{clean[-4:]}"
    return f"{clean[:4]}...{clean[-6:]}"


def _as_utc(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _sanitize_summary_text(text: str) -> str:
    cleaned = " ".join(str(text or "").split()).strip()
    return cleaned[:160]


class TrackingDiagnosticsRecorder:
    """Thread-safe, memory-bounded operational diagnostic event & counter store."""

    def __init__(self, max_events: int = MAX_DIAGNOSTIC_EVENTS) -> None:
        self._lock = threading.Lock()
        self._max_events = max(10, int(max_events))
        self._events: Deque[TrackingDiagnosticEventSummary] = deque(
            maxlen=self._max_events
        )
        self._gps_rejection_reasons: Counter[str] = Counter()
        self._ws_rejection_reasons: Counter[str] = Counter()
        self._gps_rejections_total = 0
        self._ws_rejections_total = 0
        self._ws_broadcast_failures_total = 0
        self._cleanup_failures_total = 0

    def reset(self) -> None:
        with self._lock:
            self._events.clear()
            self._gps_rejection_reasons.clear()
            self._ws_rejection_reasons.clear()
            self._gps_rejections_total = 0
            self._ws_rejections_total = 0
            self._ws_broadcast_failures_total = 0
            self._cleanup_failures_total = 0

    def record_event(
        self,
        *,
        event_name: str,
        category: str,
        severity: str = "info",
        reason_code: Optional[str] = None,
        trip_id: Optional[str] = None,
        participant_role: Optional[str] = None,
        detail_summary: str = "",
        emit_log: bool = True,
        occurred_at: Optional[datetime] = None,
    ) -> None:
        try:
            safe_cat = category if category in VALID_EVENT_CATEGORIES else "lifecycle"
            safe_sev = severity if severity in VALID_SEVERITIES else "info"
            safe_reason = (
                reason_code if reason_code in SAFE_REASON_CODES else None
            )
            safe_role = (
                participant_role
                if participant_role in ("driver", "passenger", "admin", "system", "anonymous")
                else None
            )
            entry = TrackingDiagnosticEventSummary(
                event_name=str(event_name)[:64],
                category=safe_cat,  # type: ignore[arg-type]
                severity=safe_sev,  # type: ignore[arg-type]
                reason_code=safe_reason,
                trip_ref=mask_trip_ref(trip_id),
                participant_role=safe_role,
                detail_summary=_sanitize_summary_text(detail_summary),
                occurred_at=_as_utc(occurred_at) or datetime.now(timezone.utc),
            )

            with self._lock:
                self._events.appendleft(entry)
                if entry.event_name == "tracking_location_rejected":
                    self._gps_rejections_total += 1
                    bucket = safe_reason or "server_failure"
                    if (
                        bucket in self._gps_rejection_reasons
                        or len(self._gps_rejection_reasons) < MAX_REASON_BUCKETS
                    ):
                        self._gps_rejection_reasons[bucket] += 1
                elif entry.event_name == "tracking_ws_rejected":
                    self._ws_rejections_total += 1
                    bucket = safe_reason or "server_failure"
                    if (
                        bucket in self._ws_rejection_reasons
                        or len(self._ws_rejection_reasons) < MAX_REASON_BUCKETS
                    ):
                        self._ws_rejection_reasons[bucket] += 1
                elif safe_reason == "ws_broadcast_failure":
                    self._ws_broadcast_failures_total += 1
                elif entry.event_name == "tracking_cleanup_failed":
                    self._cleanup_failures_total += 1

            if emit_log:
                log_msg = (
                    "event=%s category=%s reason=%s trip=%s role=%s summary=%s"
                )
                args = (
                    entry.event_name,
                    entry.category,
                    entry.reason_code or "none",
                    entry.trip_ref or "none",
                    entry.participant_role or "none",
                    entry.detail_summary,
                )
                if safe_sev == "error":
                    obs_logger.error(log_msg, *args)
                elif safe_sev == "warning":
                    obs_logger.warning(log_msg, *args)
                else:
                    obs_logger.info(log_msg, *args)
        except Exception:
            # Diagnostics must never fail GPS ingestion, WS delivery, or lifecycle commits.
            pass

    def snapshot(self) -> Dict[str, object]:
        with self._lock:
            return {
                "gps_rejections": self._gps_rejections_total,
                "ws_rejections": self._ws_rejections_total,
                "ws_broadcast_failures": self._ws_broadcast_failures_total,
                "cleanup_failures": self._cleanup_failures_total,
                "gps_reasons": [
                    TrackingDiagnosticReasonCount(reason_code=k, count=v)
                    for k, v in self._gps_rejection_reasons.most_common(12)
                ],
                "ws_reasons": [
                    TrackingDiagnosticReasonCount(reason_code=k, count=v)
                    for k, v in self._ws_rejection_reasons.most_common(12)
                ],
                "recent_events": list(self._events)[:MAX_RETURNED_DIAGNOSTIC_EVENTS],
                "buffer_size": len(self._events),
                "buffer_capacity": self._max_events,
            }


tracking_diagnostics = TrackingDiagnosticsRecorder()


def safe_record_tracking_event(**kwargs) -> None:
    """Fault-isolated wrapper ensuring diagnostics failures never impact live tracking."""
    try:
        tracking_diagnostics.record_event(**kwargs)
    except Exception:
        pass


def get_admin_tracking_health(
    db: Session,
    *,
    ws_manager=None,
    now_utc: Optional[datetime] = None,
) -> AdminTrackingHealthResponse:
    """
    Aggregate bounded, privacy-safe operational health across SQLite session state,
    active WebSocket connections, and the in-memory diagnostic ring buffer.
    """
    now = _as_utc(now_utc) or datetime.now(timezone.utc)

    stopped_sessions_total = int(
        db.query(func.count(TripTrackingSessionModel.id))
        .filter(TripTrackingSessionModel.status == "stopped")
        .scalar()
        or 0
    )

    # Bounded query of current in_progress trips & outer-joined tracking session
    in_progress_rows = (
        db.query(TripModel.id, TripModel.status, TripTrackingSessionModel)
        .outerjoin(
            TripTrackingSessionModel,
            TripTrackingSessionModel.trip_id == TripModel.id,
        )
        .filter(TripModel.status == "in_progress")
        .order_by(TripModel.updated_at.desc())
        .limit(MAX_INSPECTED_ACTIVE_TRIPS)
        .all()
    )

    active_sessions_count = 0
    paused_sessions_count = 0
    not_started_sessions_count = 0
    live_sessions_count = 0
    stale_sessions_count = 0
    awaiting_gps_sessions_count = 0
    sessions_with_subscribers_count = 0
    sessions_without_subscribers_count = 0
    channel_summaries: List[TrackingSessionChannelHealth] = []

    for trip_id, trip_status, sess in in_progress_rows:
        t_status = sess.status if sess is not None else "not_started"
        sub_count = (
            ws_manager.active_trip_subscriber_count(str(trip_id))
            if ws_manager is not None
            else 0
        )
        if t_status != "stopped":
            if sub_count > 0:
                sessions_with_subscribers_count += 1
            else:
                sessions_without_subscribers_count += 1

        age_seconds: Optional[int] = None
        if t_status == "active":
            active_sessions_count += 1
            rec_at = _as_utc(sess.last_recorded_at) if sess else None
            if (
                sess is None
                or sess.last_latitude is None
                or sess.last_longitude is None
                or rec_at is None
            ):
                freshness = "awaiting_signal"
                awaiting_gps_sessions_count += 1
            else:
                age_seconds = max(0, int((now - rec_at).total_seconds()))
                if age_seconds > FRESHNESS_STALE_SECONDS:
                    freshness = "stale"
                    stale_sessions_count += 1
                else:
                    freshness = "live"
                    live_sessions_count += 1
        elif t_status == "paused":
            paused_sessions_count += 1
            freshness = "paused"
            rec_at = _as_utc(sess.last_recorded_at) if sess else None
            if rec_at is not None:
                age_seconds = max(0, int((now - rec_at).total_seconds()))
        elif t_status == "stopped":
            freshness = "inactive"
        else:
            not_started_sessions_count += 1
            freshness = "inactive"

        if len(channel_summaries) < MAX_RETURNED_CHANNEL_SUMMARIES:
            channel_summaries.append(
                TrackingSessionChannelHealth(
                    trip_id=mask_trip_ref(str(trip_id)) or str(trip_id),
                    trip_status=str(trip_status),
                    tracking_status=str(t_status),
                    freshness_status=freshness,
                    age_seconds=age_seconds,
                    subscriber_count=int(sub_count),
                    updates_count=int(sess.updates_count or 0) if sess else 0,
                )
            )

    ws_runtime = (
        ws_manager.get_runtime_metrics()
        if ws_manager is not None and hasattr(ws_manager, "get_runtime_metrics")
        else {"total_connections": 0, "active_trip_channels": 0}
    )

    diag = tracking_diagnostics.snapshot()
    cleanup_failures = int(diag["cleanup_failures"])  # type: ignore[arg-type]
    ws_bcast_failures = int(diag["ws_broadcast_failures"])  # type: ignore[arg-type]
    gps_rejections = int(diag["gps_rejections"])  # type: ignore[arg-type]
    ws_rejections = int(diag["ws_rejections"])  # type: ignore[arg-type]

    overall: TrackingHealthOverallStatus = "healthy"
    if cleanup_failures > 0 or ws_bcast_failures > 0:
        overall = "degraded"
    elif stale_sessions_count > 0 or gps_rejections > 0 or ws_rejections > 0:
        overall = "warning"

    return AdminTrackingHealthResponse(
        overall_status=overall,
        generated_at=now,
        freshness_threshold_seconds=FRESHNESS_STALE_SECONDS,
        in_progress_trips_count=len(in_progress_rows),
        active_sessions_count=active_sessions_count,
        paused_sessions_count=paused_sessions_count,
        not_started_sessions_count=not_started_sessions_count,
        stopped_sessions_total=stopped_sessions_total,
        live_sessions_count=live_sessions_count,
        stale_sessions_count=stale_sessions_count,
        awaiting_gps_sessions_count=awaiting_gps_sessions_count,
        total_active_ws_connections=int(ws_runtime.get("total_connections", 0)),
        active_ws_trip_channels=int(ws_runtime.get("active_trip_channels", 0)),
        sessions_with_subscribers_count=sessions_with_subscribers_count,
        sessions_without_subscribers_count=sessions_without_subscribers_count,
        recent_gps_rejections_count=gps_rejections,
        recent_ws_rejections_count=ws_rejections,
        recent_ws_broadcast_failures_count=ws_bcast_failures,
        recent_cleanup_failures_count=cleanup_failures,
        gps_rejection_reasons=diag["gps_reasons"],  # type: ignore[arg-type]
        ws_rejection_reasons=diag["ws_reasons"],  # type: ignore[arg-type]
        active_session_channels=channel_summaries,
        recent_events=diag["recent_events"],  # type: ignore[arg-type]
        event_buffer_size=int(diag["buffer_size"]),  # type: ignore[arg-type]
        event_buffer_capacity=int(diag["buffer_capacity"]),  # type: ignore[arg-type]
        single_process_note=SINGLE_PROCESS_SCOPE_NOTE,
    )
