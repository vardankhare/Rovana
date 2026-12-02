"""
Transactional Booking Acceptance, Cancellation, Seat Allocation, and Privacy-Safe Retrieval
Service (Day 6 Phase 2D).
"""

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple
import uuid

from fastapi import HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..engine.fare_calculator import calculate_fare_allocation, calculate_solo_fare
from ..engine.geo import estimate_road_distance, estimate_travel_time_minutes
from ..engine.matcher import solve_optimal_sequence
from ..models import (
    MatchOfferModel,
    RideRequestModel,
    TripBookingModel,
    TripModel,
    TripStopModel,
    UserModel,
)
from ..repositories import booking_repo
from ..schemas_normalized import (
    BookingDetailResponse,
    SharedTripDetailResponse,
    SharedTripParticipantSummary,
    SharedTripSummaryResponse,
    TripDriverPublicResponse,
    TripStopPublicResponse,
    TripVehiclePublicResponse,
)
from . import notification_service, tracking_service
from .lifecycle_service import (
    ALLOWED_BOOKING_TRANSITIONS,
    ALLOWED_OFFER_TRANSITIONS,
    ALLOWED_REQUEST_TRANSITIONS,
    validate_transition,
)
from .matching_config import LUGGAGE_UNITS
from .ride_request_service import ensure_utc


def _driver_display_name(driver_user: Optional[UserModel]) -> str:
    """Return privacy-safe display name (`FirstName L.`) without exposing private PII."""
    if not driver_user or not driver_user.full_name:
        return "Verified Driver"
    parts = [p for p in driver_user.full_name.strip().split() if p]
    if not parts:
        return "Verified Driver"
    if len(parts) == 1:
        return parts[0]
    return f"{parts[0]} {parts[-1][0].upper()}."


def _vehicle_public(trip: TripModel) -> TripVehiclePublicResponse:
    v = trip.vehicle
    return TripVehiclePublicResponse(
        category=v.category,
        make_model=v.make_model,
        color=v.color,
        fuel_type=v.fuel_type,
        passenger_seat_capacity=int(v.passenger_seat_capacity),
        luggage_capacity=int(v.luggage_capacity),
        wheelchair_accessible=bool(v.wheelchair_accessible),
    )


def _driver_public(trip: TripModel) -> TripDriverPublicResponse:
    d = trip.driver
    return TripDriverPublicResponse(
        display_name=_driver_display_name(d.user if d else None),
        rating=float(d.rating) if d else 5.0,
        total_trips=int(d.total_trips) if d else 0,
    )


def _stops_public(
    stops: List[TripStopModel], own_booking_ids: set
) -> List[TripStopPublicResponse]:
    ordered = sorted(stops, key=lambda s: s.sequence_order)
    return [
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
            is_own_stop=(st.booking_id in own_booking_ids) if st.booking_id else False,
        )
        for st in ordered
    ]


def serialize_booking_detail(booking: TripBookingModel, viewer_user_id: str) -> BookingDetailResponse:
    trip = booking.trip
    trip_summary = SharedTripSummaryResponse(
        id=trip.id,
        status=trip.status,
        scheduled_departure_at=trip.scheduled_departure_at,
        estimated_arrival_at=trip.estimated_arrival_at,
        seat_capacity=int(trip.seat_capacity),
        seats_booked=int(trip.seats_booked),
        available_seats=max(0, int(trip.seat_capacity) - int(trip.seats_booked)),
        total_distance_km=float(trip.total_distance_km),
        total_duration_min=int(trip.total_duration_min),
        total_pooled_fare_inr=int(trip.total_pooled_fare_inr),
        origin_name=trip.origin_location.name if trip.origin_location else None,
        destination_name=trip.destination_location.name if trip.destination_location else None,
        vehicle=_vehicle_public(trip),
        driver=_driver_public(trip),
    )
    visible_stops = [
        st for st in (trip.stops or [])
        if st.status != "cancelled" or st.booking_id == booking.id
    ]
    return BookingDetailResponse(
        id=booking.id,
        trip_id=booking.trip_id,
        ride_request_id=booking.ride_request_id,
        match_offer_id=booking.match_offer_id,
        status=booking.status,
        seats_allocated=int(booking.seats_allocated),
        solo_fare_inr=int(booking.solo_fare_inr),
        pooled_fare_inr=int(booking.pooled_fare_inr),
        savings_amount_inr=int(booking.savings_amount_inr),
        savings_pct=float(booking.savings_pct),
        cancellation_reason=booking.cancellation_reason,
        cancelled_at=booking.cancelled_at,
        completed_at=booking.completed_at,
        created_at=booking.created_at,
        updated_at=booking.updated_at,
        trip=trip_summary,
        stops=_stops_public(visible_stops, {booking.id}),
    )


