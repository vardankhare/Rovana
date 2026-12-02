"""
Real Database-Backed Matching & Persistent Offer Service (Day 6 Phase 2C).

Evaluates active `RideRequestModel` and open `TripModel` entities from SQLite/PostgreSQL
using existing geometric & fare modules, enforcing user isolation, directional/spatial
corridors, UTC midnight-safe time bounds, capacity, luggage, and accessibility constraints.
Zero dependency on mock_data.py or legacy `'usr_anonymous'` records.
"""

from datetime import datetime, timedelta, timezone
import math
import os
from typing import Any, Dict, List, Optional, Tuple
import uuid

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from ..engine.fare_calculator import calculate_fare_allocation
from ..engine.geo import (
    angular_difference,
    calculate_bearing,
    calculate_route_overlap,
    estimate_road_distance,
    estimate_travel_time_minutes,
)
from ..engine.matcher import minutes_to_time_str, solve_optimal_sequence
from ..models import (
    MatchOfferModel,
    RideRequestModel,
    TripModel,
    UserModel,
    VehicleModel,
)
from ..repositories import booking_repo, match_offer_repo, ride_request_repo
from ..schemas_normalized import (
    MatchOfferResponse,
    MatchOfferRunResponse,
    PublicStopPreview,
    PublicVehicleSummary,
)
from . import notification_service
from .matching_config import (
    DEFAULT_MATCHING_CONFIG,
    LUGGAGE_UNITS,
    MatchingConfig,
)
from .ride_request_service import ensure_utc, get_authorized_ride_request


def _vehicle_for_peer_pair(
    fleet: List[VehicleModel],
    total_seats: int,
    total_luggage_units: int,
    needs_accessibility: bool,
    config: MatchingConfig,
    db: Optional[Session] = None,
    dep_utc: Optional[datetime] = None,
    est_duration_min: int = 30,
    has_registered_vehicles: bool = False,
) -> Tuple[bool, Optional[VehicleModel], str]:
    """
    Validate seat capacity, luggage space, accessibility, and schedule availability against
    verified active DB fleet, or safe dev-only fallback when zero fleet vehicles exist in DB.
    Never matches using unverified fleet or unassigned fallback in production.
    """
    if fleet:
        for v in fleet:
            if (
                v.passenger_seat_capacity >= total_seats
                and v.luggage_capacity >= total_luggage_units
                and (not needs_accessibility or v.wheelchair_accessible)
            ):
                if (
                    db is not None
                    and dep_utc is not None
                    and booking_repo.has_overlapping_trip_for_driver_or_vehicle(
                        db=db,
                        driver_id=v.driver_id,
                        vehicle_id=v.id,
                        dep_utc=dep_utc,
                        dur_min=est_duration_min,
                    )
                ):
                    continue
                pricing_cat = "Sedan" if v.category == "EV" else v.category
                return True, v, pricing_cat
        return False, None, "Sedan"

    is_prod = os.getenv("ENVIRONMENT", "development").strip().lower() == "production"
    if is_prod or has_registered_vehicles:
        return False, None, "Sedan"

    # Dev-only fallback when database contains zero registered vehicles
    if needs_accessibility:
        return False, None, "Sedan"
    if total_seats > config.default_unassigned_seat_cap:
        return False, None, "Sedan"
    if total_luggage_units > config.default_unassigned_luggage_cap:
        return False, None, "Sedan"
    return True, None, "Sedan"


def _min_road_distance_to_polyline(
    lat: float,
    lng: float,
    polyline: List[Tuple[float, float]],
) -> float:
    """Approximate minimum road distance (km) from a point to a corridor polyline."""
    if not polyline:
        return 9999.0
    if len(polyline) == 1:
        return estimate_road_distance(lat, lng, polyline[0][0], polyline[0][1])

    cos_lat = math.cos(math.radians(lat))
    km_per_deg_lat = 111.132
    km_per_deg_lon = 111.320 * cos_lat

    best_direct = float("inf")
    for idx in range(len(polyline) - 1):
        ax, ay = polyline[idx][1] * km_per_deg_lon, polyline[idx][0] * km_per_deg_lat
        bx, by = polyline[idx + 1][1] * km_per_deg_lon, polyline[idx + 1][0] * km_per_deg_lat
        px, py = lng * km_per_deg_lon, lat * km_per_deg_lat
        abx, aby = bx - ax, by - ay
        ab_len2 = abx * abx + aby * aby
        if ab_len2 <= 1e-9:
            d = math.hypot(px - ax, py - ay)
        else:
            t = max(0.0, min(1.0, ((px - ax) * abx + (py - ay) * aby) / ab_len2))
            proj_x = ax + t * abx
            proj_y = ay + t * aby
            d = math.hypot(px - proj_x, py - proj_y)
        if d < best_direct:
            best_direct = d

    if best_direct < 0.1:
        return 0.5
    return round(best_direct * 1.28, 1)


