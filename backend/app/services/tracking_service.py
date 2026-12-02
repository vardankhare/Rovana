"""
Live GPS Tracking Lifecycle, Location Ingestion & Authorized Retrieval Service (Phase 5A).

Enforces:
- Strict coupling to existing TripModel lifecycle (only 'in_progress' trips allow active GPS).
- Server-side JWT caller identity & driver/vehicle/passenger authorization (zero client IDs trusted).
- Finite coordinate & telemetry bounds, anti-stale window, anti-regression, rate limiting (2s),
  and implausible speed/jump protection.
- Bounded short-lived coordinate buffer (<= 20 points / <= 60 mins) purged automatically on stop,
  trip completion, or trip cancellation.
- Zero raw coordinate logging in stdout/error messages.
"""

from datetime import datetime, timezone
import logging
from typing import List, Optional

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

logger = logging.getLogger("rovana.tracking")

from ..engine.geo import haversine_distance
from ..engine.route_progress import (
    ETA_NOTIFICATION_COOLDOWN_SECONDS,
    GpsFixInput,
    PlannedRouteGeometry,
    RouteProgressEvaluation,
    RouteProgressSnapshot,
    RouteWaypoint,
    TripRouteRuntimeState,
    build_planned_route,
    evaluate_route_progress,
    project_runtime_state_for_read,
    route_progress_store,
)
from ..models import (
    TripLocationPointModel,
    TripModel,
    TripTrackingSessionModel,
    UserModel,
)
from ..repositories import booking_repo, tracking_repo
from ..schemas_phase5a import (
    LiveLocationSnapshotResponse,
    LocationUpdateRequest,
    RouteProgressResponse,
    TripTrackingStateResponse,
)
from ..schemas_phase5b import WS_CLOSE_FORBIDDEN, WS_CLOSE_NORMAL
from . import notification_service
from .tracking_diagnostics import safe_record_tracking_event, tracking_diagnostics
from .tracking_ws import tracking_ws_manager


MIN_UPDATE_INTERVAL_SECONDS = 2.0
STALE_INGESTION_MAX_AGE_SECONDS = 120
MAX_FUTURE_SKEW_SECONDS = 60
FRESHNESS_STALE_SECONDS = 45
MAX_IMPLAUSIBLE_SPEED_MPS = 65.0
MIN_JUMP_DISTANCE_FOR_SPEED_CHECK_KM = 2.0

RETENTION_POLICY_SUMMARY = (
    f"Bounded buffer of max {tracking_repo.MAX_RETAINED_POINTS_PER_TRIP} points / "
    f"{tracking_repo.MAX_LOCATION_RETENTION_MINUTES} mins while active; purged on trip completion or cancellation."
)