def serialize_shared_trip_detail(
    trip: TripModel, viewer_user_id: str
) -> SharedTripDetailResponse:
    own_booking_ids = {b.id for b in (trip.bookings or []) if b.user_id == viewer_user_id}
    participants: List[SharedTripParticipantSummary] = []
    co_idx = 0
    for b in sorted(trip.bookings or [], key=lambda x: x.created_at):
        is_self = b.user_id == viewer_user_id
        if is_self:
            label = "You"
        else:
            co_idx += 1
            label = f"Co-passenger #{co_idx}"

        pickup_name = None
        drop_name = None
        if b.ride_request and b.ride_request.pickup_location and b.ride_request.drop_location:
            pickup_name = b.ride_request.pickup_location.name
            drop_name = b.ride_request.drop_location.name

        participants.append(
            SharedTripParticipantSummary(
                label=label,
                seats_allocated=int(b.seats_allocated),
                status=b.status,
                pickup_name=pickup_name,
                drop_name=drop_name,
                is_self=is_self,
            )
        )

    active_stops = [st for st in (trip.stops or []) if st.status != "cancelled"]
    return SharedTripDetailResponse(
        id=trip.id,
        status=trip.status,
        scheduled_departure_at=trip.scheduled_departure_at,
        estimated_arrival_at=trip.estimated_arrival_at,
        started_at=trip.started_at,
        completed_at=trip.completed_at,
        cancelled_at=trip.cancelled_at,
        cancellation_reason=trip.cancellation_reason,
        seat_capacity=int(trip.seat_capacity),
        seats_booked=int(trip.seats_booked),
        available_seats=max(0, int(trip.seat_capacity) - int(trip.seats_booked)),
        total_distance_km=float(trip.total_distance_km),
        total_duration_min=int(trip.total_duration_min),
        total_pooled_fare_inr=int(trip.total_pooled_fare_inr),
        origin_name=trip.origin_location.name if trip.origin_location else None,
        destination_name=trip.destination_location.name if trip.destination_location else None,
        vehicle=_vehicle_public(trip),
        driver=_driver_public(trip),
        stops=_stops_public(active_stops, own_booking_ids),
        passengers=participants,
    )


def _insert_intermediate_waypoints(
    middle_stops: List[TripStopModel],
    mid_wps: List[TripStopModel],
    start_anchor: TripStopModel,
    end_anchor: TripStopModel,
) -> List[TripStopModel]:
    """Insert intermediate corridor waypoints along ordered passenger stops by minimal added detour."""
    seq = list(middle_stops)
    for wp in mid_wps:
        best_idx = 0
        best_delta = float("inf")
        wp_lat, wp_lng = float(wp.latitude), float(wp.longitude)
        for idx in range(len(seq) + 1):
            prev_s = start_anchor if idx == 0 else seq[idx - 1]
            next_s = end_anchor if idx == len(seq) else seq[idx]
            d_direct = estimate_road_distance(
                float(prev_s.latitude), float(prev_s.longitude),
                float(next_s.latitude), float(next_s.longitude),
            )
            d_via = (
                estimate_road_distance(
                    float(prev_s.latitude), float(prev_s.longitude), wp_lat, wp_lng
                )
                + estimate_road_distance(
                    wp_lat, wp_lng, float(next_s.latitude), float(next_s.longitude)
                )
            )
            delta = d_via - d_direct
            if delta < best_delta:
                best_delta = delta
                best_idx = idx
        seq.insert(best_idx, wp)
    return seq


def _rebalance_unbooked_driver_trip(
    db: Session,
    trip: TripModel,
    now_utc: datetime,
) -> None:
    """Restore ordered waypoint timeline and baseline metrics when a driver trip returns to 0 bookings."""
    all_trip_stops = (
        db.query(TripStopModel)
        .filter(TripStopModel.trip_id == trip.id)
        .order_by(TripStopModel.sequence_order.asc())
        .all()
    )
    active_waypoints = [
        st
        for st in all_trip_stops
        if st.stop_type == "waypoint" and st.booking_id is None and st.status != "cancelled"
    ]
    cancelled_stops = [st for st in all_trip_stops if st.status == "cancelled"]

    for idx, st in enumerate(all_trip_stops):
        st.sequence_order = 100000 + idx
    db.flush()

    dep_utc = ensure_utc(trip.scheduled_departure_at)
    total_dist = 0.0
    elapsed_mins = 0
    for idx, wp in enumerate(active_waypoints):
        wp.sequence_order = idx + 1
        if idx > 0:
            leg_d = estimate_road_distance(
                float(active_waypoints[idx - 1].latitude),
                float(active_waypoints[idx - 1].longitude),
                float(wp.latitude),
                float(wp.longitude),
            )
            total_dist += leg_d
            elapsed_mins += estimate_travel_time_minutes(leg_d)
        wp.estimated_arrival_at = dep_utc + timedelta(minutes=elapsed_mins)
        wp.updated_at = now_utc

    for c_idx, cst in enumerate(cancelled_stops):
        cst.sequence_order = 50000 + c_idx + 1
    db.flush()

    dur_min = max(5, elapsed_mins) if active_waypoints else 0
    trip.total_distance_km = round(total_dist, 1)
    trip.total_duration_min = int(dur_min)
    trip.estimated_arrival_at = dep_utc + timedelta(minutes=dur_min) if active_waypoints else trip.estimated_arrival_at
    trip.total_pooled_fare_inr = 0
    trip.updated_at = now_utc
    db.flush()


