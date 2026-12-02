"""
Driver Ride Publishing & Trip Lifecycle Service (Day 7 Phase 3C).
Allows only approved drivers with verified active vehicles to publish and manage trips.
"""

from datetime import datetime, timedelta, timezone
from typing import List, Optional, Tuple
import uuid

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from ..engine.geo import estimate_road_distance, estimate_travel_time_minutes
from ..models import (
    LocationModel,
    MatchOfferModel,
    RideRequestModel,
    TripBookingModel,
    TripModel,
    TripStopModel,
    UserModel,
)
from ..repositories import booking_repo, fleet_repo
from ..schemas_normalized import (
    SharedTripParticipantSummary,
    TripStopPublicResponse,
    TripVehiclePublicResponse,
)
from ..schemas_phase3c import (
    DriverTripDetailResponse,
    DriverTripPublishCreate,
    DriverTripUpdate,
)
from . import notification_service, tracking_service
from .lifecycle_service import (
    ALLOWED_BOOKING_TRANSITIONS,
    ALLOWED_REQUEST_TRANSITIONS,
    ALLOWED_TRIP_TRANSITIONS,
    validate_transition,
)
from .location_service import validate_distinct_active_locations
from .matching_config import LUGGAGE_UNITS
from .ride_request_service import ensure_utc


def _compute_route_metrics_from_locations(
    stops_locs: List[LocationModel],
    departure_utc: datetime,
) -> Tuple[float, int, List[datetime]]:
    total_dist = 0.0
    elapsed_mins = 0
    etas: List[datetime] = [departure_utc]
    for i in range(1, len(stops_locs)):
        prev_l = stops_locs[i - 1]
        cur_l = stops_locs[i]
        leg = estimate_road_distance(
            float(prev_l.latitude),
            float(prev_l.longitude),
            float(cur_l.latitude),
            float(cur_l.longitude),
        )
        total_dist += leg
        elapsed_mins += estimate_travel_time_minutes(leg)
        etas.append(departure_utc + timedelta(minutes=elapsed_mins))
    return round(total_dist, 1), max(5, int(elapsed_mins)), etas


def _serialize_driver_trip(trip: TripModel) -> DriverTripDetailResponse:
    v = trip.vehicle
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

    passengers: List[SharedTripParticipantSummary] = []
    for idx, b in enumerate(
        sorted(trip.bookings or [], key=lambda row: row.created_at), start=1
    ):
        p_name = (
            b.ride_request.pickup_location.name
            if b.ride_request and b.ride_request.pickup_location
            else None
        )
        d_name = (
            b.ride_request.drop_location.name
            if b.ride_request and b.ride_request.drop_location
            else None
        )
        passengers.append(
            SharedTripParticipantSummary(
                label=f"Passenger Booking #{idx}",
                seats_allocated=int(b.seats_allocated),
                status=b.status,
                pickup_name=p_name,
                drop_name=d_name,
                is_self=False,
            )
        )

    return DriverTripDetailResponse(
        id=trip.id,
        vehicle_id=trip.vehicle_id,
        status=trip.status,
        origin_location_id=trip.origin_location_id,
        destination_location_id=trip.destination_location_id,
        origin_name=trip.origin_location.name if trip.origin_location else None,
        destination_name=(
            trip.destination_location.name if trip.destination_location else None
        ),
        scheduled_departure_at=trip.scheduled_departure_at,
        estimated_arrival_at=trip.estimated_arrival_at,
        started_at=trip.started_at,
        completed_at=trip.completed_at,
        cancelled_at=trip.cancelled_at,
        cancellation_reason=trip.cancellation_reason,
        seat_capacity=int(trip.seat_capacity),
        seats_booked=int(trip.seats_booked),
        available_seats=max(0, int(trip.seat_capacity) - int(trip.seats_booked)),
        luggage_capacity_units=trip.luggage_capacity_units,
        accessibility_available=trip.accessibility_available,
        driver_notes=trip.driver_notes,
        total_distance_km=float(trip.total_distance_km),
        total_duration_min=int(trip.total_duration_min),
        total_pooled_fare_inr=int(trip.total_pooled_fare_inr),
        vehicle=TripVehiclePublicResponse(
            category=v.category,
            make_model=v.make_model,
            color=v.color,
            fuel_type=v.fuel_type,
            passenger_seat_capacity=int(v.passenger_seat_capacity),
            luggage_capacity=int(v.luggage_capacity),
            wheelchair_accessible=bool(v.wheelchair_accessible),
        ),
        stops=stops_resp,
        passengers=passengers,
        created_at=trip.created_at,
        updated_at=trip.updated_at,
    )