def _compute_route_metrics(
    u_req: RideRequestModel,
    c_id: str,
    c_p_id: str,
    c_p_name: str,
    c_p_lat: float,
    c_p_lng: float,
    c_d_id: str,
    c_d_name: str,
    c_d_lat: float,
    c_d_lng: float,
    c_dep_utc: datetime,
    c_max_detour_km: float,
    cab_category: str,
    config: MatchingConfig,
    corridor_polyline: Optional[List[Tuple[float, float]]] = None,
) -> Optional[Dict[str, Any]]:
    """
    Compute spatial corridor compatibility, stop ordering, bidirectional detours,
    fare allocation, and explainable score without exposing private identity data.
    """
    u_pick = u_req.pickup_location
    u_drop = u_req.drop_location
    u_dep_utc = ensure_utc(u_req.departure_at)

    # 1. Proximity checks: peer-to-peer checks endpoint distances; shared trips check corridor polyline
    if corridor_polyline and len(corridor_polyline) >= 2:
        pickup_sep = _min_road_distance_to_polyline(
            float(u_pick.latitude), float(u_pick.longitude), corridor_polyline
        )
        drop_sep = _min_road_distance_to_polyline(
            float(u_drop.latitude), float(u_drop.longitude), corridor_polyline
        )
    else:
        pickup_sep = estimate_road_distance(u_pick.latitude, u_pick.longitude, c_p_lat, c_p_lng)
        drop_sep = estimate_road_distance(u_drop.latitude, u_drop.longitude, c_d_lat, c_d_lng)
    if pickup_sep > config.max_pickup_separation_km or drop_sep > config.max_dropoff_separation_km:
        return None

    # 2. Directional alignment check
    u_bearing = calculate_bearing(u_pick.latitude, u_pick.longitude, u_drop.latitude, u_drop.longitude)
    c_bearing = calculate_bearing(c_p_lat, c_p_lng, c_d_lat, c_d_lng)
    if angular_difference(u_bearing, c_bearing) > config.max_bearing_diff_deg:
        return None

    # 3. Spatial corridor overlap check
    overlap = calculate_route_overlap(
        (u_pick.latitude, u_pick.longitude),
        (u_drop.latitude, u_drop.longitude),
        (c_p_lat, c_p_lng),
        (c_d_lat, c_d_lng),
    )
    if overlap < config.min_route_overlap:
        return None

    # 4. Optimal stop sequencing (anonymized passenger labels only!)
    stops_raw = [
        {
            "type": "pickup",
            "passenger_id": "requester",
            "passenger_name": "You",
            "location_id": u_pick.id,
            "location_name": u_pick.name,
            "lat": float(u_pick.latitude),
            "lng": float(u_pick.longitude),
            "is_user": True,
        },
        {
            "type": "dropoff",
            "passenger_id": "requester",
            "passenger_name": "You",
            "location_id": u_drop.id,
            "location_name": u_drop.name,
            "lat": float(u_drop.latitude),
            "lng": float(u_drop.longitude),
            "is_user": True,
        },
        {
            "type": "pickup",
            "passenger_id": "co_rider",
            "passenger_name": "Co-passenger",
            "location_id": c_p_id,
            "location_name": c_p_name,
            "lat": float(c_p_lat),
            "lng": float(c_p_lng),
            "is_user": False,
        },
        {
            "type": "dropoff",
            "passenger_id": "co_rider",
            "passenger_name": "Co-passenger",
            "location_id": c_d_id,
            "location_name": c_d_name,
            "lat": float(c_d_lat),
            "lng": float(c_d_lng),
            "is_user": False,
        },
    ]

    optimal_stops, pooled_distance = solve_optimal_sequence(stops_raw)

    # 5. Bidirectional detour limits
    u_solo_dist = estimate_road_distance(u_pick.latitude, u_pick.longitude, u_drop.latitude, u_drop.longitude)
    c_solo_dist = estimate_road_distance(c_p_lat, c_p_lng, c_d_lat, c_d_lng)

    u_pick_idx = next(i for i, s in enumerate(optimal_stops) if s["passenger_id"] == "requester" and s["type"] == "pickup")
    u_drop_idx = next(i for i, s in enumerate(optimal_stops) if s["passenger_id"] == "requester" and s["type"] == "dropoff")
    u_shared_dist = sum(
        estimate_road_distance(
            optimal_stops[i]["lat"], optimal_stops[i]["lng"],
            optimal_stops[i + 1]["lat"], optimal_stops[i + 1]["lng"],
        )
        for i in range(u_pick_idx, u_drop_idx)
    )
    u_detour = round(max(0.0, u_shared_dist - u_solo_dist), 1)
    if u_detour > u_req.max_detour_km:
        return None

    c_pick_idx = next(i for i, s in enumerate(optimal_stops) if s["passenger_id"] == "co_rider" and s["type"] == "pickup")
    c_drop_idx = next(i for i, s in enumerate(optimal_stops) if s["passenger_id"] == "co_rider" and s["type"] == "dropoff")
    c_shared_dist = sum(
        estimate_road_distance(
            optimal_stops[i]["lat"], optimal_stops[i]["lng"],
            optimal_stops[i + 1]["lat"], optimal_stops[i + 1]["lng"],
        )
        for i in range(c_pick_idx, c_drop_idx)
    )
    c_detour = round(max(0.0, c_shared_dist - c_solo_dist), 1)
    if c_detour > c_max_detour_km:
        return None

    # 6. Timing & fare calculation
    pooled_duration = estimate_travel_time_minutes(pooled_distance)
    time_diff_mins = abs((c_dep_utc - u_dep_utc).total_seconds()) / 60.0
    earliest_dep = min(u_dep_utc, c_dep_utc)
    cur_mins = earliest_dep.hour * 60 + earliest_dep.minute

    stops_preview = []
    for s_idx, st in enumerate(optimal_stops):
        if s_idx > 0:
            leg_dist = estimate_road_distance(
                optimal_stops[s_idx - 1]["lat"], optimal_stops[s_idx - 1]["lng"],
                st["lat"], st["lng"],
            )
            cur_mins += estimate_travel_time_minutes(leg_dist)
        stops_preview.append({
            "sequence_order": s_idx + 1,
            "stop_type": st["type"],
            "location_name": st["location_name"],
            "latitude": round(st["lat"], 6),
            "longitude": round(st["lng"], 6),
            "estimated_time": minutes_to_time_str(cur_mins),
            "is_requester": bool(st["is_user"]),
        })

    fare_summary = calculate_fare_allocation(
        passengers=[
            {
                "passenger_id": "requester",
                "passenger_name": "You",
                "solo_distance_km": u_solo_dist,
                "solo_duration_min": estimate_travel_time_minutes(u_solo_dist),
                "detour_km": u_detour,
            },
            {
                "passenger_id": "co_rider",
                "passenger_name": "Co-passenger",
                "solo_distance_km": c_solo_dist,
                "solo_duration_min": estimate_travel_time_minutes(c_solo_dist),
                "detour_km": c_detour,
            },
        ],
        pooled_distance_km=pooled_distance,
        pooled_duration_min=pooled_duration,
        category=cab_category,
    )
    req_breakdown = next(b for b in fare_summary.passenger_breakdowns if b.passenger_id == "requester")

    score = int(
        round(
            (overlap * 40.0)
            + (max(0.0, 1.0 - (u_detour / max(u_req.max_detour_km, 0.5))) * 30.0)
            + (max(0.0, 1.0 - (time_diff_mins / 60.0)) * 20.0)
            + (min(1.0, req_breakdown.savings_percentage / 45.0) * 10.0)
        )
    )
    score = max(0, min(100, score))

    return {
        "candidate_sort_id": c_id,
        "match_score": score,
        "overlap_pct": round(overlap * 100.0, 1),
        "detour_km": u_detour,
        "estimated_pooled_distance_km": float(pooled_distance),
        "estimated_pooled_duration_min": int(pooled_duration),
        "estimated_solo_fare_inr": int(req_breakdown.solo_fare),
        "estimated_pooled_fare_inr": int(req_breakdown.pooled_fare),
        "estimated_total_fare_inr": int(fare_summary.total_pooled_fare),
        "stops_preview_json": stops_preview,
    }


