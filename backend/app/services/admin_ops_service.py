"""
Admin Operations Service (Day 8 Phase 4A).
Provides normalized DB analytics, trip supervision & lifecycle cancellation,
user account management (suspend/reactivate with security boundaries),
and redacted booking/match-offer oversight.
"""

from datetime import date, datetime, timezone
from typing import Dict, List, Optional

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from ..models import (
    MatchOfferModel,
    RideRequestModel,
    TripBookingModel,
    TripModel,
    TripStopModel,
    UserModel,
)
from ..sms import mask_phone_number
from ..repositories import admin_ops_repo, booking_repo, fleet_repo, match_offer_repo
from ..schemas_normalized import TripStopPublicResponse
from ..schemas_phase3c import compute_driver_approval_state
from ..schemas_phase4a import (
    AdminBookingOversightResponse,
    AdminBookingsCountsBrief,
    AdminDriverSummaryBrief,
    AdminMatchOfferOversightResponse,
    AdminPlatformAnalyticsResponse,
    AdminTripBookingOversightItem,
    AdminTripDetailResponse,
    AdminTripSummaryResponse,
    AdminUserDriverSummary,
    AdminUserItemResponse,
    AdminVehicleSummaryBrief,
    PaginatedAdminBookingsResponse,
    PaginatedAdminMatchOffersResponse,
    PaginatedAdminTripsResponse,
    PaginatedAdminUsersResponse,
    StatusCountItem,
)
from . import notification_service, tracking_service
from .booking_service import _driver_display_name
from .lifecycle_service import (
    ALLOWED_BOOKING_TRANSITIONS,
    ALLOWED_OFFER_TRANSITIONS,
    ALLOWED_REQUEST_TRANSITIONS,
    ALLOWED_TRIP_TRANSITIONS,
    abort_in_progress_trip,
    validate_transition,
)
from .ride_request_service import ensure_utc


VALID_USER_ROLES = {"commuter", "driver", "admin"}
VALID_BOOKING_STATUSES = {"pending", "confirmed", "boarded", "completed", "cancelled"}


def mask_email(email: str) -> str:
    """Mask email local-part cleanly (`ananya@domain.com` -> `an***@domain.com`)."""
    cleaned = (email or "").strip()
    if "@" not in cleaned:
        return "***"
    local, domain = cleaned.split("@", 1)
    prefix = local[:2] if len(local) >= 2 else (local[:1] or "*")
    return f"{prefix}***@{domain}"


def _short_user_label(prefix: str, user_id: Optional[str]) -> str:
    if not user_id:
        return prefix
    tail = str(user_id)[-6:]
    return f"{prefix} #{tail}"