def _resequence_stops_and_recalculate_fares(
    db: Session,
    trip: TripModel,
    now_utc: datetime,
) -> None:
    """
    Safely reorder active trip stops (2-step positive offset to satisfy SQLite/Postgres
    UNIQUE(trip_id, sequence_order)) and recalculate route metrics & reconciled fares
    across all active bookings on the trip.
    """
    active_bookings = booking_repo.list_active_bookings_for_trip(db, trip.id)
    active_stops = booking_repo.list_active_stops_for_trip(db, trip.id)
    if not active_bookings:
        return

    pricing_cat = "Sedan" if (trip.vehicle and trip.vehicle.category == "EV") else (
        trip.vehicle.category if trip.vehicle else "Sedan"
    )

    passenger_stops = [st for st in active_stops if st.stop_type in ("pickup", "dropoff") and st.booking_id]
    waypoints = [st for st in active_stops if st.stop_type == "waypoint" or not st.booking_id]

    ordered_stops: List[TripStopModel] = []
    pooled_distance = float(trip.total_distance_km or 0.0)

    if len(passenger_stops) >= 2:
        stops_input = [
            {
                "stop_obj": st,
                "passenger_id": st.booking_id,
                "type": st.stop_type,
                "lat": float(st.latitude),
                "lng": float(st.longitude),
            }
            for st in passenger_stops
        ]
        if len(active_bookings) <= 3:
            optimal_seq, opt_dist = solve_optimal_sequence(stops_input)
            ordered_stops = [item["stop_obj"] for item in optimal_seq]
            pooled_distance = opt_dist
        else:
            # Preserve existing precedence-safe order for >3 parties without O(K!) blowup
            ordered_stops = passenger_stops
            pooled_distance = round(
                sum(
                    estimate_road_distance(
                        float(ordered_stops[i].latitude), float(ordered_stops[i].longitude),
                        float(ordered_stops[i + 1].latitude), float(ordered_stops[i + 1].longitude),
                    )
                    for i in range(len(ordered_stops) - 1)
                ),
                1,
            )
    else:
        ordered_stops = passenger_stops

    if len(waypoints) >= 2:
        origin_wp = waypoints[0]
        dest_wp = waypoints[-1]
        mid_wps = waypoints[1:-1]
        middle_seq = _insert_intermediate_waypoints(ordered_stops, mid_wps, origin_wp, dest_wp)
        final_sequence = [origin_wp] + middle_seq + [dest_wp]
    elif len(waypoints) == 1:
        final_sequence = [waypoints[0]] + ordered_stops
    else:
        final_sequence = ordered_stops

    if final_sequence:
        all_trip_stops = (
            db.query(TripStopModel)
            .filter(TripStopModel.trip_id == trip.id)
            .order_by(TripStopModel.sequence_order.asc())
            .all()
        )
        cancelled_stops = [st for st in all_trip_stops if st.status == "cancelled"]

        # Step 1: Bump EVERY stop (active + historical cancelled) above 100000 to avoid
        # UNIQUE(trip_id, sequence_order) collisions during immediate constraint checking.
        for idx, st in enumerate(all_trip_stops):
            st.sequence_order = 100000 + idx
        db.flush()

        dep_utc = ensure_utc(trip.scheduled_departure_at)
        elapsed_mins = 0
        seq_dist = 0.0
        for idx, st in enumerate(final_sequence):
            st.sequence_order = idx + 1
            if idx > 0:
                leg_d = estimate_road_distance(
                    float(final_sequence[idx - 1].latitude), float(final_sequence[idx - 1].longitude),
                    float(st.latitude), float(st.longitude),
                )
                seq_dist += leg_d
                elapsed_mins += estimate_travel_time_minutes(leg_d)
            st.estimated_arrival_at = dep_utc + timedelta(minutes=elapsed_mins)
            st.updated_at = now_utc

        for c_idx, cst in enumerate(cancelled_stops):
            cst.sequence_order = 50000 + c_idx + 1
        db.flush()

        if waypoints:
            pooled_distance = round(seq_dist, 1)
        pooled_duration = max(5, elapsed_mins, estimate_travel_time_minutes(pooled_distance))
        if not waypoints or trip.origin_location_id is None:
            trip.origin_location_id = final_sequence[0].location_id or trip.origin_location_id
        if not waypoints or trip.destination_location_id is None:
            trip.destination_location_id = final_sequence[-1].location_id or trip.destination_location_id
        trip.estimated_arrival_at = dep_utc + timedelta(minutes=pooled_duration)
    else:
        pooled_duration = estimate_travel_time_minutes(pooled_distance)

    trip.total_distance_km = round(pooled_distance, 1)
    trip.total_duration_min = int(pooled_duration)

    # Recalculate fares cleanly
    if len(active_bookings) == 1:
        b = active_bookings[0]
        if b.ride_request and b.ride_request.pickup_location and b.ride_request.drop_location:
            s_dist = estimate_road_distance(
                float(b.ride_request.pickup_location.latitude),
                float(b.ride_request.pickup_location.longitude),
                float(b.ride_request.drop_location.latitude),
                float(b.ride_request.drop_location.longitude),
            )
        else:
            s_dist = max(0.5, float(trip.total_distance_km))
        s_dur = estimate_travel_time_minutes(s_dist)
        solo_fare = calculate_solo_fare(s_dist, s_dur, pricing_cat)
        b.solo_fare_inr = solo_fare
        b.pooled_fare_inr = solo_fare
        b.savings_amount_inr = 0
        b.savings_pct = 0.0
        b.updated_at = now_utc
        trip.total_pooled_fare_inr = solo_fare
    else:
        fare_inputs: List[Dict[str, Any]] = []
        stop_positions: Dict[str, Tuple[int, int]] = {}
        for idx, st in enumerate(final_sequence):
            if not st.booking_id:
                continue
            p_idx, d_idx = stop_positions.get(st.booking_id, (-1, -1))
            if st.stop_type == "pickup":
                p_idx = idx
            elif st.stop_type == "dropoff":
                d_idx = idx
            stop_positions[st.booking_id] = (p_idx, d_idx)

        for b in active_bookings:
            if b.ride_request and b.ride_request.pickup_location and b.ride_request.drop_location:
                s_dist = estimate_road_distance(
                    float(b.ride_request.pickup_location.latitude),
                    float(b.ride_request.pickup_location.longitude),
                    float(b.ride_request.drop_location.latitude),
                    float(b.ride_request.drop_location.longitude),
                )
            else:
                s_dist = max(5.0, float(b.solo_fare_inr or 150) / 18.0)

            p_idx, d_idx = stop_positions.get(b.id, (-1, -1))
            if 0 <= p_idx < d_idx < len(final_sequence):
                shared_sub = sum(
                    estimate_road_distance(
                        float(final_sequence[i].latitude), float(final_sequence[i].longitude),
                        float(final_sequence[i + 1].latitude), float(final_sequence[i + 1].longitude),
                    )
                    for i in range(p_idx, d_idx)
                )
                detour_km = max(0.0, round(shared_sub - s_dist, 1))
            else:
                detour_km = 0.0

            fare_inputs.append({
                "passenger_id": b.id,
                "passenger_name": "Passenger",
                "solo_distance_km": s_dist,
                "solo_duration_min": estimate_travel_time_minutes(s_dist),
                "detour_km": detour_km,
            })

        summary = calculate_fare_allocation(
            passengers=fare_inputs,
            pooled_distance_km=max(0.5, float(trip.total_distance_km)),
            pooled_duration_min=max(5, int(trip.total_duration_min)),
            category=pricing_cat,
        )
        by_id = {br.passenger_id: br for br in summary.passenger_breakdowns}
        for b in active_bookings:
            br = by_id[b.id]
            b.solo_fare_inr = int(br.solo_fare)
            b.pooled_fare_inr = int(br.pooled_fare)
            b.savings_amount_inr = max(0, int(br.solo_fare) - int(br.pooled_fare))
            b.savings_pct = float(br.savings_percentage)
            b.updated_at = now_utc
        trip.total_pooled_fare_inr = int(summary.total_pooled_fare)

    trip.updated_at = now_utc
    db.flush()