def _validate_waypoints(
    db: Session,
    origin_loc: LocationModel,
    dest_loc: LocationModel,
    waypoint_ids: List[str],
) -> List[LocationModel]:
    waypoints: List[LocationModel] = []
    for wid in waypoint_ids:
        if wid.lower() in (origin_loc.id.lower(), dest_loc.id.lower()):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Intermediate waypoints cannot match origin or destination hubs.",
            )
        wloc = (
            db.query(LocationModel)
            .filter(LocationModel.id == wid, LocationModel.is_active == True)
            .first()
        )
        if not wloc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Waypoint location '{wid}' does not exist or is inactive.",
            )
        waypoints.append(wloc)
    return waypoints


def publish_driver_trip(
    db: Session,
    current_user: UserModel,
    payload: DriverTripPublishCreate,
    now_utc: Optional[datetime] = None,
) -> DriverTripDetailResponse:
    now = now_utc or datetime.now(timezone.utc)
    caller_id = str(current_user.id)

    drv = fleet_repo.get_driver_by_user_id(db, caller_id)
    if not drv:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Driver profile required to publish shared rides.",
        )
    if drv.verification_status != "verified" or drv.status != "active":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                f"Only approved, active drivers can publish rides "
                f"(current status: '{drv.status}', verification: '{drv.verification_status}')."
            ),
        )
    if drv.license_expiry is not None and ensure_utc(drv.license_expiry) <= now:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cannot publish trips with an expired driver license. Update license details and obtain re-approval.",
        )

    veh = fleet_repo.get_vehicle_by_id(db, payload.vehicle_id)
    if not veh:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Selected vehicle not found.",
        )
    if veh.driver_id != drv.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access forbidden: you can only publish trips using your own registered vehicle.",
        )
    if veh.verification_status != "verified" or veh.status != "active":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Vehicle is not eligible for publishing rides "
                f"(status: '{veh.status}', verification: '{veh.verification_status}')."
            ),
        )

    dep_utc = ensure_utc(payload.scheduled_departure_at)
    if dep_utc < now - timedelta(minutes=5):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Scheduled departure cannot be in the past.",
        )

    if payload.seat_capacity > int(veh.passenger_seat_capacity):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=(
                f"Requested seat capacity ({payload.seat_capacity}) exceeds vehicle's "
                f"passenger capacity ({veh.passenger_seat_capacity})."
            ),
        )

    luggage_units = (
        int(payload.luggage_capacity_units)
        if payload.luggage_capacity_units is not None
        else int(veh.luggage_capacity)
    )
    if luggage_units > int(veh.luggage_capacity):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=(
                f"Requested luggage capacity ({luggage_units}) exceeds vehicle limit "
                f"({veh.luggage_capacity})."
            ),
        )

    accessibility = (
        bool(payload.accessibility_available)
        if payload.accessibility_available is not None
        else bool(veh.wheelchair_accessible)
    )
    if accessibility and not veh.wheelchair_accessible:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Cannot enable accessibility when the selected vehicle is not wheelchair-accessible.",
        )

    origin_loc, dest_loc = validate_distinct_active_locations(
        db, payload.origin_location_id, payload.destination_location_id
    )
    waypoints = _validate_waypoints(db, origin_loc, dest_loc, payload.waypoint_location_ids)
    route_locs = [origin_loc] + waypoints + [dest_loc]
    dist_km, dur_min, etas = _compute_route_metrics_from_locations(route_locs, dep_utc)

    with booking_repo.atomic_write_transaction(db):
        booking_repo.lock_driver_for_write(db, drv.id)
        booking_repo.lock_vehicle_for_write(db, veh.id)
        booking_repo.assert_no_overlapping_trip(db, drv.id, veh.id, dep_utc, dur_min)
        trip = TripModel(
            id=str(uuid.uuid4()),
            driver_id=drv.id,
            vehicle_id=veh.id,
            origin_location_id=origin_loc.id,
            destination_location_id=dest_loc.id,
            status="upcoming",
            scheduled_departure_at=dep_utc,
            estimated_arrival_at=etas[-1],
            seat_capacity=int(payload.seat_capacity),
            seats_booked=0,
            luggage_capacity_units=luggage_units,
            accessibility_available=accessibility,
            driver_notes=payload.driver_notes,
            total_distance_km=dist_km,
            total_duration_min=dur_min,
            total_pooled_fare_inr=0,
            created_at=now,
            updated_at=now,
        )
        db.add(trip)
        db.flush()

        for seq, (loc, eta) in enumerate(zip(route_locs, etas), start=1):
            db.add(
                TripStopModel(
                    id=str(uuid.uuid4()),
                    trip_id=trip.id,
                    booking_id=None,
                    location_id=loc.id,
                    sequence_order=seq,
                    stop_type="waypoint",
                    location_name=loc.name,
                    latitude=float(loc.latitude),
                    longitude=float(loc.longitude),
                    estimated_arrival_at=eta,
                    status="pending",
                    created_at=now,
                    updated_at=now,
                )
            )

    reloaded = booking_repo.get_trip_with_details(db, trip.id)
    assert reloaded is not None
    return _serialize_driver_trip(reloaded)