def get_platform_analytics(
    db: Session,
    now_utc: Optional[datetime] = None,
) -> AdminPlatformAnalyticsResponse:
    """Aggregate normalized platform metrics accurately from SQL tables."""
    now = now_utc or datetime.now(timezone.utc)
    agg = admin_ops_repo.fetch_platform_analytics_aggregates(db, now)

    total_users = 0
    total_passengers = 0
    total_drivers_role = 0
    total_admins = 0
    active_users = 0
    suspended_users = 0
    for role_val, is_active_val, cnt in agg["user_rows"]:
        c = int(cnt or 0)
        total_users += c
        if role_val == "admin":
            total_admins += c
        elif role_val == "driver":
            total_drivers_role += c
        else:
            total_passengers += c
        if is_active_val:
            active_users += c
        else:
            suspended_users += c

    total_driver_profiles = 0
    approved_drivers = 0
    pending_drivers = 0
    rejected_drivers = 0
    suspended_drivers = 0
    for st, ver, cnt in agg["driver_rows"]:
        c = int(cnt or 0)
        total_driver_profiles += c
        state = compute_driver_approval_state(st, ver)
        if state == "suspended":
            suspended_drivers += c
        elif state == "rejected":
            rejected_drivers += c
        elif state in ("approved", "inactive"):
            approved_drivers += c
        else:
            pending_drivers += c

    total_vehicles = 0
    approved_vehicles = 0
    pending_vehicles = 0
    rejected_vehicles = 0
    active_vehicles = 0
    for st, ver, cnt in agg["vehicle_rows"]:
        c = int(cnt or 0)
        total_vehicles += c
        if ver == "verified":
            approved_vehicles += c
            if st == "active":
                active_vehicles += c
        elif ver == "rejected":
            rejected_vehicles += c
        else:
            pending_vehicles += c

    trip_counts: Dict[str, int] = {
        "scheduled": 0,
        "upcoming": 0,
        "in_progress": 0,
        "completed": 0,
        "cancelled": 0,
    }
    total_seats_capacity = 0
    total_seats_booked = 0
    total_pooled_fare_inr = 0
    for st, cnt, sum_cap, sum_booked, sum_fare in agg["trip_rows"]:
        c = int(cnt or 0)
        trip_counts[st] = trip_counts.get(st, 0) + c
        if st != "cancelled":
            total_seats_capacity += int(sum_cap or 0)
        if st in ("scheduled", "upcoming", "in_progress"):
            total_seats_booked += int(sum_booked or 0)
        if st in ("scheduled", "upcoming", "in_progress", "completed"):
            total_pooled_fare_inr += int(sum_fare or 0)

    total_trips = sum(trip_counts.values())
    upcoming_trips = trip_counts["scheduled"] + trip_counts["upcoming"]
    active_trips = trip_counts["in_progress"]
    completed_trips = trip_counts["completed"]
    cancelled_trips = trip_counts["cancelled"]

    occupancy_pct = (
        round((total_seats_booked / total_seats_capacity) * 100.0, 1)
        if total_seats_capacity > 0
        else 0.0
    )

    bk_counts: Dict[str, int] = {k: 0 for k in VALID_BOOKING_STATUSES}
    total_savings_inr = 0
    for st, cnt, sum_sav in agg["booking_rows"]:
        c = int(cnt or 0)
        bk_counts[st] = bk_counts.get(st, 0) + c
        if st in ("confirmed", "boarded", "completed"):
            total_savings_inr += int(sum_sav or 0)

    total_bookings = sum(bk_counts.values())

    req_counts = {st: int(cnt or 0) for st, cnt in agg["req_rows"]}
    total_requests = sum(req_counts.values())

    offer_counts = {st: int(cnt or 0) for st, cnt in agg["offer_rows"]}
    total_offers = sum(offer_counts.values())

    return AdminPlatformAnalyticsResponse(
        total_users=total_users,
        total_passenger_accounts=total_passengers,
        total_driver_accounts=total_drivers_role,
        total_admin_accounts=total_admins,
        active_users=active_users,
        suspended_users=suspended_users,
        total_driver_profiles=total_driver_profiles,
        approved_drivers=approved_drivers,
        pending_driver_approvals=pending_drivers,
        rejected_drivers=rejected_drivers,
        suspended_drivers=suspended_drivers,
        rejected_or_suspended_drivers=rejected_drivers + suspended_drivers,
        total_vehicles=total_vehicles,
        approved_vehicles=approved_vehicles,
        pending_vehicle_verifications=pending_vehicles,
        rejected_vehicles=rejected_vehicles,
        active_vehicles=active_vehicles,
        total_published_trips=total_trips,
        upcoming_trips=upcoming_trips,
        active_trips=active_trips,
        completed_trips=completed_trips,
        cancelled_trips=cancelled_trips,
        total_bookings=total_bookings,
        confirmed_bookings=bk_counts["confirmed"],
        boarded_bookings=bk_counts["boarded"],
        completed_bookings=bk_counts["completed"],
        cancelled_bookings=bk_counts["cancelled"],
        total_ride_requests=total_requests,
        active_ride_requests=req_counts.get("active", 0),
        matched_ride_requests=req_counts.get("matched", 0),
        total_match_offers=total_offers,
        pending_match_offers=offer_counts.get("pending", 0),
        accepted_match_offers=offer_counts.get("accepted", 0),
        expired_match_offers=offer_counts.get("expired", 0),
        total_seats_capacity=total_seats_capacity,
        total_seats_booked=total_seats_booked,
        occupancy_rate_pct=occupancy_pct,
        total_pooled_fare_inr=total_pooled_fare_inr,
        total_passenger_savings_inr=total_savings_inr,
        trips_by_status=[
            StatusCountItem(status="upcoming", count=upcoming_trips),
            StatusCountItem(status="in_progress", count=active_trips),
            StatusCountItem(status="completed", count=completed_trips),
            StatusCountItem(status="cancelled", count=cancelled_trips),
        ],
        bookings_by_status=[
            StatusCountItem(status="confirmed", count=bk_counts["confirmed"]),
            StatusCountItem(status="boarded", count=bk_counts["boarded"]),
            StatusCountItem(status="completed", count=bk_counts["completed"]),
            StatusCountItem(status="cancelled", count=bk_counts["cancelled"]),
        ],
        generated_at=now,
    )