def accept_match_offer(
    db: Session,
    current_user: UserModel,
    offer_id: str,
    now_utc: Optional[datetime] = None,
) -> Tuple[BookingDetailResponse, bool]:
    """
    Atomically accept an eligible persisted `MatchOfferModel`, reserve trip seats cleanly
    under database write lock, and materialize `TripBookingModel` + `TripStopModel` rows.

    Returns `(BookingDetailResponse, is_idempotent_retry)`.
    """
    now = now_utc or datetime.now(timezone.utc)
    caller_id = str(current_user.id)
    booking_id: Optional[str] = None
    idempotent_retry = False
    notify_driver_uid: Optional[str] = None
    notify_trip_id: Optional[str] = None
    notify_route_label: str = "Shared corridor"
    notify_seats: int = 1

    try:
        with booking_repo.atomic_write_transaction(db):
            offer = booking_repo.get_offer_for_booking(db, offer_id, for_update=True)
            if not offer:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Match offer not found.",
                )

            if offer.requester_user_id != caller_id:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Access forbidden: you may only accept your own match offers.",
                )

            # Idempotent retry if offer already accepted by same user and booking active/completed
            if offer.status == "accepted":
                existing = booking_repo.get_booking_by_offer_id(db, offer.id)
                if existing and existing.user_id == caller_id and existing.status != "cancelled":
                    booking_id = existing.id
                    idempotent_retry = True
                else:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail="This match offer was already consumed or subsequently cancelled.",
                    )

            if not idempotent_retry:
                if offer.status in ("rejected", "cancelled"):
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=f"Cannot accept match offer with status '{offer.status}'.",
                    )
                if offer.status == "expired" or ensure_utc(offer.expires_at) <= now:
                    offer.status = "expired"
                    offer.updated_at = now
                    db.commit()
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail="Match offer has expired. Please request fresh matches.",
                    )

                validate_transition("offer", offer.status, "accepted", ALLOWED_OFFER_TRANSITIONS)

                lock_ids = [offer.requester_request_id]
                if offer.target_trip_id is None and offer.candidate_request_id:
                    lock_ids.append(offer.candidate_request_id)
                locked_reqs = booking_repo.lock_ride_requests_for_write(db, lock_ids)
                req = locked_reqs.get(offer.requester_request_id) or offer.requester_request
                if not req or req.user_id != caller_id:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail="Associated ride request is unavailable.",
                    )
                if req.status != "active":
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail=f"Ride request is already '{req.status}' and cannot accept an offer.",
                    )
                if ensure_utc(req.departure_at) + timedelta(minutes=req.time_window_mins) <= now:
                    req.status = "expired"
                    req.updated_at = now
                    db.commit()
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail="Associated ride request departure window has expired.",
                    )

                validate_transition("request", req.status, "matched", ALLOWED_REQUEST_TRANSITIONS)

                if booking_repo.get_active_booking_for_request(db, req.id):
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail="An active booking already exists for this ride request.",
                    )

                req_luggage_units = LUGGAGE_UNITS.get(req.luggage_tier, 1)

                # Branch A: Joining an existing open TripModel
                if offer.target_trip_id is not None:
                    trip = booking_repo.lock_trip_for_write(db, offer.target_trip_id)
                    if not trip:
                        raise HTTPException(
                            status_code=status.HTTP_409_CONFLICT,
                            detail="Target shared trip no longer exists.",
                        )
                    if trip.status not in ("scheduled", "upcoming"):
                        raise HTTPException(
                            status_code=status.HTTP_409_CONFLICT,
                            detail=f"Shared trip is '{trip.status}' and no longer accepts bookings.",
                        )
                    if ensure_utc(trip.scheduled_departure_at) + timedelta(minutes=15) <= now:
                        raise HTTPException(
                            status_code=status.HTTP_409_CONFLICT,
                            detail="Target shared trip departure window has already passed.",
                        )
                    if (
                        not trip.driver
                        or trip.driver.status != "active"
                        or trip.driver.verification_status != "verified"
                        or not trip.driver.user
                        or not bool(getattr(trip.driver.user, "is_active", True))
                        or (
                            trip.driver.license_expiry is not None
                            and ensure_utc(trip.driver.license_expiry) <= now
                        )
                    ):
                        raise HTTPException(
                            status_code=status.HTTP_409_CONFLICT,
                            detail="Assigned trip driver is no longer active, verified, or licensed.",
                        )
                    if trip.driver.user_id == caller_id:
                        raise HTTPException(
                            status_code=status.HTTP_409_CONFLICT,
                            detail="Self-booking forbidden: drivers cannot book passenger seats on their own trip.",
                        )
                    if (
                        not trip.vehicle
                        or trip.vehicle.status != "active"
                        or trip.vehicle.verification_status != "verified"
                    ):
                        raise HTTPException(
                            status_code=status.HTTP_409_CONFLICT,
                            detail="Assigned trip vehicle is not active or verified.",
                        )
                    if booking_repo.get_active_booking_for_trip_user(db, trip.id, caller_id):
                        raise HTTPException(
                            status_code=status.HTTP_409_CONFLICT,
                            detail="Duplicate booking: you already hold an active booking on this trip.",
                        )
                    trip_accessible = (
                        bool(trip.vehicle.wheelchair_accessible)
                        if trip.accessibility_available is None
                        else (bool(trip.accessibility_available) and bool(trip.vehicle.wheelchair_accessible))
                    )
                    if req.accessibility_needed and not trip_accessible:
                        raise HTTPException(
                            status_code=status.HTTP_409_CONFLICT,
                            detail="Assigned trip/vehicle does not meet accessibility requirements.",
                        )

                    active_trip_bookings = booking_repo.list_active_bookings_for_trip(db, trip.id)
                    used_luggage = sum(
                        LUGGAGE_UNITS.get(b.ride_request.luggage_tier, 1)
                        for b in active_trip_bookings
                        if b.ride_request is not None
                    )
                    trip_luggage_cap = (
                        int(trip.vehicle.luggage_capacity)
                        if trip.luggage_capacity_units is None
                        else min(int(trip.luggage_capacity_units), int(trip.vehicle.luggage_capacity))
                    )
                    if used_luggage + req_luggage_units > trip_luggage_cap:
                        raise HTTPException(
                            status_code=status.HTTP_409_CONFLICT,
                            detail="Insufficient vehicle luggage capacity for this booking.",
                        )

                    reserved = booking_repo.atomically_reserve_trip_seats(
                        db=db,
                        trip_id=trip.id,
                        seats_needed=req.seat_count,
                        max_vehicle_passenger_capacity=int(trip.vehicle.passenger_seat_capacity),
                        now_utc=now,
                    )
                    if not reserved:
                        raise HTTPException(
                            status_code=status.HTTP_409_CONFLICT,
                            detail="Insufficient seats remaining on this shared trip.",
                        )
                    db.refresh(trip)

                # Branch B: Dispatching a new TripModel from a peer RideRequest match offer
                else:
                    cand_req = (
                        locked_reqs.get(offer.candidate_request_id)
                        if offer.candidate_request_id
                        else None
                    ) or offer.candidate_request
                    if not cand_req or cand_req.id == req.id:
                        raise HTTPException(
                            status_code=status.HTTP_409_CONFLICT,
                            detail="Associated peer candidate request is invalid or unavailable.",
                        )
                    if cand_req.user_id == caller_id:
                        raise HTTPException(
                            status_code=status.HTTP_409_CONFLICT,
                            detail="Self-booking forbidden: cannot match your own request.",
                        )
                    if cand_req.status != "active":
                        raise HTTPException(
                            status_code=status.HTTP_409_CONFLICT,
                            detail="Co-passenger ride request is no longer available. Please refresh matches.",
                        )
                    if ensure_utc(cand_req.departure_at) + timedelta(minutes=cand_req.time_window_mins) <= now:
                        cand_req.status = "expired"
                        cand_req.updated_at = now
                        db.commit()
                        raise HTTPException(
                            status_code=status.HTTP_409_CONFLICT,
                            detail="Co-passenger ride request has expired. Please refresh matches.",
                        )
                    if cand_req.user and not bool(getattr(cand_req.user, "is_active", True)):
                        raise HTTPException(
                            status_code=status.HTTP_409_CONFLICT,
                            detail="Co-passenger account is currently suspended. Please refresh matches.",
                        )
                    if booking_repo.get_active_booking_for_request(db, cand_req.id):
                        raise HTTPException(
                            status_code=status.HTTP_409_CONFLICT,
                            detail="Co-passenger request already has an active booking. Please refresh matches.",
                        )
                    if booking_repo.has_active_accepted_peer_offer_for_candidate(
                        db, cand_req.id, exclude_offer_id=offer.id
                    ):
                        raise HTTPException(
                            status_code=status.HTTP_409_CONFLICT,
                            detail="Co-passenger ride request has already been paired into another trip. Please refresh matches.",
                        )

                    if not offer.proposed_vehicle_id:
                        raise HTTPException(
                            status_code=status.HTTP_409_CONFLICT,
                            detail="No active verified driver vehicle is currently assigned to dispatch this offer.",
                        )
                    # Deterministic DAG lock order (Requests -> Driver -> Vehicle) prevents overlapping dispatch races
                    raw_veh = offer.proposed_vehicle or booking_repo.lock_vehicle_for_write(
                        db, offer.proposed_vehicle_id
                    )
                    locked_drv = (
                        booking_repo.lock_driver_for_write(db, raw_veh.driver_id)
                        if raw_veh and raw_veh.driver_id
                        else None
                    )
                    veh = booking_repo.lock_vehicle_for_write(db, offer.proposed_vehicle_id)
                    if (
                        not veh
                        or veh.status != "active"
                        or veh.verification_status != "verified"
                        or not locked_drv
                        or locked_drv.status != "active"
                        or locked_drv.verification_status != "verified"
                        or not locked_drv.user
                        or not bool(getattr(locked_drv.user, "is_active", True))
                        or (
                            locked_drv.license_expiry is not None
                            and ensure_utc(locked_drv.license_expiry) <= now
                        )
                    ):
                        raise HTTPException(
                            status_code=status.HTTP_409_CONFLICT,
                            detail="No active verified driver vehicle is currently assigned to dispatch this offer.",
                        )
                    if locked_drv.user_id in (caller_id, cand_req.user_id):
                        raise HTTPException(
                            status_code=status.HTTP_409_CONFLICT,
                            detail="Self-booking forbidden: driver cannot book passenger seats on their own vehicle.",
                        )
                    if req.seat_count + cand_req.seat_count > veh.passenger_seat_capacity:
                        raise HTTPException(
                            status_code=status.HTTP_409_CONFLICT,
                            detail="Vehicle passenger seat capacity is insufficient.",
                        )
                    if (
                        LUGGAGE_UNITS.get(req.luggage_tier, 1) + LUGGAGE_UNITS.get(cand_req.luggage_tier, 1)
                        > veh.luggage_capacity
                    ):
                        raise HTTPException(
                            status_code=status.HTTP_409_CONFLICT,
                            detail="Vehicle luggage capacity is insufficient.",
                        )
                    if (req.accessibility_needed or cand_req.accessibility_needed) and not veh.wheelchair_accessible:
                        raise HTTPException(
                            status_code=status.HTTP_409_CONFLICT,
                            detail="Assigned vehicle is not wheelchair-accessible.",
                        )

                    dep_utc = ensure_utc(req.departure_at)
                    est_dur_min = max(5, int(offer.estimated_pooled_duration_min))
                    booking_repo.assert_no_overlapping_trip(
                        db=db,
                        driver_id=locked_drv.id,
                        vehicle_id=veh.id,
                        dep_utc=dep_utc,
                        dur_min=est_dur_min,
                    )

                    trip = TripModel(
                        id=str(uuid.uuid4()),
                        driver_id=locked_drv.id,
                        vehicle_id=veh.id,
                        origin_location_id=req.pickup_location_id,
                        destination_location_id=req.drop_location_id,
                        status="upcoming",
                        scheduled_departure_at=dep_utc,
                        estimated_arrival_at=dep_utc + timedelta(minutes=est_dur_min),
                        seat_capacity=int(veh.passenger_seat_capacity),
                        seats_booked=int(req.seat_count),
                        total_distance_km=float(offer.estimated_pooled_distance_km),
                        total_duration_min=est_dur_min,
                        total_pooled_fare_inr=int(offer.estimated_solo_fare_inr),
                        created_at=now,
                        updated_at=now,
                    )
                    db.add(trip)
                    db.flush()

                # Create confirmed booking row for caller ONLY (never book unrelated co-riders!)
                booking = TripBookingModel(
                    id=str(uuid.uuid4()),
                    trip_id=trip.id,
                    user_id=caller_id,
                    ride_request_id=req.id,
                    match_offer_id=offer.id,
                    status="confirmed",
                    seats_allocated=int(req.seat_count),
                    solo_fare_inr=int(offer.estimated_solo_fare_inr),
                    pooled_fare_inr=int(offer.estimated_pooled_fare_inr),
                    savings_amount_inr=max(
                        0, int(offer.estimated_solo_fare_inr) - int(offer.estimated_pooled_fare_inr)
                    ),
                    savings_pct=0.0,
                    created_at=now,
                    updated_at=now,
                )
                db.add(booking)
                db.flush()

                # Add caller's pickup & dropoff stops tied to booking_id
                existing_stops = db.query(TripStopModel).filter_by(trip_id=trip.id).all()
                base_seq = max((s.sequence_order for s in existing_stops), default=0) + 100
                p_loc = req.pickup_location
                d_loc = req.drop_location
                db.add_all([
                    TripStopModel(
                        id=str(uuid.uuid4()),
                        trip_id=trip.id,
                        booking_id=booking.id,
                        location_id=p_loc.id,
                        sequence_order=base_seq + 1,
                        stop_type="pickup",
                        location_name=p_loc.name,
                        latitude=float(p_loc.latitude),
                        longitude=float(p_loc.longitude),
                        status="pending",
                        created_at=now,
                        updated_at=now,
                    ),
                    TripStopModel(
                        id=str(uuid.uuid4()),
                        trip_id=trip.id,
                        booking_id=booking.id,
                        location_id=d_loc.id,
                        sequence_order=base_seq + 2,
                        stop_type="dropoff",
                        location_name=d_loc.name,
                        latitude=float(d_loc.latitude),
                        longitude=float(d_loc.longitude),
                        status="pending",
                        created_at=now,
                        updated_at=now,
                    ),
                ])

                # Transition offer & requester's ride request + cancel sibling pending offers
                offer.status = "accepted"
                offer.accepted_at = now
                offer.updated_at = now
                req.status = "matched"
                req.updated_at = now
                booking_repo.cancel_sibling_pending_offers(db, req.id, offer.id, now)
                db.flush()

                _resequence_stops_and_recalculate_fares(db, trip, now)
                booking_id = booking.id
                notify_driver_uid = (
                    str(trip.driver.user_id)
                    if trip.driver and trip.driver.user_id
                    else (
                        str(offer.proposed_vehicle.driver.user_id)
                        if offer.proposed_vehicle and offer.proposed_vehicle.driver
                        else None
                    )
                )
                notify_trip_id = str(trip.id)
                notify_seats = int(booking.seats_allocated)
                orig_label = (
                    trip.origin_location.name
                    if trip.origin_location
                    else p_loc.name
                )
                dest_label = (
                    trip.destination_location.name
                    if trip.destination_location
                    else d_loc.name
                )
                notify_route_label = f"{orig_label} to {dest_label}"

    except HTTPException:
        raise
    except IntegrityError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Booking could not be completed due to a concurrency or constraint conflict.",
        ) from exc

    reloaded = booking_repo.get_booking_by_id(db, booking_id)
    if not idempotent_retry and reloaded is not None:
        specs = [
            notification_service.PendingNotificationSpec(
                user_id=caller_id,
                category="booking",
                event_key="booking_confirmed",
                title="Booking Confirmed",
                message=(
                    f"Confirmed {notify_seats} seat(s) on {notify_route_label} "
                    f"(pooled share ₹{int(reloaded.pooled_fare_inr)})."
                ),
                related_entity_type="booking",
                related_entity_id=reloaded.id,
                dedupe_key=f"booking_confirmed:{reloaded.id}",
                metadata={
                    "trip_id": reloaded.trip_id,
                    "seats": notify_seats,
                    "fare_inr": int(reloaded.pooled_fare_inr),
                },
            )
        ]
        if notify_driver_uid and notify_driver_uid != caller_id and notify_trip_id:
            specs.append(
                notification_service.PendingNotificationSpec(
                    user_id=notify_driver_uid,
                    category="driver_fleet",
                    event_key="driver_new_booking",
                    title="New Passenger Seat Reservation",
                    message=(
                        f"{notify_seats} passenger seat(s) booked on your "
                        f"{notify_route_label} trip ({int(reloaded.trip.seats_booked)}/"
                        f"{int(reloaded.trip.seat_capacity)} seats filled)."
                    ),
                    related_entity_type="driver_trip",
                    related_entity_id=notify_trip_id,
                    dedupe_key=f"driver_bk_new:{reloaded.id}",
                    metadata={
                        "trip_id": notify_trip_id,
                        "seats": notify_seats,
                    },
                )
            )
        notification_service.dispatch_safe_batch(db, specs, now)
    return serialize_booking_detail(reloaded, caller_id), idempotent_retry