def _as_utc(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _clear_session_coordinates(session: TripTrackingSessionModel) -> None:
    session.last_latitude = None
    session.last_longitude = None
    session.last_accuracy_m = None
    session.last_heading_deg = None
    session.last_speed_mps = None
    session.last_recorded_at = None
    session.last_received_at = None


def _build_planned_route_for_trip(trip: TripModel) -> Optional[PlannedRouteGeometry]:
    waypoints: List[RouteWaypoint] = []
    stops = sorted(
        list(getattr(trip, "stops", None) or []),
        key=lambda st: int(getattr(st, "sequence_order", 0) or 0),
    )
    for st in stops:
        if getattr(st, "status", "pending") == "cancelled":
            continue
        lat = getattr(st, "latitude", None)
        lon = getattr(st, "longitude", None)
        if lat is None or lon is None:
            continue
        waypoints.append(
            RouteWaypoint(
                sequence_order=int(st.sequence_order),
                name=str(st.location_name or "Route Stop"),
                latitude=float(lat),
                longitude=float(lon),
                stop_type=str(st.stop_type or "waypoint"),
                status=str(st.status or "pending"),
                stop_id=str(st.id),
            )
        )

    if len(waypoints) < 2:
        orig = getattr(trip, "origin_location", None)
        dest = getattr(trip, "destination_location", None)
        if orig is not None and dest is not None:
            waypoints = [
                RouteWaypoint(
                    sequence_order=1,
                    name=str(orig.name or "Origin"),
                    latitude=float(orig.latitude),
                    longitude=float(orig.longitude),
                    stop_type="waypoint",
                    status="pending",
                ),
                RouteWaypoint(
                    sequence_order=2,
                    name=str(dest.name or "Destination"),
                    latitude=float(dest.latitude),
                    longitude=float(dest.longitude),
                    stop_type="waypoint",
                    status="pending",
                ),
            ]

    return build_planned_route(
        waypoints,
        trip_total_distance_km=float(getattr(trip, "total_distance_km", 0.0) or 0.0),
        trip_total_duration_min=int(getattr(trip, "total_duration_min", 0) or 0),
    )


def _snapshot_to_response(
    snap: Optional[RouteProgressSnapshot],
) -> Optional[RouteProgressResponse]:
    if snap is None:
        return None
    return RouteProgressResponse(
        total_distance_km=snap.total_distance_km,
        distance_travelled_km=snap.distance_travelled_km,
        remaining_distance_km=snap.remaining_distance_km,
        completion_pct=snap.completion_pct,
        eta_minutes=snap.eta_minutes,
        estimated_arrival_at=snap.estimated_arrival_at,
        eta_is_live=snap.eta_is_live,
        eta_source=snap.eta_source,
        smoothed_speed_kmh=snap.smoothed_speed_kmh,
        is_stationary=snap.is_stationary,
        signal_quality=snap.signal_quality,
        deviation_status=snap.deviation_status,
        is_deviated=snap.is_deviated,
        distance_from_route_m=snap.distance_from_route_m,
        next_stop_name=snap.next_stop_name,
        next_stop_distance_km=snap.next_stop_distance_km,
        next_stop_eta_minutes=snap.next_stop_eta_minutes,
        calculated_at=snap.calculated_at,
    )


def _warm_runtime_state_if_needed(
    db: Session,
    trip: TripModel,
    route: PlannedRouteGeometry,
    *,
    up_to_recorded_at_exclusive: Optional[datetime] = None,
) -> TripRouteRuntimeState:
    trip_id = str(trip.id)
    existing = route_progress_store.get(trip_id)
    if existing is not None and (
        existing.recent_fixes or up_to_recorded_at_exclusive is not None
    ):
        return existing

    runtime_state = route_progress_store.get_or_create(trip_id)
    if not runtime_state.recent_fixes:
        points = tracking_repo.list_recent_points_for_trip(
            db, trip_id, limit=tracking_repo.MAX_RETAINED_POINTS_PER_TRIP
        )
        for pt in points:
            pt_ts = _as_utc(pt.recorded_at)
            if pt_ts is None:
                continue
            if (
                up_to_recorded_at_exclusive is not None
                and pt_ts >= up_to_recorded_at_exclusive
            ):
                continue
            evaluate_route_progress(
                route,
                GpsFixInput(
                    latitude=float(pt.latitude),
                    longitude=float(pt.longitude),
                    recorded_at=pt_ts,
                    accuracy_m=pt.accuracy_m,
                    speed_mps=pt.speed_mps,
                    heading_deg=pt.heading_deg,
                ),
                runtime_state,
                now_utc=pt_ts,
                is_stale_or_paused=False,
            )
    return runtime_state


def _resolve_read_route_progress(
    db: Session,
    trip: TripModel,
    session: TripTrackingSessionModel,
    now_utc: datetime,
    is_stale_or_paused: bool,
) -> Optional[RouteProgressResponse]:
    route = _build_planned_route_for_trip(trip)
    if route is None:
        return None
    runtime_state = _warm_runtime_state_if_needed(db, trip, route)
    if not runtime_state.recent_fixes and session.last_latitude is not None and session.last_longitude is not None:
        rec_at = _as_utc(session.last_recorded_at) or now_utc
        eval_res = evaluate_route_progress(
            route,
            GpsFixInput(
                latitude=float(session.last_latitude),
                longitude=float(session.last_longitude),
                recorded_at=rec_at,
                accuracy_m=session.last_accuracy_m,
                speed_mps=session.last_speed_mps,
                heading_deg=session.last_heading_deg,
            ),
            runtime_state,
            now_utc=now_utc,
            is_stale_or_paused=is_stale_or_paused,
        )
        return _snapshot_to_response(eval_res.snapshot)
    snap = project_runtime_state_for_read(
        route,
        runtime_state,
        now_utc=now_utc,
        is_stale_or_paused=is_stale_or_paused,
    )
    return _snapshot_to_response(snap)


def _dispatch_route_progress_notifications(
    db: Session,
    trip: TripModel,
    evaluation: RouteProgressEvaluation,
    runtime_state: TripRouteRuntimeState,
    now_utc: datetime,
) -> None:
    if not (
        evaluation.notify_deviation
        or evaluation.notify_recovery
        or evaluation.notify_eta_change
    ):
        return
    try:
        trip_id = str(trip.id)
        passenger_uids = tracking_repo.list_active_passenger_user_ids(db, trip_id)
        driver_uid = (
            str(trip.driver.user_id)
            if trip.driver and trip.driver.user_id
            else None
        )
        origin_name = (
            trip.origin_location.name
            if getattr(trip, "origin_location", None)
            else "Origin"
        )
        dest_name = (
            trip.destination_location.name
            if getattr(trip, "destination_location", None)
            else "Destination"
        )
        route_label = f"{origin_name} -> {dest_name}"
        snap = evaluation.snapshot
        specs: List[notification_service.PendingNotificationSpec] = []

        if evaluation.notify_deviation:
            targets = list(passenger_uids)
            if driver_uid and driver_uid not in targets:
                targets.append(driver_uid)
            for uid in targets:
                specs.append(
                    notification_service.PendingNotificationSpec(
                        user_id=uid,
                        category="trip",
                        event_key="route_deviation_alert",
                        title="Route Deviation Detected",
                        message=(
                            f"The vehicle on {route_label} appears to be {int(round(snap.distance_from_route_m))}m "
                            f"off the planned corridor."
                        ),
                        related_entity_type="shared_trip",
                        related_entity_id=trip_id,
                        dedupe_key=f"route_dev:{trip_id}:{uid}:{runtime_state.deviation_confirmed_count}",
                        metadata={
                            "trip_id": trip_id,
                            "deviation_status": snap.deviation_status,
                            "distance_from_route_m": snap.distance_from_route_m,
                            "remaining_distance_km": snap.remaining_distance_km,
                        },
                    )
                )
            safe_record_tracking_event(
                event_name="tracking_route_deviation",
                category="lifecycle",
                severity="warning",
                trip_id=trip_id,
                participant_role="system",
                detail_summary="Confirmed sustained route deviation beyond corridor hysteresis threshold.",
            )

        if evaluation.notify_recovery:
            targets = list(passenger_uids)
            if driver_uid and driver_uid not in targets:
                targets.append(driver_uid)
            for uid in targets:
                specs.append(
                    notification_service.PendingNotificationSpec(
                        user_id=uid,
                        category="trip",
                        event_key="route_recovery_alert",
                        title="Back On Planned Route",
                        message=f"The vehicle on {route_label} has returned to the planned corridor.",
                        related_entity_type="shared_trip",
                        related_entity_id=trip_id,
                        dedupe_key=f"route_rec:{trip_id}:{uid}:{runtime_state.deviation_confirmed_count}",
                        metadata={
                            "trip_id": trip_id,
                            "deviation_status": snap.deviation_status,
                            "remaining_distance_km": snap.remaining_distance_km,
                        },
                    )
                )
            safe_record_tracking_event(
                event_name="tracking_route_recovered",
                category="lifecycle",
                severity="info",
                trip_id=trip_id,
                participant_role="system",
                detail_summary="Vehicle returned inside planned corridor recovery threshold.",
            )

        if evaluation.notify_eta_change and snap.eta_minutes is not None:
            bucket = int(now_utc.timestamp() // ETA_NOTIFICATION_COOLDOWN_SECONDS)
            eta_label = f"{snap.eta_minutes} min"
            shift_word = "increased" if evaluation.eta_delta_minutes > 0 else "updated"
            for uid in passenger_uids:
                specs.append(
                    notification_service.PendingNotificationSpec(
                        user_id=uid,
                        category="trip",
                        event_key="eta_updated_alert",
                        title="Live ETA Updated",
                        message=(
                            f"Estimated arrival for {route_label} has {shift_word} to ~{eta_label} "
                            f"({snap.remaining_distance_km:.1f} km remaining)."
                        ),
                        related_entity_type="shared_trip",
                        related_entity_id=trip_id,
                        dedupe_key=f"eta_shift:{trip_id}:{uid}:{bucket}",
                        metadata={
                            "trip_id": trip_id,
                            "eta_minutes": snap.eta_minutes,
                            "eta_delta_minutes": evaluation.eta_delta_minutes,
                            "remaining_distance_km": snap.remaining_distance_km,
                        },
                    )
                )

        if specs:
            notification_service.dispatch_safe_batch(db, specs, now_utc)
    except Exception as exc:
        logger.warning(
            "Non-blocking route progress notification skipped (%s)",
            type(exc).__name__,
        )


def _verify_driver_can_track_trip(trip: TripModel, caller_id: str) -> None:
    driver_uid = str(trip.driver.user_id) if trip.driver and trip.driver.user_id else None
    if driver_uid != caller_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access forbidden: only the assigned trip driver may manage live tracking.",
        )

    if (
        not trip.driver
        or trip.driver.status != "active"
        or trip.driver.verification_status != "verified"
        or not trip.driver.user
        or not bool(trip.driver.user.is_active)
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Driver account is suspended or unverified and cannot run live tracking.",
        )

    if (
        not trip.vehicle
        or trip.vehicle.status != "active"
        or trip.vehicle.verification_status != "verified"
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Assigned vehicle is inactive or unverified for live tracking.",
        )


def serialize_tracking_state(
    db: Session,
    trip: TripModel,
    session: Optional[TripTrackingSessionModel],
    now_utc: Optional[datetime] = None,
    message: Optional[str] = None,
    precomputed_progress: Optional[RouteProgressResponse] = None,
) -> TripTrackingStateResponse:
    now = _as_utc(now_utc) or datetime.now(timezone.utc)
    trip_status = str(trip.status)

    # Inactive / terminal trips NEVER expose live GPS coordinates or route progress
    if trip_status != "in_progress":
        if trip_status in ("completed", "cancelled"):
            route_progress_store.clear_trip(str(trip.id))
        effective_status = "stopped" if trip_status in ("completed", "cancelled") else "not_started"
        return TripTrackingStateResponse(
            trip_id=str(trip.id),
            trip_status=trip_status,
            tracking_status=effective_status,
            is_active=False,
            freshness_status="inactive",
            is_stale=True,
            last_updated_at=None,
            age_seconds=None,
            updates_count=int(session.updates_count) if session else 0,
            started_at=_as_utc(session.started_at) if session else None,
            paused_at=_as_utc(session.paused_at) if session else None,
            stopped_at=_as_utc(session.stopped_at) if session else None,
            location=None,
            route_progress=None,
            recent_points_count=0,
            retention_policy=RETENTION_POLICY_SUMMARY,
            message=message
            or (
                "Tracking stopped because the trip has ended."
                if trip_status in ("completed", "cancelled")
                else "Tracking has not started because the trip is not yet in progress."
            ),
        )

    if not session or session.status == "not_started":
        return TripTrackingStateResponse(
            trip_id=str(trip.id),
            trip_status=trip_status,
            tracking_status="not_started",
            is_active=False,
            freshness_status="inactive",
            is_stale=True,
            updates_count=0,
            route_progress=None,
            retention_policy=RETENTION_POLICY_SUMMARY,
            message=message or "Driver has not enabled live GPS tracking yet.",
        )

    if session.status == "stopped":
        route_progress_store.clear_trip(str(trip.id))
        return TripTrackingStateResponse(
            trip_id=str(trip.id),
            trip_status=trip_status,
            tracking_status="stopped",
            is_active=False,
            freshness_status="inactive",
            is_stale=True,
            updates_count=int(session.updates_count or 0),
            started_at=_as_utc(session.started_at),
            paused_at=_as_utc(session.paused_at),
            stopped_at=_as_utc(session.stopped_at),
            location=None,
            route_progress=None,
            recent_points_count=0,
            retention_policy=RETENTION_POLICY_SUMMARY,
            message=message or "Live tracking session has been stopped.",
        )

    rec_at = _as_utc(session.last_recorded_at)
    rcv_at = _as_utc(session.last_received_at)
    age_seconds = max(0, int((now - rec_at).total_seconds())) if rec_at else None

    has_coords = (
        session.last_latitude is not None
        and session.last_longitude is not None
        and rec_at is not None
        and rcv_at is not None
    )

    if session.status == "paused":
        freshness = "paused"
        is_stale = True
    elif not has_coords:
        freshness = "awaiting_signal"
        is_stale = True
    elif age_seconds is not None and age_seconds > FRESHNESS_STALE_SECONDS:
        freshness = "stale"
        is_stale = True
    else:
        freshness = "live"
        is_stale = False

    location_payload = (
        LiveLocationSnapshotResponse(
            latitude=float(session.last_latitude),
            longitude=float(session.last_longitude),
            accuracy_m=session.last_accuracy_m,
            heading_deg=session.last_heading_deg,
            speed_mps=session.last_speed_mps,
            recorded_at=rec_at,
            received_at=rcv_at,
        )
        if has_coords
        else None
    )

    route_progress_payload: Optional[RouteProgressResponse] = None
    if has_coords:
        if precomputed_progress is not None:
            route_progress_payload = precomputed_progress
        else:
            route_progress_payload = _resolve_read_route_progress(
                db,
                trip,
                session,
                now,
                is_stale_or_paused=(is_stale or session.status == "paused"),
            )

    return TripTrackingStateResponse(
        trip_id=str(trip.id),
        trip_status=trip_status,
        tracking_status=session.status,
        is_active=(session.status == "active"),
        freshness_status=freshness,
        is_stale=is_stale,
        last_updated_at=rec_at,
        age_seconds=age_seconds,
        updates_count=int(session.updates_count or 0),
        started_at=_as_utc(session.started_at),
        paused_at=_as_utc(session.paused_at),
        stopped_at=_as_utc(session.stopped_at),
        location=location_payload,
        route_progress=route_progress_payload,
        recent_points_count=tracking_repo.count_points_for_trip(db, str(trip.id)),
        retention_policy=RETENTION_POLICY_SUMMARY,
        message=message,
    )


def safe_initialize_trip_tracking(
    db: Session,
    trip_id: str,
    driver_id: str,
    now_utc: Optional[datetime] = None,
) -> Optional[TripTrackingSessionModel]:
    """
    Non-blocking tracking session initialization executed after a trip enters 'in_progress'.
    Failure here logs only exception type (zero GPS/PII) and NEVER rolls back trip start.
    """
    now = _as_utc(now_utc) or datetime.now(timezone.utc)
    try:
        existing = tracking_repo.get_session_by_trip_id(db, trip_id)
        if existing is not None:
            return existing
        with db.begin_nested():
            session = TripTrackingSessionModel(
                trip_id=trip_id,
                driver_id=driver_id,
                status="not_started",
                updates_count=0,
                created_at=now,
                updated_at=now,
            )
            db.add(session)
            db.flush()
        db.commit()
        return session
    except Exception as exc:
        try:
            db.rollback()
        except Exception:
            pass
        logger.warning(
            "Non-blocking tracking session initialization skipped (%s)",
            type(exc).__name__,
        )
        return None


def safe_terminate_trip_tracking(
    db: Session,
    trip_id: str,
    reason: str = "Trip ended",
    now_utc: Optional[datetime] = None,
) -> bool:
    """
    Stop tracking session, clear live snapshot coordinates, and purge buffered location points
    when a trip is completed or cancelled. Never breaks trip/booking termination commits,
    and returns True on clean cleanup or False (with zero-PII warning log) on failure.
    """
    now = _as_utc(now_utc) or datetime.now(timezone.utc)
    try:
        with db.begin_nested():
            tracking_repo.purge_all_points_for_trip(db, trip_id)
            session = tracking_repo.get_session_by_trip_id(db, trip_id)
            if session is not None:
                session.status = "stopped"
                session.stopped_at = session.stopped_at or now
                session.stop_reason = reason[:120]
                _clear_session_coordinates(session)
                session.updated_at = now
                db.flush()
        db.commit()
        route_progress_store.clear_trip(trip_id)
        reloaded_trip = booking_repo.get_trip_with_details(db, trip_id)
        if reloaded_trip is not None:
            reloaded_session = tracking_repo.get_session_by_trip_id(db, trip_id)
            terminated_state = serialize_tracking_state(
                db,
                reloaded_trip,
                reloaded_session,
                now_utc=now,
                message=reason[:120],
            )
            tracking_ws_manager.publish_state_nonblocking(
                "tracking.terminated",
                terminated_state,
                close_after=True,
                close_code=WS_CLOSE_NORMAL,
                close_reason=reason[:120],
            )
        else:
            tracking_ws_manager.mark_trip_terminated(trip_id)
        safe_record_tracking_event(
            event_name="tracking_cleanup_completed",
            category="cleanup",
            severity="info",
            trip_id=trip_id,
            participant_role="system",
            detail_summary="Tracking session terminated and temporary points purged.",
        )
        return True
    except Exception as exc:
        try:
            db.rollback()
        except Exception:
            pass
        tracking_ws_manager.mark_trip_terminated(trip_id)
        safe_record_tracking_event(
            event_name="tracking_cleanup_failed",
            category="cleanup",
            severity="error",
            reason_code="cleanup_failure",
            trip_id=trip_id,
            participant_role="system",
            detail_summary=f"Tracking cleanup skipped due to {type(exc).__name__}.",
        )
        logger.warning(
            "Non-blocking tracking session cleanup skipped (%s)",
            type(exc).__name__,
        )
        return False


def start_tracking_session(
    db: Session,
    current_user: UserModel,
    trip_id: str,
    now_utc: Optional[datetime] = None,
) -> TripTrackingStateResponse:
    now = _as_utc(now_utc) or datetime.now(timezone.utc)
    caller_id = str(current_user.id)

    was_resumed = False
    with booking_repo.atomic_write_transaction(db):
        trip = booking_repo.lock_trip_for_write(db, trip_id)
        if not trip:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Shared trip not found.",
            )

        _verify_driver_can_track_trip(trip, caller_id)

        if trip.status != "in_progress":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"Live GPS tracking requires trip status 'in_progress' "
                    f"(current status: '{trip.status}')."
                ),
            )

        session = tracking_repo.lock_session_for_write(db, trip.id)
        if session is None:
            session = TripTrackingSessionModel(
                trip_id=trip.id,
                driver_id=trip.driver_id,
                status="active",
                started_at=now,
                updates_count=0,
                created_at=now,
                updated_at=now,
            )
            db.add(session)
            db.flush()
        elif session.status == "stopped":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Tracking session has already been stopped for this trip.",
            )
        elif session.status in ("not_started", "paused"):
            was_resumed = session.status == "paused"
            session.status = "active"
            if session.started_at is None:
                session.started_at = now
            session.paused_at = None
            session.updated_at = now

    reloaded_trip = booking_repo.get_trip_with_details(db, trip_id)
    assert reloaded_trip is not None
    reloaded_session = tracking_repo.get_session_by_trip_id(db, trip_id)
    state = serialize_tracking_state(
        db,
        reloaded_trip,
        reloaded_session,
        now_utc=now,
        message="Live GPS tracking session active.",
    )
    safe_record_tracking_event(
        event_name="tracking_session_resumed" if was_resumed else "tracking_session_started",
        category="lifecycle",
        severity="info",
        trip_id=trip_id,
        participant_role="driver",
        detail_summary=(
            "Live tracking session resumed by driver."
            if was_resumed
            else "Live tracking session activated by driver."
        ),
    )
    tracking_ws_manager.publish_state_nonblocking("tracking.state", state)
    return state