def _serialize_admin_trip_summary(trip: TripModel) -> AdminTripSummaryResponse:
    drv = trip.driver
    veh = trip.vehicle
    drv_state = (
        compute_driver_approval_state(drv.status, drv.verification_status)
        if drv
        else "pending"
    )
    seat_cap = int(trip.seat_capacity or 0)
    seats_bk = int(trip.seats_booked or 0)
    occ_pct = round((seats_bk / seat_cap) * 100.0, 1) if seat_cap > 0 else 0.0

    bks = list(trip.bookings or [])
    confirmed_c = sum(1 for b in bks if b.status == "confirmed")
    boarded_c = sum(1 for b in bks if b.status == "boarded")
    pending_c = sum(1 for b in bks if b.status == "pending")
    completed_c = sum(1 for b in bks if b.status == "completed")
    cancelled_c = sum(1 for b in bks if b.status == "cancelled")

    is_drv_pub = any(
        st.stop_type == "waypoint" and st.booking_id is None
        for st in (trip.stops or [])
    )

    return AdminTripSummaryResponse(
        id=trip.id,
        status=trip.status,
        scheduled_departure_at=trip.scheduled_departure_at,
        estimated_arrival_at=trip.estimated_arrival_at,
        started_at=trip.started_at,
        completed_at=trip.completed_at,
        cancelled_at=trip.cancelled_at,
        cancellation_reason=trip.cancellation_reason,
        origin_name=trip.origin_location.name if trip.origin_location else None,
        destination_name=(
            trip.destination_location.name if trip.destination_location else None
        ),
        is_driver_published=is_drv_pub,
        seat_capacity=seat_cap,
        seats_booked=seats_bk,
        available_seats=max(0, seat_cap - seats_bk),
        occupancy_pct=occ_pct,
        total_distance_km=float(trip.total_distance_km or 0.0),
        total_duration_min=int(trip.total_duration_min or 0),
        total_pooled_fare_inr=int(trip.total_pooled_fare_inr or 0),
        driver_summary=AdminDriverSummaryBrief(
            id=drv.id if drv else "",
            display_name=_driver_display_name(drv.user if drv else None),
            status=drv.status if drv else "unknown",
            verification_status=drv.verification_status if drv else "unverified",
            approval_state=drv_state,
            rating=float(drv.rating) if drv else 5.0,
        ),
        vehicle_summary=AdminVehicleSummaryBrief(
            id=veh.id if veh else "",
            category=veh.category if veh else "Sedan",
            make_model=veh.make_model if veh else "Unassigned",
            status=veh.status if veh else "inactive",
            verification_status=veh.verification_status if veh else "pending",
            passenger_seat_capacity=int(veh.passenger_seat_capacity) if veh else seat_cap,
            luggage_capacity=int(veh.luggage_capacity) if veh else 0,
            wheelchair_accessible=bool(veh.wheelchair_accessible) if veh else False,
        ),
        bookings_summary=AdminBookingsCountsBrief(
            total_count=len(bks),
            active_count=pending_c + confirmed_c + boarded_c,
            confirmed_count=confirmed_c,
            boarded_count=boarded_c,
            completed_count=completed_c,
            cancelled_count=cancelled_c,
        ),
        created_at=trip.created_at,
        updated_at=trip.updated_at,
    )