def list_user_bookings(
    db: Session,
    current_user: UserModel,
    status_filter: Optional[str] = None,
    limit: int = 50,
    offset: int = 0,
) -> List[BookingDetailResponse]:
    allowed_statuses = {"pending", "confirmed", "boarded", "completed", "cancelled"}
    if status_filter and status_filter not in allowed_statuses:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid booking status filter '{status_filter}'. Allowed: {sorted(allowed_statuses)}.",
        )
    is_admin = getattr(current_user, "role", "commuter") == "admin"
    scoped_uid = None if is_admin else str(current_user.id)
    rows = booking_repo.list_bookings_for_user(
        db=db, user_id=scoped_uid, status_filter=status_filter, limit=limit, offset=offset
    )
    return [serialize_booking_detail(r, str(current_user.id)) for r in rows]


def get_authorized_booking(
    db: Session,
    current_user: UserModel,
    booking_id: str,
) -> BookingDetailResponse:
    booking = booking_repo.get_booking_by_id(db, booking_id)
    if not booking:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Booking not found.",
        )
    is_admin = getattr(current_user, "role", "commuter") == "admin"
    caller_id = str(current_user.id)
    if not is_admin and booking.user_id != caller_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access forbidden: you do not have permission to view this booking.",
        )
    return serialize_booking_detail(booking, caller_id)