def pause_tracking_session(
    db: Session,
    current_user: UserModel,
    trip_id: str,
    now_utc: Optional[datetime] = None,
) -> TripTrackingStateResponse:
    now = _as_utc(now_utc) or datetime.now(timezone.utc)
    caller_id = str(current_user.id)

    with booking_repo.atomic_write_transaction(db):
        trip = booking_repo.lock_trip_for_write(db, trip_id)
        if not trip:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Shared trip not found.",
            )

        _verify_driver_can_track_trip(trip, caller_id)
        if trip.status != "in_progress":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Cannot pause tracking when trip status is '{trip.status}'.",
            )

        session = tracking_repo.lock_session_for_write(db, trip.id)
        if not session or session.status == "not_started":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Tracking session has not been started yet.",
            )
        if session.status == "stopped":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Cannot pause an already stopped tracking session.",
            )
        if session.status == "active":
            session.status = "paused"
            session.paused_at = now
            session.updated_at = now

    reloaded_trip = booking_repo.get_trip_with_details(db, trip_id)
    assert reloaded_trip is not None
    reloaded_session = tracking_repo.get_session_by_trip_id(db, trip_id)
    state = serialize_tracking_state(
        db,
        reloaded_trip,
        reloaded_session,
        now_utc=now,
        message="Live GPS tracking paused.",
    )
    safe_record_tracking_event(
        event_name="tracking_session_paused",
        category="lifecycle",
        severity="info",
        trip_id=trip_id,
        participant_role="driver",
        detail_summary="Live tracking session paused by driver.",
    )
    tracking_ws_manager.publish_state_nonblocking("tracking.state", state)
    return state