def _serialize_admin_trip_detail(trip: TripModel) -> AdminTripDetailResponse:
    summary = _serialize_admin_trip_summary(trip)
    ordered_stops = sorted(trip.stops or [], key=lambda s: s.sequence_order)
    stops_resp = [
        TripStopPublicResponse(
            id=st.id,
            sequence_order=int(st.sequence_order),
            stop_type=st.stop_type,
            location_name=st.location_name,
            latitude=float(st.latitude),
            longitude=float(st.longitude),
            estimated_arrival_at=st.estimated_arrival_at,
            actual_arrival_at=st.actual_arrival_at,
            status=st.status,
            is_own_stop=False,
        )
        for st in ordered_stops
    ]
    bookings_resp = []
    for bk in sorted(trip.bookings or [], key=lambda b: b.created_at):
        p_name = (
            bk.ride_request.pickup_location.name
            if bk.ride_request and bk.ride_request.pickup_location
            else None
        )
        d_name = (
            bk.ride_request.drop_location.name
            if bk.ride_request and bk.ride_request.drop_location
            else None
        )
        bookings_resp.append(
            AdminTripBookingOversightItem(
                id=bk.id,
                passenger_label=_short_user_label("Passenger", bk.user_id),
                status=bk.status,
                seats_allocated=int(bk.seats_allocated),
                solo_fare_inr=int(bk.solo_fare_inr),
                pooled_fare_inr=int(bk.pooled_fare_inr),
                savings_amount_inr=int(bk.savings_amount_inr),
                pickup_name=p_name,
                drop_name=d_name,
                cancellation_reason=bk.cancellation_reason,
                cancelled_at=bk.cancelled_at,
                completed_at=bk.completed_at,
                created_at=bk.created_at,
            )
        )

    return AdminTripDetailResponse(
        **summary.model_dump(),
        driver_notes=trip.driver_notes,
        stops=stops_resp,
        bookings=bookings_resp,
    )


def list_admin_trips(
    db: Session,
    status_filter: Optional[str] = None,
    departure_date: Optional[date] = None,
    q: Optional[str] = None,
    limit: int = 20,
    offset: int = 0,
) -> PaginatedAdminTripsResponse:
    if status_filter and status_filter not in ALLOWED_TRIP_TRANSITIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid trip status filter '{status_filter}'.",
        )
    cleaned_q = admin_ops_repo.sanitize_search_query(q)
    items, total = admin_ops_repo.list_admin_trips(
        db=db,
        status_filter=status_filter,
        departure_date=departure_date,
        q=cleaned_q,
        limit=limit,
        offset=offset,
    )
    return PaginatedAdminTripsResponse(
        items=[_serialize_admin_trip_summary(tr) for tr in items],
        total=total,
        limit=limit,
        offset=offset,
    )


def get_admin_trip_detail(db: Session, trip_id: str) -> AdminTripDetailResponse:
    trip = booking_repo.get_trip_with_details(db, trip_id)
    if not trip:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Shared trip not found.",
        )
    return _serialize_admin_trip_detail(trip)


