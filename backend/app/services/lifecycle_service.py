"""
Explicit Lifecycle Transition Validation & Shared Trip Execution Service (Day 6 Phase 2D).

Defines canonical allowed state graphs across `TripModel`, `TripBookingModel`,
`RideRequestModel`, and `MatchOfferModel`, rejecting illegal or backward transitions.
"""

from datetime import datetime, timezone
from typing import Dict, List, Optional, Set, Tuple
import uuid

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from ..models import (
    DriverModel,
    FleetApprovalLogModel,
    MatchOfferModel,
    RideRequestModel,
    TripBookingModel,
    TripModel,
    TripStopModel,
    UserModel,
)
from ..repositories import booking_repo
from . import notification_service, tracking_service
from .ride_request_service import ensure_utc


ALLOWED_TRIP_TRANSITIONS: Dict[str, Set[str]] = {
    "scheduled": {"upcoming", "in_progress", "cancelled"},
    "upcoming": {"in_progress", "completed", "cancelled"},
    "in_progress": {"completed"},
    "completed": set(),
    "cancelled": set(),
}

ALLOWED_BOOKING_TRANSITIONS: Dict[str, Set[str]] = {
    "pending": {"confirmed", "cancelled"},
    "confirmed": {"boarded", "completed", "cancelled"},
    "boarded": {"completed"},
    "completed": set(),
    "cancelled": set(),
}

ALLOWED_REQUEST_TRANSITIONS: Dict[str, Set[str]] = {
    "active": {"matched", "cancelled", "expired"},
    "matched": {"cancelled"},
    "cancelled": set(),
    "expired": set(),
}

ALLOWED_OFFER_TRANSITIONS: Dict[str, Set[str]] = {
    "pending": {"accepted", "rejected", "expired", "cancelled"},
    "accepted": {"cancelled"},
    "rejected": set(),
    "expired": set(),
    "cancelled": set(),
}


def validate_transition(
    entity_name: str,
    current_status: str,
    target_status: str,
    transitions: Dict[str, Set[str]],
) -> None:
    """Validate that `current_status -> target_status` is explicitly permitted."""
    allowed = transitions.get(current_status, set())
    if target_status not in allowed:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Illegal {entity_name} state transition: "
                f"cannot move from '{current_status}' to '{target_status}'."
            ),
        )