def serialize_match_offer(offer: MatchOfferModel) -> MatchOfferResponse:
    """Project `MatchOfferModel` cleanly without leaking sensitive user/driver profile details."""
    corridor = None
    if offer.candidate_request and offer.candidate_request.pickup_location and offer.candidate_request.drop_location:
        corridor = f"{offer.candidate_request.pickup_location.name} -> {offer.candidate_request.drop_location.name}"
    elif offer.target_trip and offer.target_trip.origin_location and offer.target_trip.destination_location:
        corridor = f"{offer.target_trip.origin_location.name} -> {offer.target_trip.destination_location.name}"

    veh_summary = None
    if offer.proposed_vehicle is not None:
        veh_summary = PublicVehicleSummary(
            category=offer.proposed_vehicle.category,
            make_model=offer.proposed_vehicle.make_model,
            wheelchair_accessible=bool(offer.proposed_vehicle.wheelchair_accessible),
            passenger_seat_capacity=int(offer.proposed_vehicle.passenger_seat_capacity),
        )

    raw_stops = offer.stops_preview_json if isinstance(offer.stops_preview_json, list) else []
    stops = [PublicStopPreview(**s) for s in raw_stops]

    return MatchOfferResponse(
        id=offer.id,
        requester_request_id=offer.requester_request_id,
        offer_type="shared_trip" if offer.target_trip_id else "peer_request",
        status=offer.status,
        match_score=offer.match_score,
        overlap_pct=offer.overlap_pct,
        detour_km=offer.detour_km,
        estimated_pooled_distance_km=offer.estimated_pooled_distance_km,
        estimated_pooled_duration_min=offer.estimated_pooled_duration_min,
        estimated_solo_fare_inr=offer.estimated_solo_fare_inr,
        estimated_pooled_fare_inr=offer.estimated_pooled_fare_inr,
        estimated_savings_inr=max(0, offer.estimated_solo_fare_inr - offer.estimated_pooled_fare_inr),
        estimated_total_fare_inr=offer.estimated_total_fare_inr,
        corridor_summary=corridor,
        vehicle_summary=veh_summary,
        stops_preview=stops,
        expires_at=ensure_utc(offer.expires_at),
        accepted_at=ensure_utc(offer.accepted_at) if offer.accepted_at else None,
        rejected_at=ensure_utc(offer.rejected_at) if offer.rejected_at else None,
        created_at=ensure_utc(offer.created_at),
        updated_at=ensure_utc(offer.updated_at),
    )