def admin_cancel_trip(
    db: Session,
    admin_user: UserModel,
    trip_id: str,
    reason: str,
    now_utc: Optional[datetime] = None,
) -> AdminTripDetailResponse:
    """
    Transactionally cancel an upcoming/scheduled shared trip as an administrator.
    Validates lifecycle state machine, releases booking seats via atomic SQL checks,
    propagates cancellations to bookings/requests/offers/stops, and preserves history.
    """
    now = now_utc or datetime.now(timezone.utc)
    clean_reason = reason.strip()
    if len(clean_reason) < 3:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A cancellation reason of at least 3 characters is required.",
        )
    audit_reason = f"Admin cancelled: {clean_reason}"[:255]
    notify_driver_uid: Optional[str] = None
    route_label = "Shared trip"
    cancelled_bk_users: List[tuple] = []

    with booking_repo.atomic_write_transaction(db):
        locked = booking_repo.lock_trip_for_write(db, trip_id)
        if not locked:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Shared trip not found.",
            )

        validate_transition("trip", locked.status, "cancelled", ALLOWED_TRIP_TRANSITIONS)
        notify_driver_uid = (
            str(locked.driver.user_id)
            if locked.driver and locked.driver.user_id
            else None
        )
        orig_n = locked.origin_location.name if locked.origin_location else "Origin"
        dest_n = (
            locked.destination_location.name
            if locked.destination_location
            else "Destination"
        )
        route_label = f"{orig_n} to {dest_n}"

        active_bookings = booking_repo.list_active_bookings_for_trip(db, locked.id)
        for bk in active_bookings:
            validate_transition("booking", bk.status, "cancelled", ALLOWED_BOOKING_TRANSITIONS)
            marked = booking_repo.atomically_mark_booking_cancelled(
                db, bk.id, audit_reason, now
            )
            if not marked:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Booking state changed concurrently; retry cancellation.",
                )
            released = booking_repo.atomically_release_trip_seats(
                db, locked.id, int(bk.seats_allocated), now
            )
            if not released:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Seat release failed consistency check.",
                )
            cancelled_bk_users.append((str(bk.id), str(bk.user_id)))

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

        # Expire or cancel pending offers referencing this trip
        db.query(MatchOfferModel).filter(
            MatchOfferModel.target_trip_id == locked.id,
            MatchOfferModel.status == "pending",
        ).update({"status": "cancelled", "updated_at": now}, synchronize_session=False)

        # Mark active stops cancelled while retaining historical rows cleanly
        db.query(TripStopModel).filter(
            TripStopModel.trip_id == locked.id,
            TripStopModel.status.in_(("pending", "arrived")),
        ).update({"status": "cancelled", "updated_at": now}, synchronize_session=False)

        db.refresh(locked)
        locked.status = "cancelled"
        locked.cancelled_at = now
        locked.cancellation_reason = audit_reason
        locked.total_pooled_fare_inr = 0
        locked.updated_at = now

    reloaded = booking_repo.get_trip_with_details(db, trip_id)
    assert reloaded is not None
    tracking_service.safe_terminate_trip_tracking(
        db, trip_id, reason="Trip cancelled by administrator", now_utc=now
    )
    specs: List[notification_service.PendingNotificationSpec] = []
    if notify_driver_uid:
        specs.append(
            notification_service.PendingNotificationSpec(
                user_id=notify_driver_uid,
                category="trip",
                event_key="trip_cancelled",
                title="Trip Cancelled by Administrator",
                message=f"Your {route_label} trip was cancelled by ops ({clean_reason[:150]}).",
                related_entity_type="driver_trip",
                related_entity_id=trip_id,
                dedupe_key=f"driver_trip_admin_cancel:{trip_id}",
                metadata={"trip_id": trip_id, "status": "cancelled"},
            )
        )
    for bk_id, p_uid in cancelled_bk_users:
        specs.append(
            notification_service.PendingNotificationSpec(
                user_id=p_uid,
                category="trip",
                event_key="trip_cancelled",
                title="Trip Cancelled by Operations",
                message=f"Your shared trip on {route_label} was cancelled ({clean_reason[:150]}).",
                related_entity_type="booking",
                related_entity_id=bk_id,
                dedupe_key=f"trip_cancelled_bk:{bk_id}",
                metadata={"trip_id": trip_id, "status": "cancelled"},
            )
        )
    notification_service.dispatch_safe_batch(db, specs, now)
    return _serialize_admin_trip_detail(reloaded)