def stop_tracking_session(
    db: Session,
    current_user: UserModel,
    trip_id: str,
    reason: Optional[str] = None,
    now_utc: Optional[datetime] = None,
) -> TripTrackingStateResponse:
    now = _as_utc(now_utc) or datetime.now(timezone.utc)
    caller_id = str(current_user.id)
    is_admin = getattr(current_user, "role", "commuter") == "admin"
    clean_reason = (reason or "").strip()[:120] or (
        "Stopped by administrator" if is_admin else "Stopped by driver"
    )

    with booking_repo.atomic_write_transaction(db):
        trip = booking_repo.lock_trip_for_write(db, trip_id)
        if not trip:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Shared trip not found.",
            )

        driver_uid = str(trip.driver.user_id) if trip.driver and trip.driver.user_id else None
        if not is_admin and caller_id != driver_uid:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access forbidden: only the assigned driver or administrator may stop tracking.",
            )

        if trip.status in ("scheduled", "upcoming"):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Cannot stop live tracking for a trip that has not started.",
            )

        tracking_repo.purge_all_points_for_trip(db, trip.id)
        session = tracking_repo.lock_session_for_write(db, trip.id)
        if session is None:
            session = TripTrackingSessionModel(
                trip_id=trip.id,
                driver_id=trip.driver_id,
                status="stopped",
                stopped_at=now,
                stop_reason=clean_reason,
                updates_count=0,
                created_at=now,
                updated_at=now,
            )
            db.add(session)
            db.flush()
        elif session.status != "stopped":
            session.status = "stopped"
            session.stopped_at = now
            session.stop_reason = clean_reason
            _clear_session_coordinates(session)
            session.updated_at = now

    route_progress_store.clear_trip(trip_id)
    reloaded_trip = booking_repo.get_trip_with_details(db, trip_id)
    assert reloaded_trip is not None
    reloaded_session = tracking_repo.get_session_by_trip_id(db, trip_id)
    state = serialize_tracking_state(
        db,
        reloaded_trip,
        reloaded_session,
        now_utc=now,
        message="Live GPS tracking stopped and buffered points purged.",
    )
    safe_record_tracking_event(
        event_name="tracking_session_stopped",
        category="cleanup",
        severity="info",
        trip_id=trip_id,
        participant_role="admin" if is_admin else "driver",
        detail_summary="Live tracking session explicitly stopped and points purged.",
    )
    tracking_ws_manager.publish_state_nonblocking(
        "tracking.terminated",
        state,
        close_after=True,
        close_code=WS_CLOSE_NORMAL,
        close_reason=clean_reason,
    )
    return state