def run_matching_for_request(
    db: Session,
    current_user: UserModel,
    request_id: str,
    max_results: int = 5,
    config: MatchingConfig = DEFAULT_MATCHING_CONFIG,
    now_utc: Optional[datetime] = None,
) -> MatchOfferRunResponse:
    """
    Execute real DB-backed matching for an eligible normalized ride request and
    idempotently persist top offers into `match_offers`.
    """
    now = now_utc or datetime.now(timezone.utc)

    # 1. Maintain lifecycle consistency: expire past active requests & stale offers
    ride_request_repo.expire_past_active_requests(db, now)
    expired_stale = match_offer_repo.expire_stale_offers(db, now, requester_user_id=current_user.id)

    # 2. Load & authorize requester ride request (must be active & unexpired)
    req = get_authorized_ride_request(
        db, current_user, request_id, require_eligible_for_matching=True, now_utc=now
    )
    if not req.pickup_location or not req.drop_location:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Ride request references invalid location data.",
        )

    u_dep_utc = ensure_utc(req.departure_at)
    horizon_delta = timedelta(minutes=config.candidate_query_horizon_mins)
    win_start = u_dep_utc - horizon_delta
    win_end = u_dep_utc + horizon_delta

    rejected_cands, rejected_trips = match_offer_repo.find_rejected_targets_for_request(db, req.id)
    fleet = ride_request_repo.list_active_verified_vehicles(db, now_utc=now)
    has_registered_vehicles = db.query(VehicleModel.id).first() is not None

    candidate_proposals: List[Dict[str, Any]] = []

    # 3. Evaluate peer active user RideRequests from DB (strictly excluding self & expired/cancelled)
    peer_candidates = ride_request_repo.list_eligible_peer_candidates(
        db,
        exclude_user_id=req.user_id,
        exclude_request_id=req.id,
        window_start_utc=win_start,
        window_end_utc=win_end,
    )
    for cand in peer_candidates:
        if cand.id in rejected_cands:
            continue
        if not cand.pickup_location or not cand.drop_location:
            continue
        c_dep_utc = ensure_utc(cand.departure_at)
        if c_dep_utc + timedelta(minutes=cand.time_window_mins) < now:
            continue

        # Symmetric time window check (UTC subtraction handles midnight crossings accurately)
        allowed_secs = (
            min(req.time_window_mins, cand.time_window_mins) + config.time_compatibility_buffer_mins
        ) * 60
        if abs((c_dep_utc - u_dep_utc).total_seconds()) > allowed_secs:
            continue

        total_seats = req.seat_count + cand.seat_count
        total_luggage = LUGGAGE_UNITS.get(req.luggage_tier, 1) + LUGGAGE_UNITS.get(cand.luggage_tier, 1)
        needs_access = bool(req.accessibility_needed or cand.accessibility_needed)

        est_dur = estimate_travel_time_minutes(
            estimate_road_distance(
                float(req.pickup_location.latitude),
                float(req.pickup_location.longitude),
                float(req.drop_location.latitude),
                float(req.drop_location.longitude),
            )
        )
        ok_veh, chosen_veh, category = _vehicle_for_peer_pair(
            fleet,
            total_seats,
            total_luggage,
            needs_access,
            config,
            db=db,
            dep_utc=u_dep_utc,
            est_duration_min=est_dur,
            has_registered_vehicles=has_registered_vehicles,
        )
        if not ok_veh:
            continue

        computed = _compute_route_metrics(
            u_req=req,
            c_id=cand.id,
            c_p_id=cand.pickup_location.id,
            c_p_name=cand.pickup_location.name,
            c_p_lat=float(cand.pickup_location.latitude),
            c_p_lng=float(cand.pickup_location.longitude),
            c_d_id=cand.drop_location.id,
            c_d_name=cand.drop_location.name,
            c_d_lat=float(cand.drop_location.latitude),
            c_d_lng=float(cand.drop_location.longitude),
            c_dep_utc=c_dep_utc,
            c_max_detour_km=float(cand.max_detour_km),
            cab_category=category,
            config=config,
        )
        if computed:
            computed.update({
                "candidate_request_id": cand.id,
                "target_trip_id": None,
                "proposed_vehicle_id": chosen_veh.id if chosen_veh else None,
            })
            candidate_proposals.append(computed)

    # 4. Evaluate open shared DB Trips (real active verified driver + verified vehicle)
    open_trips = ride_request_repo.list_eligible_open_trips(
        db,
        exclude_user_id=req.user_id,
        needed_seats=req.seat_count,
        window_start_utc=win_start,
        window_end_utc=win_end,
        min_departure_cutoff_utc=now - timedelta(minutes=15),
        now_utc=now,
    )
    for trip in open_trips:
        if trip.id in rejected_trips or not trip.vehicle:
            continue
        if trip.vehicle.verification_status != "verified" or trip.vehicle.status != "active":
            continue

        trip_accessible = (
            bool(trip.vehicle.wheelchair_accessible)
            if trip.accessibility_available is None
            else (bool(trip.accessibility_available) and bool(trip.vehicle.wheelchair_accessible))
        )
        if req.accessibility_needed and not trip_accessible:
            continue

        trip_luggage_cap = (
            int(trip.vehicle.luggage_capacity)
            if trip.luggage_capacity_units is None
            else min(int(trip.luggage_capacity_units), int(trip.vehicle.luggage_capacity))
        )
        existing_luggage = sum(
            LUGGAGE_UNITS.get(b.ride_request.luggage_tier, 1)
            for b in (trip.bookings or [])
            if b.status in ("pending", "confirmed", "boarded") and b.ride_request is not None
        )
        if existing_luggage + LUGGAGE_UNITS.get(req.luggage_tier, 1) > trip_luggage_cap:
            continue

        t_dep_utc = ensure_utc(trip.scheduled_departure_at)
        if t_dep_utc + timedelta(minutes=15) <= now:
            continue
        allowed_trip_secs = (req.time_window_mins + config.time_compatibility_buffer_mins) * 60
        if abs((t_dep_utc - u_dep_utc).total_seconds()) > allowed_trip_secs:
            continue

        if trip.origin_location and trip.destination_location:
            t_p_id, t_p_name = trip.origin_location.id, trip.origin_location.name
            t_p_lat, t_p_lng = float(trip.origin_location.latitude), float(trip.origin_location.longitude)
            t_d_id, t_d_name = trip.destination_location.id, trip.destination_location.name
            t_d_lat, t_d_lng = float(trip.destination_location.latitude), float(trip.destination_location.longitude)
        elif len(trip.stops) >= 2:
            s_first, s_last = trip.stops[0], trip.stops[-1]
            t_p_id = s_first.location_id or s_first.id
            t_p_name = s_first.location_name
            t_p_lat, t_p_lng = float(s_first.latitude), float(s_first.longitude)
            t_d_id = s_last.location_id or s_last.id
            t_d_name = s_last.location_name
            t_d_lat, t_d_lng = float(s_last.latitude), float(s_last.longitude)
        else:
            continue

        corridor_pts: List[Tuple[float, float]] = [(t_p_lat, t_p_lng)]
        for st in sorted(trip.stops or [], key=lambda s: s.sequence_order):
            if st.status != "cancelled":
                corridor_pts.append((float(st.latitude), float(st.longitude)))
        corridor_pts.append((t_d_lat, t_d_lng))

        pricing_cat = "Sedan" if trip.vehicle.category == "EV" else trip.vehicle.category
        computed = _compute_route_metrics(
            u_req=req,
            c_id=trip.id,
            c_p_id=t_p_id,
            c_p_name=t_p_name,
            c_p_lat=t_p_lat,
            c_p_lng=t_p_lng,
            c_d_id=t_d_id,
            c_d_name=t_d_name,
            c_d_lat=t_d_lat,
            c_d_lng=t_d_lng,
            c_dep_utc=t_dep_utc,
            c_max_detour_km=req.max_detour_km,
            cab_category=pricing_cat,
            config=config,
            corridor_polyline=corridor_pts,
        )
        if computed:
            computed.update({
                "candidate_request_id": None,
                "target_trip_id": trip.id,
                "proposed_vehicle_id": trip.vehicle.id,
            })
            candidate_proposals.append(computed)

    # 5. Sort deterministically and cap to max_results
    candidate_proposals.sort(
        key=lambda p: (-p["match_score"], p["detour_km"], p["candidate_sort_id"])
    )
    selected = candidate_proposals[:max_results]

    # 6. Persist idempotently in `match_offers` (reuse active pending offer if same pair)
    persisted_offers: List[MatchOfferModel] = []
    newly_created_offers: List[MatchOfferModel] = []
    offer_expires_at = now + timedelta(minutes=config.offer_ttl_minutes)

    for prop in selected:
        existing = match_offer_repo.find_existing_pending_for_target(
            db=db,
            requester_request_id=req.id,
            candidate_request_id=prop["candidate_request_id"],
            target_trip_id=prop["target_trip_id"],
            now_utc=now,
        )
        if existing is not None:
            existing.proposed_vehicle_id = prop["proposed_vehicle_id"]
            existing.match_score = prop["match_score"]
            existing.overlap_pct = prop["overlap_pct"]
            existing.detour_km = prop["detour_km"]
            existing.estimated_pooled_distance_km = prop["estimated_pooled_distance_km"]
            existing.estimated_pooled_duration_min = prop["estimated_pooled_duration_min"]
            existing.estimated_solo_fare_inr = prop["estimated_solo_fare_inr"]
            existing.estimated_pooled_fare_inr = prop["estimated_pooled_fare_inr"]
            existing.estimated_total_fare_inr = prop["estimated_total_fare_inr"]
            existing.stops_preview_json = prop["stops_preview_json"]
            persisted_offers.append(existing)
        else:
            offer = MatchOfferModel(
                id=str(uuid.uuid4()),
                requester_user_id=req.user_id,
                requester_request_id=req.id,
                candidate_request_id=prop["candidate_request_id"],
                target_trip_id=prop["target_trip_id"],
                proposed_vehicle_id=prop["proposed_vehicle_id"],
                status="pending",
                match_score=prop["match_score"],
                overlap_pct=prop["overlap_pct"],
                detour_km=prop["detour_km"],
                estimated_pooled_distance_km=prop["estimated_pooled_distance_km"],
                estimated_pooled_duration_min=prop["estimated_pooled_duration_min"],
                estimated_solo_fare_inr=prop["estimated_solo_fare_inr"],
                estimated_pooled_fare_inr=prop["estimated_pooled_fare_inr"],
                estimated_total_fare_inr=prop["estimated_total_fare_inr"],
                stops_preview_json=prop["stops_preview_json"],
                expires_at=offer_expires_at,
                created_at=now,
                updated_at=now,
            )
            db.add(offer)
            persisted_offers.append(offer)
            newly_created_offers.append(offer)

    db.commit()
    if newly_created_offers:
        specs = [
            notification_service.PendingNotificationSpec(
                user_id=str(req.user_id),
                category="match",
                event_key="match_offer_available",
                title="New Shared Ride Match Available",
                message=(
                    f"Matched option for {req.pickup_location.name} to "
                    f"{req.drop_location.name} (est. ₹{off.estimated_pooled_fare_inr}, "
                    f"score {off.match_score}%)."
                ),
                related_entity_type="match_offer",
                related_entity_id=off.id,
                dedupe_key=f"match_offer_new:{off.id}",
                metadata={
                    "request_id": req.id,
                    "match_score": int(off.match_score),
                    "pooled_fare_inr": int(off.estimated_pooled_fare_inr),
                },
                expires_at=offer_expires_at,
            )
            for off in newly_created_offers
        ]
        notification_service.dispatch_safe_batch(db, specs, now)
    reloaded = [match_offer_repo.get_by_id(db, o.id) or o for o in persisted_offers]
    return MatchOfferRunResponse(
        request_id=req.id,
        offers_count=len(reloaded),
        expired_stale_count=expired_stale,
        offers=[serialize_match_offer(o) for o in reloaded],
    )