def admin_abort_trip(
    db: Session,
    admin_user: UserModel,
    trip_id: str,
    reason: str,
    mark_vehicle_maintenance: bool = False,
    now_utc: Optional[datetime] = None,
) -> AdminTripDetailResponse:
    """Transactionally abort an `in_progress` trip as an administrator."""
    reloaded = abort_in_progress_trip(
        db=db,
        current_user=admin_user,
        trip_id=trip_id,
        reason=reason,
        mark_vehicle_maintenance=mark_vehicle_maintenance,
        now_utc=now_utc,
    )
    return _serialize_admin_trip_detail(reloaded)


def _serialize_admin_user(
    u: UserModel,
    req_count: int = 0,
    bk_count: int = 0,
) -> AdminUserItemResponse:
    drv = u.driver_profile
    drv_summary = None
    if drv is not None:
        drv_summary = AdminUserDriverSummary(
            id=drv.id,
            status=drv.status,
            verification_status=drv.verification_status,
            approval_state=compute_driver_approval_state(
                drv.status, drv.verification_status
            ),
            rating=float(drv.rating or 5.0),
            total_trips=int(drv.total_trips or 0),
            vehicles_count=len(drv.vehicles or []),
        )

    is_active_flag = bool(getattr(u, "is_active", True))
    if not is_active_flag:
        acc_status = "suspended"
    elif not bool(u.is_verified):
        acc_status = "unverified"
    else:
        acc_status = "active"

    return AdminUserItemResponse(
        id=str(u.id),
        full_name=u.full_name,
        email_masked=(
            mask_email(u.email)
            if u.email
            else mask_phone_number(getattr(u, "phone", None))
        ),
        role=getattr(u, "role", "commuter") or "commuter",
        is_verified=bool(u.is_verified),
        is_active=is_active_flag,
        account_status=acc_status,
        suspended_at=getattr(u, "suspended_at", None),
        suspension_reason=getattr(u, "suspension_reason", None),
        created_at=u.created_at,
        ride_requests_count=int(req_count),
        bookings_count=int(bk_count),
        driver_profile=drv_summary,
    )


def list_admin_users(
    db: Session,
    role_filter: Optional[str] = None,
    is_active_filter: Optional[bool] = None,
    q: Optional[str] = None,
    limit: int = 20,
    offset: int = 0,
) -> PaginatedAdminUsersResponse:
    if role_filter and role_filter not in VALID_USER_ROLES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid role filter '{role_filter}'. Allowed: commuter, driver, admin.",
        )
    cleaned_q = admin_ops_repo.sanitize_search_query(q)
    users, counts, total = admin_ops_repo.list_admin_users(
        db=db,
        role_filter=role_filter,
        is_active_filter=is_active_filter,
        q=cleaned_q,
        limit=limit,
        offset=offset,
    )
    return PaginatedAdminUsersResponse(
        items=[
            _serialize_admin_user(u, *counts.get(str(u.id), (0, 0)))
            for u in users
        ],
        total=total,
        limit=limit,
        offset=offset,
    )


def _get_user_with_counts(db: Session, user_id: str) -> AdminUserItemResponse:
    u = db.query(UserModel).filter(UserModel.id == user_id).first()
    if not u:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User account not found.",
        )
    req_c = (
        db.query(RideRequestModel).filter(RideRequestModel.user_id == user_id).count()
    )
    bk_c = (
        db.query(TripBookingModel).filter(TripBookingModel.user_id == user_id).count()
    )
    return _serialize_admin_user(u, req_c, bk_c)