def cancel_authorized_booking(
    db: Session,
    current_user: UserModel,
    booking_id: str,
    reason: Optional[str] = None,
    now_utc: Optional[datetime] = None,
) -> BookingDetailResponse:
    """
    Atomically cancel an authorized booking, release seats safely on its trip,
    update related offer/request/stops, and preserve the cancelled booking row.
    """
    now = now_utc or datetime.now(timezone.utc)
    caller_id = str(current_user.id)
    is_admin = getattr(current_user, "role", "commuter") == "admin"
    clean_reason = (reason or "").strip() or "Change of travel plans"
    notify_bk_uid: Optional[str] = None
    notify_drv_uid: Optional[str] = None
    notify_trip_id: Optional[str] = None
    notify_route_label: str = "Shared trip"
    notify_seats: int = 1

    with booking_repo.atomic_write_transaction(db):
        booking = booking_repo.get_booking_by_id(db, booking_id)
        if not booking:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Booking not found.",
            )
        if not is_admin and booking.user_id != caller_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access forbidden: you are not authorized to cancel this booking.",
            )

        validate_transition("booking", booking.status, "cancelled", ALLOWED_BOOKING_TRANSITIONS)

        trip = booking_repo.lock_trip_for_write(db, booking.trip_id)
        if not trip or trip.status in ("completed", "cancelled", "in_progress"):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Cannot cancel booking on trip with status '{trip.status if trip else 'missing'}'.",
            )

        marked = booking_repo.atomically_mark_booking_cancelled(db, booking.id, clean_reason, now)
        if not marked:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Booking was already cancelled or modified concurrently.",
            )
        db.expire(booking)

        released = booking_repo.atomically_release_trip_seats(
            db, trip.id, int(booking.seats_allocated), now
        )
        if not released:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Unable to release seats consistently on parent trip.",
            )

        # Cancel stops tied specifically to this booking
        booking_stops = (
            db.query(TripStopModel)
            .filter(
                TripStopModel.booking_id == booking.id,
                TripStopModel.status != "cancelled",
            )
            .all()
        )
        for st in booking_stops:
            st.status = "cancelled"
            st.updated_at = now

        # Update originating ride_request and match_offer cleanly
        if booking.ride_request_id:
            req = db.query(RideRequestModel).filter_by(id=booking.ride_request_id).first()
            if req and req.status == "matched":
                req.status = "cancelled"
                req.updated_at = now

        if booking.match_offer_id:
            offer = db.query(MatchOfferModel).filter_by(id=booking.match_offer_id).first()
            if offer and offer.status == "accepted":
                offer.status = "cancelled"
                offer.updated_at = now

        db.flush()
        db.refresh(trip)

        remaining_active = booking_repo.list_active_bookings_for_trip(db, trip.id)
        if not remaining_active and trip.seats_booked == 0:
            has_driver_schedule = any(
                st.stop_type == "waypoint"
                and st.booking_id is None
                and st.status != "cancelled"
                for st in (trip.stops or [])
            )
            if has_driver_schedule:
                # Preserve driver-published corridor trips cleanly so new riders can still join
                _rebalance_unbooked_driver_trip(db, trip, now)
            else:
                trip.status = "cancelled"
                trip.cancelled_at = now
                trip.cancellation_reason = "All passenger bookings cancelled"
                trip.total_pooled_fare_inr = 0
                trip.updated_at = now
        else:
            _resequence_stops_and_recalculate_fares(db, trip, now)

        notify_bk_uid = str(booking.user_id)
        notify_drv_uid = (
            str(trip.driver.user_id)
            if trip.driver and trip.driver.user_id
            else None
        )
        notify_trip_id = str(trip.id)
        notify_seats = int(booking.seats_allocated)
        o_name = trip.origin_location.name if trip.origin_location else "Origin"
        d_name = (
            trip.destination_location.name
            if trip.destination_location
            else "Destination"
        )
        notify_route_label = f"{o_name} to {d_name}"

    reloaded = booking_repo.get_booking_by_id(db, booking_id)
    if notify_trip_id and notify_bk_uid:
        tracking_service.safe_revalidate_subscriber(
            db,
            notify_trip_id,
            notify_bk_uid,
            reason="Booking cancelled; live tracking access revoked.",
        )
    if reloaded is not None and notify_bk_uid:
        specs = [
            notification_service.PendingNotificationSpec(
                user_id=notify_bk_uid,
                category="booking",
                event_key="booking_cancelled",
                title="Booking Cancelled",
                message=(
                    f"Your booking on {notify_route_label} ({notify_seats} seat(s)) "
                    f"has been cancelled ({clean_reason})."
                ),
                related_entity_type="booking",
                related_entity_id=reloaded.id,
                dedupe_key=f"booking_cancelled:{reloaded.id}",
                metadata={"trip_id": notify_trip_id, "seats": notify_seats},
            )
        ]
        if notify_drv_uid and notify_drv_uid != notify_bk_uid and notify_trip_id:
            specs.append(
                notification_service.PendingNotificationSpec(
                    user_id=notify_drv_uid,
                    category="driver_fleet",
                    event_key="driver_booking_cancelled",
                    title="Passenger Booking Cancelled",
                    message=(
                        f"A passenger released {notify_seats} seat(s) on your "
                        f"{notify_route_label} trip ({int(reloaded.trip.seats_booked)}/"
                        f"{int(reloaded.trip.seat_capacity)} seats occupied)."
                    ),
                    related_entity_type="driver_trip",
                    related_entity_id=notify_trip_id,
                    dedupe_key=f"driver_bk_cancel:{reloaded.id}",
                    metadata={"trip_id": notify_trip_id, "seats": notify_seats},
                )
            )
        notification_service.dispatch_safe_batch(db, specs, now)
    return serialize_booking_detail(reloaded, caller_id)


def get_authorized_shared_trip(
    db: Session,
    current_user: UserModel,
    trip_id: str,
) -> SharedTripDetailResponse:
    """
    Return privacy-safe shared trip details only to trip participants (active or historical),
    assigned driver, or administrator.
    """
    trip = booking_repo.get_trip_with_details(db, trip_id)
    if not trip:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Shared trip not found.",
        )

    caller_id = str(current_user.id)
    is_admin = getattr(current_user, "role", "commuter") == "admin"
    is_driver = bool(trip.driver and trip.driver.user_id == caller_id)
    is_participant = any(b.user_id == caller_id for b in (trip.bookings or []))

    if not (is_admin or is_driver or is_participant):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access forbidden: you are not a participant or assigned driver on this trip.",
        )

    return serialize_shared_trip_detail(trip, caller_id)