def list_driver_trips(
    db: Session,
    current_user: UserModel,
    status_filter: Optional[str] = None,
    limit: int = 50,
    offset: int = 0,
) -> List[DriverTripDetailResponse]:
    if status_filter and status_filter not in ALLOWED_TRIP_TRANSITIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid trip status filter '{status_filter}'.",
        )
    drv = fleet_repo.get_driver_by_user_id(db, str(current_user.id))
    if not drv:
        return []
    trips = fleet_repo.list_trips_for_driver(
        db=db,
        driver_id=drv.id,
        status_filter=status_filter,
        limit=limit,
        offset=offset,
    )
    return [_serialize_driver_trip(tr) for tr in trips]


def _get_authorized_driver_trip(
    db: Session, current_user: UserModel, trip_id: str
) -> TripModel:
    trip = booking_repo.get_trip_with_details(db, trip_id)
    if not trip:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Published trip not found.",
        )
    is_admin = getattr(current_user, "role", "commuter") == "admin"
    owner_uid = trip.driver.user_id if trip.driver else None
    if not is_admin and owner_uid != str(current_user.id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access forbidden: you do not own this trip.",
        )
    return trip


def get_driver_trip(
    db: Session, current_user: UserModel, trip_id: str
) -> DriverTripDetailResponse:
    trip = _get_authorized_driver_trip(db, current_user, trip_id)
    return _serialize_driver_trip(trip)