def suspend_user_account(
    db: Session,
    admin_user: UserModel,
    target_user_id: str,
    reason: str,
    now_utc: Optional[datetime] = None,
) -> AdminUserItemResponse:
    now = now_utc or datetime.now(timezone.utc)
    admin_id = str(admin_user.id)

    if target_user_id == admin_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrators cannot suspend their own account.",
        )

    clean_reason = reason.strip()
    if len(clean_reason) < 3:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A suspension reason of at least 3 characters is required.",
        )

    with booking_repo.atomic_write_transaction(db):
        target = db.query(UserModel).filter(UserModel.id == target_user_id).first()
        if not target:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="User account not found.",
            )
        if getattr(target, "role", "commuter") == "admin":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Administrator accounts cannot be suspended via user operations.",
            )
        if not bool(getattr(target, "is_active", True)):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="User account is already suspended.",
            )

        if target.driver_profile is not None:
            in_prog = (
                db.query(TripModel.id)
                .filter(
                    TripModel.driver_id == target.driver_profile.id,
                    TripModel.status == "in_progress",
                )
                .first()
            )
            if in_prog is not None:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Cannot suspend driver user while serving an in-progress trip.",
                )

        target.is_active = False
        target.token_version = int(getattr(target, "token_version", 1) or 1) + 1
        target.suspended_at = now
        target.suspension_reason = clean_reason[:255]
        target.suspended_by_user_id = admin_id

    # Cleanly mark pending offers referencing this newly suspended user expired
    match_offer_repo.expire_stale_offers(db, now)
    tracking_service.safe_revoke_user_tracking(
        target_user_id,
        reason="Account suspended by administrator.",
    )
    notification_service.dispatch_safe_batch(
        db,
        [
            notification_service.PendingNotificationSpec(
                user_id=target_user_id,
                category="account",
                event_key="account_suspended",
                title="Account Suspended",
                message=f"Your Rovana account was suspended by an administrator ({clean_reason[:160]}).",
                related_entity_type="account",
                related_entity_id=target_user_id,
                dedupe_key=f"acct_susp:{target_user_id}:{int(now.timestamp() * 1000)}",
                metadata={"account_status": "suspended"},
            )
        ],
        now,
    )
    return _get_user_with_counts(db, target_user_id)


def reactivate_user_account(
    db: Session,
    admin_user: UserModel,
    target_user_id: str,
    note: Optional[str] = None,
) -> AdminUserItemResponse:
    admin_id = str(admin_user.id)
    now = datetime.now(timezone.utc)
    if target_user_id == admin_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrators cannot perform self-reactivation.",
        )

    with booking_repo.atomic_write_transaction(db):
        target = db.query(UserModel).filter(UserModel.id == target_user_id).first()
        if not target:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="User account not found.",
            )
        if bool(getattr(target, "is_active", True)):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="User account is already active.",
            )
        target.is_active = True
        target.suspended_at = None
        target.suspension_reason = None
        target.suspended_by_user_id = None

    notification_service.dispatch_safe_batch(
        db,
        [
            notification_service.PendingNotificationSpec(
                user_id=target_user_id,
                category="account",
                event_key="account_reactivated",
                title="Account Reactivated",
                message="Your Rovana account has been reactivated by an administrator.",
                related_entity_type="account",
                related_entity_id=target_user_id,
                dedupe_key=f"acct_react:{target_user_id}:{int(now.timestamp() * 1000)}",
                metadata={"account_status": "active"},
            )
        ],
        now,
    )
    return _get_user_with_counts(db, target_user_id)