def ingest_driver_location(
    db: Session,
    current_user: UserModel,
    trip_id: str,
    payload: LocationUpdateRequest,
    now_utc: Optional[datetime] = None,
) -> TripTrackingStateResponse:
    now = _as_utc(now_utc) or datetime.now(timezone.utc)
    caller_id = str(current_user.id)
    recorded_at = _as_utc(payload.recorded_at)
    assert recorded_at is not None

    if (recorded_at - now).total_seconds() > MAX_FUTURE_SKEW_SECONDS:
        safe_record_tracking_event(
            event_name="tracking_location_rejected",
            category="ingestion",
            severity="warning",
            reason_code="invalid_timestamp",
            trip_id=trip_id,
            participant_role="driver",
            detail_summary="Rejected location update: future timestamp skew > 60s.",
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Location timestamp cannot be more than 60 seconds in the future.",
        )

    if (now - recorded_at).total_seconds() > STALE_INGESTION_MAX_AGE_SECONDS:
        safe_record_tracking_event(
            event_name="tracking_location_rejected",
            category="ingestion",
            severity="warning",
            reason_code="invalid_timestamp",
            trip_id=trip_id,
            participant_role="driver",
            detail_summary="Rejected location update: stale timestamp > 120s.",
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Stale location update rejected: timestamp exceeds maximum ingestion age.",
        )

    with booking_repo.atomic_write_transaction(db):
        trip = booking_repo.lock_trip_for_write(db, trip_id)
        if not trip:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Shared trip not found.",
            )

        try:
            _verify_driver_can_track_trip(trip, caller_id)
        except HTTPException as exc:
            safe_record_tracking_event(
                event_name="tracking_location_rejected",
                category="ingestion",
                severity="warning",
                reason_code=(
                    "authorization_failure"
                    if exc.status_code == 403
                    else "lifecycle_rejected"
                ),
                trip_id=trip_id,
                participant_role="driver",
                detail_summary=str(exc.detail),
            )
            raise

        if trip.status != "in_progress":
            safe_record_tracking_event(
                event_name="tracking_location_rejected",
                category="ingestion",
                severity="warning",
                reason_code="lifecycle_rejected",
                trip_id=trip_id,
                participant_role="driver",
                detail_summary=f"Blocked location update for trip status '{trip.status}'.",
            )
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"Location updates are blocked when trip status is '{trip.status}'."
                ),
            )

        session = tracking_repo.lock_session_for_write(db, trip.id)
        if not session or session.status != "active":
            current_state = session.status if session else "not_started"
            safe_record_tracking_event(
                event_name="tracking_location_rejected",
                category="ingestion",
                severity="warning",
                reason_code="lifecycle_rejected",
                trip_id=trip_id,
                participant_role="driver",
                detail_summary=f"Blocked location update for tracking state '{current_state}'.",
            )
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"Tracking session must be 'active' to ingest updates "
                    f"(current state: '{current_state}')."
                ),
            )

        last_rcv = _as_utc(session.last_received_at)
        if last_rcv is not None and (now - last_rcv).total_seconds() < MIN_UPDATE_INTERVAL_SECONDS:
            safe_record_tracking_event(
                event_name="tracking_location_rejected",
                category="ingestion",
                severity="warning",
                reason_code="rate_limited",
                trip_id=trip_id,
                participant_role="driver",
                detail_summary="Rate-limited GPS update (< 2s interval).",
            )
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Location updates are rate-limited; wait before submitting the next coordinate.",
            )

        last_rec = _as_utc(session.last_recorded_at)
        if last_rec is not None:
            if recorded_at <= last_rec:
                safe_record_tracking_event(
                    event_name="tracking_location_rejected",
                    category="ingestion",
                    severity="warning",
                    reason_code="duplicate_update"
                    if recorded_at == last_rec
                    else "invalid_timestamp",
                    trip_id=trip_id,
                    participant_role="driver",
                    detail_summary="Rejected duplicate or out-of-order location timestamp.",
                )
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Duplicate or out-of-order location timestamp rejected.",
                )
            if (
                session.last_latitude is not None
                and session.last_longitude is not None
            ):
                jump_km = haversine_distance(
                    float(session.last_latitude),
                    float(session.last_longitude),
                    float(payload.latitude),
                    float(payload.longitude),
                )
                dt_sec = max(1.0, (recorded_at - last_rec).total_seconds())
                implied_speed_mps = (jump_km * 1000.0) / dt_sec
                if (
                    jump_km > MIN_JUMP_DISTANCE_FOR_SPEED_CHECK_KM
                    and implied_speed_mps > MAX_IMPLAUSIBLE_SPEED_MPS
                ):
                    safe_record_tracking_event(
                        event_name="tracking_location_rejected",
                        category="ingestion",
                        severity="warning",
                        reason_code="gps_jump_rejected",
                        trip_id=trip_id,
                        participant_role="driver",
                        detail_summary="Rejected implausible coordinate jump (> 2 km and > 65 m/s).",
                    )
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail="Location update rejected due to implausible coordinate jump.",
                    )

        session.last_latitude = float(payload.latitude)
        session.last_longitude = float(payload.longitude)
        session.last_accuracy_m = payload.accuracy_m
        session.last_heading_deg = payload.heading_deg
        session.last_speed_mps = payload.speed_mps
        session.last_recorded_at = recorded_at
        session.last_received_at = now
        session.updates_count = int(session.updates_count or 0) + 1
        session.updated_at = now

        db.add(
            TripLocationPointModel(
                session_id=session.id,
                trip_id=trip.id,
                driver_id=trip.driver_id,
                latitude=float(payload.latitude),
                longitude=float(payload.longitude),
                accuracy_m=payload.accuracy_m,
                heading_deg=payload.heading_deg,
                speed_mps=payload.speed_mps,
                recorded_at=recorded_at,
                received_at=now,
            )
        )
        db.flush()
        tracking_repo.prune_points_for_trip(db, trip.id, now)

    reloaded_trip = booking_repo.get_trip_with_details(db, trip_id)
    assert reloaded_trip is not None
    reloaded_session = tracking_repo.get_session_by_trip_id(db, trip_id)

    evaluation: Optional[RouteProgressEvaluation] = None
    runtime_state: Optional[TripRouteRuntimeState] = None
    precomputed_progress: Optional[RouteProgressResponse] = None
    planned_route = _build_planned_route_for_trip(reloaded_trip)
    if planned_route is not None:
        runtime_state = _warm_runtime_state_if_needed(
            db,
            reloaded_trip,
            planned_route,
            up_to_recorded_at_exclusive=recorded_at,
        )
        evaluation = evaluate_route_progress(
            planned_route,
            GpsFixInput(
                latitude=float(payload.latitude),
                longitude=float(payload.longitude),
                recorded_at=recorded_at,
                accuracy_m=payload.accuracy_m,
                speed_mps=payload.speed_mps,
                heading_deg=payload.heading_deg,
            ),
            runtime_state,
            now_utc=now,
            is_stale_or_paused=((now - recorded_at).total_seconds() > FRESHNESS_STALE_SECONDS),
        )
        precomputed_progress = _snapshot_to_response(evaluation.snapshot)

    state = serialize_tracking_state(
        db,
        reloaded_trip,
        reloaded_session,
        now_utc=now,
        precomputed_progress=precomputed_progress,
    )
    safe_record_tracking_event(
        event_name="tracking_location_persisted",
        category="ingestion",
        severity="info",
        trip_id=trip_id,
        participant_role="driver",
        detail_summary=f"Persisted validated GPS fix (#{state.updates_count}).",
        emit_log=False,
    )
    tracking_ws_manager.publish_state_nonblocking("tracking.location", state)

    if evaluation is not None and runtime_state is not None:
        if state.updates_count >= 2:
            if evaluation.deviation_just_confirmed:
                tracking_ws_manager.publish_state_nonblocking("route_deviation", state)
            elif evaluation.recovery_just_confirmed:
                tracking_ws_manager.publish_state_nonblocking("route_recovered", state)
            if evaluation.eta_changed_significantly:
                tracking_ws_manager.publish_state_nonblocking("eta_updated", state)
            elif (
                evaluation.progress_advanced
                and not evaluation.deviation_just_confirmed
                and not evaluation.recovery_just_confirmed
            ):
                tracking_ws_manager.publish_state_nonblocking("route_progress", state)
        _dispatch_route_progress_notifications(
            db, reloaded_trip, evaluation, runtime_state, now
        )

    return state