def update_driver_trip(
    db: Session,
    current_user: UserModel,
    trip_id: str,
    payload: DriverTripUpdate,
    now_utc: Optional[datetime] = None,
) -> DriverTripDetailResponse:
    now = now_utc or datetime.now(timezone.utc)
    trip = _get_authorized_driver_trip(db, current_user, trip_id)

    if trip.status not in ("scheduled", "upcoming"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot modify trip with status '{trip.status}'. Only upcoming trips may be edited.",
        )

    is_admin = getattr(current_user, "role", "commuter") == "admin"
    if not is_admin:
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
                detail="Cannot modify trip while driver account is suspended, unverified, or expired license.",
            )
        if (
            not trip.vehicle
            or trip.vehicle.status != "active"
            or trip.vehicle.verification_status != "verified"
        ):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Cannot modify trip while assigned vehicle is inactive or unverified.",
            )

    veh = trip.vehicle
    has_bookings = int(trip.seats_booked or 0) > 0

    route_or_time_edit = any(
        [
            payload.scheduled_departure_at is not None,
            payload.origin_location_id is not None,
            payload.destination_location_id is not None,
            payload.waypoint_location_ids is not None,
        ]
    )
    if has_bookings and route_or_time_edit:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot alter route hubs or departure schedule once passenger seats are booked.",
        )

    with booking_repo.atomic_write_transaction(db):
        locked = booking_repo.lock_trip_for_write(db, trip.id)
        assert locked is not None
        active_bookings = booking_repo.list_active_bookings_for_trip(db, locked.id)

        if payload.seat_capacity is not None:
            if payload.seat_capacity < int(locked.seats_booked or 0):
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Cannot reduce seat capacity below currently booked seats.",
                )
            if payload.seat_capacity > int(veh.passenger_seat_capacity):
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail=f"Seat capacity cannot exceed vehicle capacity ({veh.passenger_seat_capacity}).",
                )
            locked.seat_capacity = int(payload.seat_capacity)

        if payload.luggage_capacity_units is not None:
            if payload.luggage_capacity_units > int(veh.luggage_capacity):
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail=f"Luggage capacity cannot exceed vehicle limit ({veh.luggage_capacity}).",
                )
            used_luggage = sum(
                LUGGAGE_UNITS.get(b.ride_request.luggage_tier, 1)
                for b in active_bookings
                if b.ride_request is not None
            )
            if payload.luggage_capacity_units < used_luggage:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Cannot reduce luggage capacity below existing booked passenger requirements.",
                )
            locked.luggage_capacity_units = int(payload.luggage_capacity_units)

        if payload.accessibility_available is not None:
            if payload.accessibility_available and not veh.wheelchair_accessible:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail="Vehicle does not support wheelchair accessibility.",
                )
            if not payload.accessibility_available and any(
                b.ride_request is not None and b.ride_request.accessibility_needed
                for b in active_bookings
            ):
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Cannot disable accessibility while a booked rider requires it.",
                )
            locked.accessibility_available = bool(payload.accessibility_available)

        if "driver_notes" in payload.model_fields_set:
            locked.driver_notes = payload.driver_notes

        if route_or_time_edit:
            new_dep = (
                ensure_utc(payload.scheduled_departure_at)
                if payload.scheduled_departure_at is not None
                else ensure_utc(locked.scheduled_departure_at)
            )
            if new_dep < now - timedelta(minutes=5):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Scheduled departure cannot be in the past.",
                )
            orig_id = payload.origin_location_id or locked.origin_location_id
            dest_id = payload.destination_location_id or locked.destination_location_id
            if not orig_id or not dest_id:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Origin and destination locations are required.",
                )
            origin_loc, dest_loc = validate_distinct_active_locations(db, orig_id, dest_id)
            if payload.waypoint_location_ids is not None:
                waypoints = _validate_waypoints(
                    db, origin_loc, dest_loc, payload.waypoint_location_ids
                )
            else:
                existing_wp_ids = [
                    st.location_id
                    for st in sorted(locked.stops or [], key=lambda s: s.sequence_order)
                    if st.stop_type == "waypoint"
                    and st.location_id
                    and st.location_id not in (origin_loc.id, dest_loc.id)
                    and st.status != "cancelled"
                ]
                waypoints = _validate_waypoints(db, origin_loc, dest_loc, existing_wp_ids)

            route_locs = [origin_loc] + waypoints + [dest_loc]
            dist_km, dur_min, etas = _compute_route_metrics_from_locations(
                route_locs, new_dep
            )
            booking_repo.lock_driver_for_write(db, locked.driver_id)
            booking_repo.lock_vehicle_for_write(db, locked.vehicle_id)
            booking_repo.assert_no_overlapping_trip(
                db,
                locked.driver_id,
                locked.vehicle_id,
                new_dep,
                dur_min,
                exclude_trip_id=locked.id,
            )
            locked.origin_location_id = origin_loc.id
            locked.destination_location_id = dest_loc.id
            locked.scheduled_departure_at = new_dep
            locked.estimated_arrival_at = etas[-1]
            locked.total_distance_km = dist_km
            locked.total_duration_min = dur_min

            # Replace unbooked driver waypoint stops cleanly inside write lock
            db.query(TripStopModel).filter(
                TripStopModel.trip_id == locked.id,
                TripStopModel.booking_id.is_(None),
            ).delete(synchronize_session=False)
            db.flush()

            for seq, (loc, eta) in enumerate(zip(route_locs, etas), start=1):
                db.add(
                    TripStopModel(
                        id=str(uuid.uuid4()),
                        trip_id=locked.id,
                        booking_id=None,
                        location_id=loc.id,
                        sequence_order=seq,
                        stop_type="waypoint",
                        location_name=loc.name,
                        latitude=float(loc.latitude),
                        longitude=float(loc.longitude),
                        estimated_arrival_at=eta,
                        status="pending",
                        created_at=now,
                        updated_at=now,
                    )
                )

        locked.updated_at = now

    reloaded = booking_repo.get_trip_with_details(db, trip.id)
    assert reloaded is not None
    return _serialize_driver_trip(reloaded)