def list_admin_bookings(
    db: Session,
    status_filter: Optional[str] = None,
    trip_id_filter: Optional[str] = None,
    q: Optional[str] = None,
    limit: int = 20,
    offset: int = 0,
) -> PaginatedAdminBookingsResponse:
    if status_filter and status_filter not in VALID_BOOKING_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid booking status filter '{status_filter}'.",
        )
    cleaned_q = admin_ops_repo.sanitize_search_query(q)
    items, total = admin_ops_repo.list_admin_bookings(
        db=db,
        status_filter=status_filter,
        trip_id_filter=trip_id_filter,
        q=cleaned_q,
        limit=limit,
        offset=offset,
    )
    results = []
    for bk in items:
        tr = bk.trip
        p_name = (
            bk.ride_request.pickup_location.name
            if bk.ride_request and bk.ride_request.pickup_location
            else None
        )
        d_name = (
            bk.ride_request.drop_location.name
            if bk.ride_request and bk.ride_request.drop_location
            else None
        )
        results.append(
            AdminBookingOversightResponse(
                id=bk.id,
                trip_id=bk.trip_id,
                trip_status=tr.status if tr else "unknown",
                trip_scheduled_departure_at=(
                    tr.scheduled_departure_at if tr else bk.created_at
                ),
                origin_name=(
                    tr.origin_location.name if tr and tr.origin_location else p_name
                ),
                destination_name=(
                    tr.destination_location.name
                    if tr and tr.destination_location
                    else d_name
                ),
                passenger_label=_short_user_label("Passenger", bk.user_id),
                ride_request_id=bk.ride_request_id,
                match_offer_id=bk.match_offer_id,
                status=bk.status,
                seats_allocated=int(bk.seats_allocated),
                trip_seats_booked=int(tr.seats_booked) if tr else 0,
                trip_seat_capacity=int(tr.seat_capacity) if tr else 0,
                solo_fare_inr=int(bk.solo_fare_inr),
                pooled_fare_inr=int(bk.pooled_fare_inr),
                savings_amount_inr=int(bk.savings_amount_inr),
                savings_pct=float(bk.savings_pct),
                pickup_name=p_name,
                drop_name=d_name,
                cancellation_reason=bk.cancellation_reason,
                cancelled_at=bk.cancelled_at,
                completed_at=bk.completed_at,
                created_at=bk.created_at,
                updated_at=bk.updated_at,
            )
        )
    return PaginatedAdminBookingsResponse(
        items=results, total=total, limit=limit, offset=offset
    )


def list_admin_match_offers(
    db: Session,
    status_filter: Optional[str] = None,
    include_expired: bool = True,
    q: Optional[str] = None,
    limit: int = 20,
    offset: int = 0,
    now_utc: Optional[datetime] = None,
) -> PaginatedAdminMatchOffersResponse:
    now = now_utc or datetime.now(timezone.utc)
    if status_filter and status_filter not in ALLOWED_OFFER_TRANSITIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid match offer status filter '{status_filter}'.",
        )
    cleaned_q = admin_ops_repo.sanitize_search_query(q)
    items, total = admin_ops_repo.list_admin_match_offers(
        db=db,
        now_utc=now,
        status_filter=status_filter,
        include_expired=include_expired,
        q=cleaned_q,
        limit=limit,
        offset=offset,
    )
    results = []
    for off in items:
        req = off.requester_request
        corridor = None
        if req and req.pickup_location and req.drop_location:
            corridor = f"{req.pickup_location.name} -> {req.drop_location.name}"
        effective_st = (
            "expired"
            if off.status == "pending" and ensure_utc(off.expires_at) <= now
            else off.status
        )
        results.append(
            AdminMatchOfferOversightResponse(
                id=off.id,
                requester_request_id=off.requester_request_id,
                candidate_request_id=off.candidate_request_id,
                target_trip_id=off.target_trip_id,
                offer_type=(
                    "shared_trip" if off.target_trip_id is not None else "peer_request"
                ),
                status=off.status,
                effective_status=effective_st,
                corridor_summary=corridor,
                requester_label=_short_user_label("User", off.requester_user_id),
                match_score=int(off.match_score),
                overlap_pct=float(off.overlap_pct),
                detour_km=float(off.detour_km),
                estimated_solo_fare_inr=int(off.estimated_solo_fare_inr),
                estimated_pooled_fare_inr=int(off.estimated_pooled_fare_inr),
                expires_at=off.expires_at,
                accepted_at=off.accepted_at,
                rejected_at=off.rejected_at,
                created_at=off.created_at,
                updated_at=off.updated_at,
            )
        )
    return PaginatedAdminMatchOffersResponse(
        items=results, total=total, limit=limit, offset=offset
    )