def list_user_offers(
    db: Session,
    current_user: UserModel,
    request_id: Optional[str] = None,
    status_filter: Optional[str] = None,
    include_expired: bool = False,
    limit: int = 50,
    offset: int = 0,
    now_utc: Optional[datetime] = None,
) -> List[MatchOfferResponse]:
    """List persisted offers owned by `current_user`, expiring stale pending rows first."""
    now = now_utc or datetime.now(timezone.utc)
    is_admin = getattr(current_user, "role", "commuter") == "admin"
    scoped_user_id = None if is_admin else current_user.id

    match_offer_repo.expire_stale_offers(db, now, requester_user_id=scoped_user_id)

    if request_id:
        get_authorized_ride_request(db, current_user, request_id, require_eligible_for_matching=False)

    offers = match_offer_repo.list_for_user(
        db=db,
        user_id=scoped_user_id,
        request_id=request_id,
        status_filter=status_filter,
        include_expired=include_expired,
        limit=limit,
        offset=offset,
    )
    return [serialize_match_offer(o) for o in offers]


def get_authorized_offer(
    db: Session,
    current_user: UserModel,
    offer_id: str,
    now_utc: Optional[datetime] = None,
) -> MatchOfferResponse:
    """Fetch single offer details after enforcing ownership and consistent expiry transitions."""
    now = now_utc or datetime.now(timezone.utc)
    offer = match_offer_repo.get_by_id(db, offer_id)
    if not offer:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Match offer not found.",
        )

    is_admin = getattr(current_user, "role", "commuter") == "admin"
    if not is_admin and offer.requester_user_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access forbidden: you do not have permission to view this match offer.",
        )

    if offer.status == "pending" and ensure_utc(offer.expires_at) <= now:
        offer.status = "expired"
        db.commit()
        db.refresh(offer)

    return serialize_match_offer(offer)


def invalidate_user_offer(
    db: Session,
    current_user: UserModel,
    offer_id: str,
    now_utc: Optional[datetime] = None,
) -> MatchOfferResponse:
    """
    Safely invalidate ('cancelled' or 'expired') an active pending offer owned by `current_user`.
    Rejects non-owners (403) and already-accepted offers (400). Does NOT create bookings.
    """
    now = now_utc or datetime.now(timezone.utc)
    offer = match_offer_repo.get_by_id(db, offer_id)
    if not offer:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Match offer not found.",
        )

    is_admin = getattr(current_user, "role", "commuter") == "admin"
    if not is_admin and offer.requester_user_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access forbidden: you are not authorized to invalidate this match offer.",
        )

    if offer.status == "accepted":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot invalidate an accepted match offer.",
        )

    if offer.status == "pending":
        offer.status = "expired" if ensure_utc(offer.expires_at) <= now else "cancelled"
        db.commit()
        db.refresh(offer)

    return serialize_match_offer(offer)