def transition_trip_status(
    db: Session,
    current_user: UserModel,
    trip_id: str,
    target_status: str,
) -> TripModel:
    """
    Execute an authorized trip lifecycle transition ('in_progress' or 'completed').
    Restricted to the assigned trip driver or administrator.
    """
    caller_id = str(current_user.id)
    is_admin = getattr(current_user, "role", "commuter") == "admin"
    now = datetime.now(timezone.utc)
    notify_driver_uid: str | None = None
    notify_passenger_bookings: List[Tuple[str, str]] = []
    route_label = "Shared trip"

    with booking_repo.atomic_write_transaction(db):
        trip = booking_repo.lock_trip_for_write(db, trip_id)
        if not trip:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Shared trip not found.",
            )

        driver_user_id = trip.driver.user_id if trip.driver else None
        if not is_admin and caller_id != driver_user_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access forbidden: only the assigned driver or administrator may update trip status.",
            )

        if not is_admin and target_status == "in_progress":
            if (
                not trip.driver
                or trip.driver.status != "active"
                or trip.driver.verification_status != "verified"
                or (
                    trip.driver.license_expiry is not None
                    and ensure_utc(trip.driver.license_expiry) <= now
                )
            ):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Cannot start trip while driver account is suspended, unverified, or has an expired license.",
                )
            if (
                not trip.vehicle
                or trip.vehicle.status != "active"
                or trip.vehicle.verification_status != "verified"
            ):
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Cannot start trip unless the assigned vehicle is active and verified.",
                )

        validate_transition("trip", trip.status, target_status, ALLOWED_TRIP_TRANSITIONS)

        notify_driver_uid = str(driver_user_id) if driver_user_id else None
        orig_n = trip.origin_location.name if trip.origin_location else "Origin"
        dest_n = trip.destination_location.name if trip.destination_location else "Destination"
        route_label = f"{orig_n} to {dest_n}"

        if target_status == "in_progress":
            trip.status = "in_progress"
            trip.started_at = now
            # Transition confirmed bookings on active trip to boarded when journey begins
            active_bookings = (
                db.query(TripBookingModel)
                .filter(
                    TripBookingModel.trip_id == trip.id,
                    TripBookingModel.status == "confirmed",
                )
                .all()
            )
            for bk in active_bookings:
                validate_transition("booking", bk.status, "boarded", ALLOWED_BOOKING_TRANSITIONS)
                bk.status = "boarded"
                notify_passenger_bookings.append((str(bk.id), str(bk.user_id)))

        elif target_status == "completed":
            trip.status = "completed"
            if trip.started_at is None:
                trip.started_at = now
            trip.completed_at = now

            active_bookings = (
                db.query(TripBookingModel)
                .filter(
                    TripBookingModel.trip_id == trip.id,
                    TripBookingModel.status.in_(("confirmed", "boarded")),
                )
                .all()
            )
            for bk in active_bookings:
                validate_transition("booking", bk.status, "completed", ALLOWED_BOOKING_TRANSITIONS)
                bk.status = "completed"
                bk.completed_at = now
                notify_passenger_bookings.append((str(bk.id), str(bk.user_id)))

            stops = (
                db.query(TripStopModel)
                .filter(
                    TripStopModel.trip_id == trip.id,
                    TripStopModel.status.in_(("pending", "arrived")),
                )
                .all()
            )
            for st in stops:
                st.status = "completed"
                if st.actual_arrival_at is None:
                    st.actual_arrival_at = now

            if trip.driver is not None:
                trip.driver.total_trips = int(trip.driver.total_trips or 0) + 1

        trip.updated_at = now

    reloaded = booking_repo.get_trip_with_details(db, trip_id)
    if target_status == "in_progress" and reloaded is not None and reloaded.driver_id:
        tracking_service.safe_initialize_trip_tracking(
            db, trip_id, str(reloaded.driver_id), now
        )
    elif target_status == "completed":
        tracking_service.safe_terminate_trip_tracking(
            db, trip_id, reason="Trip completed", now_utc=now
        )
    if target_status in ("in_progress", "completed"):
        event_key = "trip_started" if target_status == "in_progress" else "trip_completed"
        title_txt = "Trip Started" if target_status == "in_progress" else "Trip Completed"
        specs: List[notification_service.PendingNotificationSpec] = []
        if notify_driver_uid:
            specs.append(
                notification_service.PendingNotificationSpec(
                    user_id=notify_driver_uid,
                    category="trip",
                    event_key=event_key,
                    title=title_txt,
                    message=f"Your {route_label} trip status is now '{target_status}'.",
                    related_entity_type="driver_trip",
                    related_entity_id=trip_id,
                    dedupe_key=f"driver_{event_key}:{trip_id}",
                    metadata={"trip_id": trip_id, "status": target_status},
                )
            )
        for bk_id, p_uid in notify_passenger_bookings:
            specs.append(
                notification_service.PendingNotificationSpec(
                    user_id=p_uid,
                    category="trip",
                    event_key=event_key,
                    title=title_txt,
                    message=f"Your shared trip on {route_label} is now '{target_status}'.",
                    related_entity_type="booking",
                    related_entity_id=bk_id,
                    dedupe_key=f"{event_key}_bk:{bk_id}",
                    metadata={"trip_id": trip_id, "status": target_status},
                )
            )
        notification_service.dispatch_safe_batch(db, specs, now)
    return reloaded