def safe_revalidate_subscriber(
    db: Session,
    trip_id: str,
    user_id: str,
    reason: str = "Trip booking eligibility changed.",
) -> None:
    """Revoke live tracking WebSocket access if user is no longer an eligible trip participant."""
    try:
        trip = booking_repo.get_trip_with_details(db, trip_id)
        if not trip:
            tracking_ws_manager.revoke_user_nonblocking(
                user_id, trip_id=trip_id, code=WS_CLOSE_FORBIDDEN, reason=reason
            )
            return
        user = db.query(UserModel).filter(UserModel.id == user_id).first()
        is_admin = bool(user and getattr(user, "role", "commuter") == "admin")
        is_driver = bool(trip.driver and trip.driver.user_id == user_id)
        is_active_pax = tracking_repo.has_active_passenger_booking(db, trip.id, user_id)
        if not (is_admin or is_driver or is_active_pax):
            tracking_ws_manager.revoke_user_nonblocking(
                user_id, trip_id=trip_id, code=WS_CLOSE_FORBIDDEN, reason=reason
            )
    except Exception as exc:
        print(f"Non-blocking subscriber revalidation skipped: {type(exc).__name__}")


def safe_revoke_user_tracking(
    user_id: str,
    reason: str = "Live tracking authorization revoked.",
) -> None:
    """Disconnect all active tracking WebSockets for a suspended or revoked user."""
    try:
        tracking_ws_manager.revoke_user_nonblocking(
            user_id,
            code=WS_CLOSE_FORBIDDEN,
            reason=reason,
        )
    except Exception as exc:
        print(f"Non-blocking user tracking revocation skipped: {type(exc).__name__}")