def cancel_driver_trip(
    db: Session,
    current_user: UserModel,
    trip_id: str,
    reason: Optional[str] = None,
    now_utc: Optional[datetime] = None,
) -> DriverTripDetailResponse:
    now = now_utc or datetime.now(timezone.utc)
    clean_reason = (reason or "").strip() or "Trip cancelled by driver"
    trip = _get_authorized_driver_trip(db, current_user, trip_id)

    validate_transition("trip", trip.status, "cancelled", ALLOWED_TRIP_TRANSITIONS)
    notify_driver_uid = (
        str(trip.driver.user_id)
        if trip.driver and trip.driver.user_id
        else None
    )
    orig_n = trip.origin_location.name if trip.origin_location else "Origin"
    dest_n = trip.destination_location.name if trip.destination_location else "Destination"
    route_label = f"{orig_n} to {dest_n}"
    cancelled_bk_users: List[Tuple[str, str]] = []

    with booking_repo.atomic_write_transaction(db):
        locked = booking_repo.lock_trip_for_write(db, trip.id)
        assert locked is not None
        validate_transition("trip", locked.status, "cancelled", ALLOWED_TRIP_TRANSITIONS)

        locked.status = "cancelled"
        locked.cancelled_at = now
        locked.cancellation_reason = clean_reason[:255]
        locked.seats_booked = 0
        locked.total_pooled_fare_inr = 0
        locked.updated_at = now

        # Cancel any pending match offers pointing to this trip
        db.query(MatchOfferModel).filter(
            MatchOfferModel.target_trip_id == locked.id,
            MatchOfferModel.status == "pending",
        ).update(
            {"status": "cancelled", "updated_at": now},
            synchronize_session=False,
        )

        # Preserve booking history cleanly: transition active bookings & linked requests/offers
        active_bookings = booking_repo.list_active_bookings_for_trip(db, locked.id)
        for bk in active_bookings:
            validate_transition(
                "booking", bk.status, "cancelled", ALLOWED_BOOKING_TRANSITIONS
            )
            bk.status = "cancelled"
            bk.cancelled_at = now
            bk.cancellation_reason = clean_reason[:255]
            bk.updated_at = now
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
                    off.status = "cancelled"
                    off.updated_at = now

        # Mark active stops cancelled while retaining historical rows cleanly
        db.query(TripStopModel).filter(
            TripStopModel.trip_id == locked.id,
            TripStopModel.status.in_(("pending", "arrived")),
        ).update(
            {"status": "cancelled", "updated_at": now},
            synchronize_session=False,
        )

    reloaded = booking_repo.get_trip_with_details(db, trip.id)
    assert reloaded is not None
    tracking_service.safe_terminate_trip_tracking(
        db, trip.id, reason="Trip cancelled by driver", now_utc=now
    )
    specs: List[notification_service.PendingNotificationSpec] = []
    if notify_driver_uid:
        specs.append(
            notification_service.PendingNotificationSpec(
                user_id=notify_driver_uid,
                category="trip",
                event_key="trip_cancelled",
                title="Published Trip Cancelled",
                message=f"Your trip {route_label} has been cancelled ({clean_reason[:160]}).",
                related_entity_type="driver_trip",
                related_entity_id=trip.id,
                dedupe_key=f"driver_trip_cancel:{trip.id}",
                metadata={"trip_id": trip.id, "status": "cancelled"},
            )
        )
    for bk_id, p_uid in cancelled_bk_users:
        specs.append(
            notification_service.PendingNotificationSpec(
                user_id=p_uid,
                category="trip",
                event_key="trip_cancelled",
                title="Trip Cancelled by Driver",
                message=f"Your driver cancelled the {route_label} trip ({clean_reason[:160]}).",
                related_entity_type="booking",
                related_entity_id=bk_id,
                dedupe_key=f"trip_cancelled_bk:{bk_id}",
                metadata={"trip_id": trip.id, "status": "cancelled"},
            )
        )
    notification_service.dispatch_safe_batch(db, specs, now)
    return _serialize_driver_trip(reloaded)