def abort_in_progress_trip(
    db: Session,
    current_user: UserModel,
    trip_id: str,
    reason: str,
    mark_vehicle_maintenance: bool = False,
    now_utc: Optional[datetime] = None,
) -> TripModel:
    """
    Safely abort an `in_progress` shared trip (breakdown, emergency, or ops failure).

    Preserves `started_at` and completed stop history, never marks the trip or bookings as
    `completed` or increments `driver.total_trips`, transitions active/boarded bookings cleanly
    to `cancelled` with an audit reason, optionally moves broken-down vehicles to `maintenance`,
    terminates live GPS tracking, and notifies affected participants.
    """
    now = now_utc or datetime.now(timezone.utc)
    clean_reason = (reason or "").strip()
    if len(clean_reason) < 3:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="An abort reason of at least 3 characters is required.",
        )

    caller_id = str(current_user.id)
    is_admin = getattr(current_user, "role", "commuter") == "admin"
    prefix = "Admin aborted in progress" if is_admin else "Aborted in progress"
    audit_reason = f"{prefix}: {clean_reason}"[:255]

    notify_driver_uid: Optional[str] = None
    affected_bk_users: List[Tuple[str, str]] = []
    route_label = "Shared trip"

    with booking_repo.atomic_write_transaction(db):
        trip = booking_repo.lock_trip_for_write(db, trip_id)
        if not trip:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Shared trip not found.",
            )

        driver_user_id = trip.driver.user_id if trip.driver else None
        if not is_admin and caller_id != driver_user_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access forbidden: only the assigned driver or administrator may abort an active trip.",
            )

        if trip.status != "in_progress":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"Only an 'in_progress' trip can be aborted (current status: '{trip.status}')."
                ),
            )

        if trip.driver_id:
            booking_repo.lock_driver_for_write(db, trip.driver_id)
        locked_veh = (
            booking_repo.lock_vehicle_for_write(db, trip.vehicle_id)
            if trip.vehicle_id
            else None
        )

        notify_driver_uid = str(driver_user_id) if driver_user_id else None
        orig_n = trip.origin_location.name if trip.origin_location else "Origin"
        dest_n = (
            trip.destination_location.name
            if trip.destination_location
            else "Destination"
        )
        route_label = f"{orig_n} to {dest_n}"

        active_bookings = booking_repo.list_active_bookings_for_trip(db, trip.id)
        for bk in active_bookings:
            marked = booking_repo.atomically_mark_booking_cancelled(
                db, bk.id, audit_reason, now, allow_boarded=True
            )
            if not marked:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Booking state changed concurrently; retry trip abort.",
                )
            affected_bk_users.append((str(bk.id), str(bk.user_id)))

            if bk.ride_request_id:
                req = (
                    db.query(RideRequestModel)
                    .filter(RideRequestModel.id == bk.ride_request_id)
                    .first()
                )
                if req and req.status == "matched":
                    validate_transition(
                        "request", req.status, "cancelled", ALLOWED_REQUEST_TRANSITIONS
                    )
                    req.status = "cancelled"
                    req.updated_at = now

            if bk.match_offer_id:
                off = (
                    db.query(MatchOfferModel)
                    .filter(MatchOfferModel.id == bk.match_offer_id)
                    .first()
                )
                if off and off.status == "accepted":
                    validate_transition(
                        "offer", off.status, "cancelled", ALLOWED_OFFER_TRANSITIONS
                    )
                    off.status = "cancelled"
                    off.updated_at = now

        # Cancel any lingering pending offers pointing at this trip
        db.query(MatchOfferModel).filter(
            MatchOfferModel.target_trip_id == trip.id,
            MatchOfferModel.status == "pending",
        ).update({"status": "cancelled", "updated_at": now}, synchronize_session=False)

        # Preserve completed stop history; cancel only unfinished stops
        db.query(TripStopModel).filter(
            TripStopModel.trip_id == trip.id,
            TripStopModel.status.in_(("pending", "arrived")),
        ).update({"status": "cancelled", "updated_at": now}, synchronize_session=False)

        if mark_vehicle_maintenance and locked_veh is not None:
            if locked_veh.status not in ("maintenance", "retired"):
                prev_state = f"{locked_veh.status}:{locked_veh.verification_status}"
                locked_veh.status = "maintenance"
                locked_veh.updated_at = now
                db.add(
                    FleetApprovalLogModel(
                        id=str(uuid.uuid4()),
                        entity_type="vehicle",
                        entity_id=locked_veh.id,
                        action="status_changed",
                        previous_status=prev_state,
                        new_status=f"maintenance:{locked_veh.verification_status}",
                        reason=audit_reason,
                        actor_user_id=caller_id,
                        created_at=now,
                    )
                )

        if trip.started_at is None:
            trip.started_at = now
        trip.completed_at = None
        trip.status = "cancelled"
        trip.cancelled_at = now
        trip.cancellation_reason = audit_reason
        trip.seats_booked = 0
        trip.total_pooled_fare_inr = 0
        trip.updated_at = now

    reloaded = booking_repo.get_trip_with_details(db, trip_id)
    assert reloaded is not None
    tracking_service.safe_terminate_trip_tracking(
        db, trip_id, reason="Trip aborted in progress", now_utc=now
    )

    specs: List[notification_service.PendingNotificationSpec] = []
    if notify_driver_uid:
        specs.append(
            notification_service.PendingNotificationSpec(
                user_id=notify_driver_uid,
                category="trip",
                event_key="trip_aborted",
                title="Active Trip Aborted",
                message=f"Your {route_label} trip was aborted in progress ({clean_reason[:150]}).",
                related_entity_type="driver_trip",
                related_entity_id=trip_id,
                dedupe_key=f"trip_aborted_drv:{trip_id}",
                metadata={"trip_id": trip_id, "status": "cancelled", "aborted_in_progress": True},
            )
        )
    for bk_id, p_uid in affected_bk_users:
        specs.append(
            notification_service.PendingNotificationSpec(
                user_id=p_uid,
                category="trip",
                event_key="trip_aborted",
                title="Active Trip Aborted",
                message=f"Your in-progress trip on {route_label} was aborted ({clean_reason[:150]}).",
                related_entity_type="booking",
                related_entity_id=bk_id,
                dedupe_key=f"trip_aborted_bk:{bk_id}",
                metadata={"trip_id": trip_id, "status": "cancelled", "aborted_in_progress": True},
            )
        )
    notification_service.dispatch_safe_batch(db, specs, now)
    return reloaded