def get_trip_tracking_state(
    db: Session,
    current_user: UserModel,
    trip_id: str,
    now_utc: Optional[datetime] = None,
) -> TripTrackingStateResponse:
    """
    Authorized trip-scoped tracking retrieval:
    - Admin (`role == 'admin'`)
    - Assigned trip driver (`trip.driver.user_id == current_user.id`)
    - Active booking passenger (`status IN ('confirmed', 'boarded')`)
    Terminal or inactive sessions strictly omit coordinate payloads (`location=None`).
    """
    now = _as_utc(now_utc) or datetime.now(timezone.utc)
    trip = booking_repo.get_trip_with_details(db, trip_id)
    if not trip:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Shared trip not found.",
        )

    caller_id = str(current_user.id)
    is_admin = getattr(current_user, "role", "commuter") == "admin"
    is_driver_owner = bool(
        trip.driver
        and trip.driver.user_id == caller_id
        and trip.driver.status == "active"
        and trip.driver.verification_status == "verified"
    )
    is_active_passenger = tracking_repo.has_active_passenger_booking(db, trip.id, caller_id)

    if not (is_admin or is_driver_owner or is_active_passenger):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access forbidden: live tracking is restricted to active trip participants, the assigned driver, or administrators.",
        )

    session = tracking_repo.get_session_by_trip_id(db, trip.id)
    # Opportunistically clean buffered breadcrumbs if trip already terminated
    if trip.status in ("completed", "cancelled"):
        purged = tracking_repo.purge_all_points_for_trip(db, trip.id)
        if purged > 0:
            db.commit()

    return serialize_tracking_state(db, trip, session, now_utc=now)
