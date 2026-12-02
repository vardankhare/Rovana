"""
Phase 6E Modular Route Progress, Smoothed ETA & Stateful Route Deviation Engine.

Design Principles:
- Pure, framework-independent computational module (zero HTTP, WebSocket, or SQLAlchemy
  dependencies) operating solely on plain dataclasses and explicit inputs.
- Reuses `backend.app.engine.geo.haversine_distance` & `URBAN_CIRCUITY_FACTOR`.
- Handles GPS inaccuracy (`accuracy_m`), urban drift, temporary signal uncertainty,
  stationary periods, loop/parallel segments, non-monotonic noise, invalid speeds,
  zero-division guards, and hysteresis-backed deviation/recovery transitions.
- Memory-bounded process-local runtime state (`MAX_TRACKED_TRIP_STATES = 1000`) with
  explicit cleanup on stop/completion/cancellation.
"""

from collections import OrderedDict
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import math
import threading
from typing import Dict, List, Literal, Optional, Tuple

from .geo import AVERAGE_CITY_SPEED_KMH, URBAN_CIRCUITY_FACTOR, haversine_distance


DeviationStatus = Literal[
    "on_route",
    "uncertain_signal",
    "potential_deviation",
    "deviated",
    "recovered",
]
SignalQuality = Literal["good", "fair", "low"]

# Speed & ETA constants
MIN_VALID_GPS_SPEED_KMH = 5.0
MAX_VALID_GPS_SPEED_KMH = 85.0
STATIONARY_SPEED_MPS = 0.8
STATIONARY_MOVEMENT_KM = 0.025  # 25 meters
SPEED_EMA_ALPHA = 0.35
DEFAULT_CITY_SPEED_KMH = AVERAGE_CITY_SPEED_KMH  # 22.0 km/h
ARRIVAL_DISTANCE_KM = 0.05  # 50 meters from final corridor point
MAX_ETA_MINUTES = 600

# Monotonic progress & noise guards
MAX_PROGRESS_JITTER_BACKWARD_KM = 0.15
CONFIRMED_BACKWARD_CORRECTION_KM = 0.35
CONFIRMED_BACKWARD_STREAK = 3
MAX_LOW_ACCURACY_METERS = 150.0
ACCEPTABLE_DEV_ACCURACY_METERS = 120.0

# Deviation & recovery hysteresis
DEVIATION_DISTANCE_THRESHOLD_M = 180.0
RECOVERY_DISTANCE_THRESHOLD_M = 90.0
DEVIATION_CONSECUTIVE_POINTS = 3
DEVIATION_MIN_DURATION_SECONDS = 12.0
RECOVERY_CONSECUTIVE_POINTS = 2

# Notification & WS churn thresholds
ETA_EVENT_CHANGE_MIN_MINUTES = 2
ETA_NOTIFICATION_MIN_DELTA_MINUTES = 5
ETA_NOTIFICATION_MIN_REL_CHANGE = 0.15
ETA_NOTIFICATION_COOLDOWN_SECONDS = 180.0
DEVIATION_NOTIFICATION_COOLDOWN_SECONDS = 300.0
RECOVERY_NOTIFICATION_COOLDOWN_SECONDS = 180.0

MAX_TRACKED_TRIP_STATES = 1000


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _is_valid_lat_lng(lat: float, lon: float) -> bool:
    return (
        math.isfinite(lat)
        and math.isfinite(lon)
        and -90.0 <= lat <= 90.0
        and -180.0 <= lon <= 180.0
        and not (abs(lat) < 1e-7 and abs(lon) < 1e-7)
    )


@dataclass(frozen=True)
class RouteWaypoint:
    """Single ordered waypoint on a shared trip corridor."""

    sequence_order: int
    name: str
    latitude: float
    longitude: float
    stop_type: str = "waypoint"
    status: str = "pending"
    stop_id: Optional[str] = None


@dataclass(frozen=True)
class RouteSegment:
    """Precomputed geometric corridor segment between consecutive waypoints."""

    index: int
    start_lat: float
    start_lon: float
    end_lat: float
    end_lon: float
    length_km: float
    cumulative_start_km: float
    cumulative_end_km: float


@dataclass(frozen=True)
class PlannedRouteGeometry:
    """Normalized corridor polyline with road-scaled distance and baseline duration."""

    waypoints: Tuple[RouteWaypoint, ...]
    segments: Tuple[RouteSegment, ...]
    geometric_distance_km: float
    road_scale_factor: float
    total_distance_km: float
    baseline_duration_min: int
    baseline_speed_kmh: float


@dataclass(frozen=True)
class RouteProjectionResult:
    """Result of projecting a GPS point onto the planned route polyline."""

    projected_lat: float
    projected_lon: float
    segment_index: int
    segment_t: float
    raw_along_track_geom_km: float
    along_track_road_km: float
    cross_track_distance_m: float
    completion_fraction: float


@dataclass(frozen=True)
class GpsFixInput:
    """Validated GPS telemetry observation passed to the route progress engine."""

    latitude: float
    longitude: float
    recorded_at: datetime
    accuracy_m: Optional[float] = None
    speed_mps: Optional[float] = None
    heading_deg: Optional[float] = None


@dataclass
class TripRouteRuntimeState:
    """Mutable per-trip progress, smoothed speed, and deviation hysteresis state."""

    trip_id: str
    last_recorded_at: Optional[datetime] = None
    last_lat: Optional[float] = None
    last_lon: Optional[float] = None
    last_segment_idx: Optional[int] = None
    max_geom_along_km: float = 0.0
    distance_travelled_km: float = 0.0
    backward_streak: int = 0
    backward_candidate_km: Optional[float] = None
    smoothed_speed_kmh: Optional[float] = None
    stationary_seconds: float = 0.0
    last_eta_minutes: Optional[int] = None
    last_notified_eta_minutes: Optional[int] = None
    last_eta_notified_at: Optional[datetime] = None
    deviation_status: DeviationStatus = "on_route"
    off_route_streak: int = 0
    off_route_started_at: Optional[datetime] = None
    recovery_streak: int = 0
    deviation_confirmed_count: int = 0
    last_deviation_notified_at: Optional[datetime] = None
    last_recovery_notified_at: Optional[datetime] = None
    recent_fixes: List[GpsFixInput] = field(default_factory=list)


@dataclass(frozen=True)
class RouteProgressSnapshot:
    """Structured route progress, ETA, and deviation summary for API & WS responses."""

    total_distance_km: float
    distance_travelled_km: float
    remaining_distance_km: float
    completion_pct: float
    eta_minutes: Optional[int]
    estimated_arrival_at: Optional[datetime]
    eta_is_live: bool
    eta_source: str  # "live_speed" | "blended_traffic" | "baseline_fallback" | "arrived" | "stale_suppressed"
    smoothed_speed_kmh: Optional[float]
    is_stationary: bool
    signal_quality: SignalQuality
    deviation_status: DeviationStatus
    is_deviated: bool
    distance_from_route_m: float
    next_stop_name: Optional[str] = None
    next_stop_distance_km: Optional[float] = None
    next_stop_eta_minutes: Optional[int] = None
    calculated_at: Optional[datetime] = None


@dataclass(frozen=True)
class RouteProgressEvaluation:
    """Full output returned by the engine including event transitions & notification triggers."""

    snapshot: RouteProgressSnapshot
    eta_changed_significantly: bool
    eta_delta_minutes: int
    notify_eta_change: bool
    deviation_just_confirmed: bool
    notify_deviation: bool
    recovery_just_confirmed: bool
    notify_recovery: bool
    progress_advanced: bool


def build_planned_route(
    waypoints: List[RouteWaypoint],
    *,
    trip_total_distance_km: Optional[float] = None,
    trip_total_duration_min: Optional[int] = None,
) -> Optional[PlannedRouteGeometry]:
    """
    Construct normalized corridor segments from ordered non-cancelled stops/waypoints.
    Removes invalid or back-to-back duplicate coordinates safely.
    """
    cleaned: List[RouteWaypoint] = []
    sorted_wps = sorted(
        [
            wp
            for wp in waypoints
            if wp.status != "cancelled" and _is_valid_lat_lng(wp.latitude, wp.longitude)
        ],
        key=lambda item: item.sequence_order,
    )
    for wp in sorted_wps:
        if cleaned:
            prev = cleaned[-1]
            sep_km = haversine_distance(prev.latitude, prev.longitude, wp.latitude, wp.longitude)
            if sep_km < 0.005:
                # Merge duplicate consecutive coordinates while retaining latest stop metadata if pending
                if cleaned[-1].status in ("completed", "skipped") and wp.status in ("pending", "arrived"):
                    cleaned[-1] = wp
                continue
        cleaned.append(wp)

    if len(cleaned) < 2:
        return None

    segments: List[RouteSegment] = []
    cum_km = 0.0
    for idx in range(len(cleaned) - 1):
        a = cleaned[idx]
        b = cleaned[idx + 1]
        seg_len = haversine_distance(a.latitude, a.longitude, b.latitude, b.longitude)
        if seg_len < 0.001:
            continue
        segments.append(
            RouteSegment(
                index=len(segments),
                start_lat=float(a.latitude),
                start_lon=float(a.longitude),
                end_lat=float(b.latitude),
                end_lon=float(b.longitude),
                length_km=seg_len,
                cumulative_start_km=cum_km,
                cumulative_end_km=cum_km + seg_len,
            )
        )
        cum_km += seg_len

    if not segments or cum_km <= 0.0:
        return None

    geom_total = cum_km
    if trip_total_distance_km and math.isfinite(trip_total_distance_km) and trip_total_distance_km > 0:
        raw_scale = float(trip_total_distance_km) / geom_total
        road_scale = max(1.0, min(2.0, raw_scale))
        total_dist_km = round(max(geom_total, float(trip_total_distance_km)), 2)
    else:
        road_scale = URBAN_CIRCUITY_FACTOR
        total_dist_km = round(geom_total * road_scale, 2)

    if trip_total_duration_min and trip_total_duration_min > 0:
        baseline_dur = int(trip_total_duration_min)
        baseline_speed = max(
            MIN_VALID_GPS_SPEED_KMH,
            min(MAX_VALID_GPS_SPEED_KMH, total_dist_km / max(baseline_dur / 60.0, 1e-3)),
        )
    else:
        baseline_speed = DEFAULT_CITY_SPEED_KMH
        baseline_dur = max(3, int(round((total_dist_km / baseline_speed) * 60.0)))

    return PlannedRouteGeometry(
        waypoints=tuple(cleaned),
        segments=tuple(segments),
        geometric_distance_km=geom_total,
        road_scale_factor=road_scale,
        total_distance_km=total_dist_km,
        baseline_duration_min=baseline_dur,
        baseline_speed_kmh=baseline_speed,
    )


def _project_point_onto_segment(
    lat: float,
    lon: float,
    seg: RouteSegment,
) -> Tuple[float, float, float, float]:
    """
    Project (lat, lon) onto segment using local equirectangular tangent plane.
    Returns `(proj_lat, proj_lon, clamped_t, cross_track_distance_m)`.
    """
    mid_lat_rad = math.radians((seg.start_lat + seg.end_lat) * 0.5)
    cos_lat = max(0.1, math.cos(mid_lat_rad))
    km_per_deg_lat = 111.32
    km_per_deg_lon = 111.32 * cos_lat

    ax = 0.0
    ay = 0.0
    bx = (seg.end_lon - seg.start_lon) * km_per_deg_lon
    by = (seg.end_lat - seg.start_lat) * km_per_deg_lat
    px = (lon - seg.start_lon) * km_per_deg_lon
    py = (lat - seg.start_lat) * km_per_deg_lat

    abx = bx - ax
    aby = by - ay
    ab_len_sq = abx * abx + aby * aby
    if ab_len_sq <= 1e-12:
        t = 0.0
    else:
        t = (px * abx + py * aby) / ab_len_sq
        t = max(0.0, min(1.0, t))

    proj_lat = seg.start_lat + t * (seg.end_lat - seg.start_lat)
    proj_lon = seg.start_lon + t * (seg.end_lon - seg.start_lon)
    cross_km = haversine_distance(lat, lon, proj_lat, proj_lon)
    return proj_lat, proj_lon, t, cross_km * 1000.0


def project_point_onto_route(
    route: PlannedRouteGeometry,
    lat: float,
    lon: float,
    *,
    last_segment_idx: Optional[int] = None,
    last_along_geom_km: Optional[float] = None,
) -> RouteProjectionResult:
    """
    Find the best route projection along the corridor polyline.
    Uses a light continuity bias near the driver's previous position so loops,
    switchbacks, or parallel segments don't cause erratic jumps when equally close.
    """
    best_score = float("inf")
    best_proj: Optional[RouteProjectionResult] = None

    for seg in route.segments:
        p_lat, p_lon, t, cross_m = _project_point_onto_segment(lat, lon, seg)
        along_geom = seg.cumulative_start_km + t * seg.length_km

        # Small tie-breaker penalty (in effective meters) for sudden segment jumps/regressions
        penalty_m = 0.0
        if last_along_geom_km is not None:
            delta_km = along_geom - last_along_geom_km
            if delta_km < -0.15:
                penalty_m += min(120.0, abs(delta_km) * 80.0)
        if last_segment_idx is not None and abs(seg.index - last_segment_idx) > 1:
            penalty_m += 25.0

        score = cross_m + penalty_m
        if score < best_score:
            best_score = score
            frac = min(1.0, max(0.0, along_geom / route.geometric_distance_km))
            along_road_km = frac * route.total_distance_km
            best_proj = RouteProjectionResult(
                projected_lat=p_lat,
                projected_lon=p_lon,
                segment_index=seg.index,
                segment_t=t,
                raw_along_track_geom_km=along_geom,
                along_track_road_km=along_road_km,
                cross_track_distance_m=cross_m,
                completion_fraction=frac,
            )

    assert best_proj is not None
    return best_proj


def _classify_signal_quality(accuracy_m: Optional[float]) -> SignalQuality:
    if accuracy_m is None or not math.isfinite(accuracy_m):
        return "fair"
    if accuracy_m <= 50.0:
        return "good"
    if accuracy_m <= MAX_LOW_ACCURACY_METERS:
        return "fair"
    return "low"


def _compute_instant_speed_kmh(
    prev_fix: Optional[GpsFixInput],
    curr_fix: GpsFixInput,
) -> Optional[float]:
    reported_kmh: Optional[float] = None
    if (
        curr_fix.speed_mps is not None
        and math.isfinite(curr_fix.speed_mps)
        and 0.0 <= curr_fix.speed_mps <= 60.0
    ):
        reported_kmh = float(curr_fix.speed_mps) * 3.6

    derived_kmh: Optional[float] = None
    if prev_fix is not None:
        dt_sec = (_ensure_utc(curr_fix.recorded_at) - _ensure_utc(prev_fix.recorded_at)).total_seconds()
        if dt_sec >= 1.0:
            step_km = haversine_distance(
                prev_fix.latitude,
                prev_fix.longitude,
                curr_fix.latitude,
                curr_fix.longitude,
            )
            raw_kmh = (step_km / dt_sec) * 3600.0
            if raw_kmh <= MAX_VALID_GPS_SPEED_KMH:
                derived_kmh = raw_kmh

    if reported_kmh is not None and derived_kmh is not None:
        # Weight GPS Doppler speed slightly higher when accuracy is good
        return 0.6 * reported_kmh + 0.4 * derived_kmh
    if derived_kmh is not None:
        return derived_kmh
    return reported_kmh


def _resolve_next_pending_stop(
    route: PlannedRouteGeometry,
    travelled_road_km: float,
    effective_speed_kmh: float,
) -> Tuple[Optional[str], Optional[float], Optional[int]]:
    if len(route.waypoints) < 2:
        return None, None, None

    for wp in route.waypoints[1:]:
        if wp.status in ("completed", "skipped", "cancelled"):
            continue
        # Estimate cumulative road distance to this waypoint
        wp_geom_km = 0.0
        for seg in route.segments:
            wp_geom_km = seg.cumulative_end_km
            if (
                abs(seg.end_lat - wp.latitude) < 1e-5
                and abs(seg.end_lon - wp.longitude) < 1e-5
            ):
                break
        wp_road_km = min(
            route.total_distance_km,
            (wp_geom_km / route.geometric_distance_km) * route.total_distance_km,
        )
        if wp_road_km > travelled_road_km + 0.03:
            rem_to_stop = max(0.0, wp_road_km - travelled_road_km)
            eta_stop = max(
                1,
                min(
                    MAX_ETA_MINUTES,
                    int(round((rem_to_stop / max(effective_speed_kmh, MIN_VALID_GPS_SPEED_KMH)) * 60.0)),
                ),
            )
            return wp.name, round(rem_to_stop, 2), eta_stop

    final_wp = route.waypoints[-1]
    rem_final = max(0.0, route.total_distance_km - travelled_road_km)
    if rem_final <= ARRIVAL_DISTANCE_KM:
        return final_wp.name, 0.0, 0
    eta_final = max(
        1,
        min(
            MAX_ETA_MINUTES,
            int(round((rem_final / max(effective_speed_kmh, MIN_VALID_GPS_SPEED_KMH)) * 60.0)),
        ),
    )
    return final_wp.name, round(rem_final, 2), eta_final


def evaluate_route_progress(
    route: PlannedRouteGeometry,
    fix: GpsFixInput,
    state: TripRouteRuntimeState,
    *,
    now_utc: Optional[datetime] = None,
    is_stale_or_paused: bool = False,
) -> RouteProgressEvaluation:
    """
    Update `state` in place with the new GPS observation against `route` and return
    a deterministic snapshot + transition flags.
    """
    rec_at = _ensure_utc(fix.recorded_at)
    eval_now = _ensure_utc(now_utc) if now_utc is not None else rec_at
    signal_quality = _classify_signal_quality(fix.accuracy_m)

    prev_fix = state.recent_fixes[-1] if state.recent_fixes else None
    step_km = (
        haversine_distance(prev_fix.latitude, prev_fix.longitude, fix.latitude, fix.longitude)
        if prev_fix is not None
        else 0.0
    )
    dt_sec = (
        max(0.0, (rec_at - _ensure_utc(prev_fix.recorded_at)).total_seconds())
        if prev_fix is not None
        else 0.0
    )

    is_stationary = False
    if prev_fix is not None and dt_sec >= 1.0:
        speed_low = fix.speed_mps is not None and fix.speed_mps < STATIONARY_SPEED_MPS
        if step_km < STATIONARY_MOVEMENT_KM and (speed_low or fix.speed_mps is None):
            state.stationary_seconds += dt_sec
            is_stationary = True
        else:
            state.stationary_seconds = 0.0
    elif fix.speed_mps is not None and fix.speed_mps < STATIONARY_SPEED_MPS:
        is_stationary = True

    proj = project_point_onto_route(
        route,
        fix.latitude,
        fix.longitude,
        last_segment_idx=state.last_segment_idx,
        last_along_geom_km=state.max_geom_along_km if state.recent_fixes else None,
    )

    # Monotonic along-track progression with stationary + GPS noise guard and confirmed-backtrack escape
    prev_travelled = state.distance_travelled_km
    candidate_geom_km = proj.raw_along_track_geom_km
    candidate_road_km = min(
        route.total_distance_km,
        (candidate_geom_km / route.geometric_distance_km) * route.total_distance_km,
    )

    if not state.recent_fixes:
        state.max_geom_along_km = candidate_geom_km
        state.distance_travelled_km = round(candidate_road_km, 3)
        state.last_segment_idx = proj.segment_index
        state.backward_streak = 0
        state.backward_candidate_km = None
    elif is_stationary and step_km < STATIONARY_MOVEMENT_KM:
        # Hold progress steady during stationary stops instead of drifting on jitter
        state.backward_streak = 0
    elif candidate_road_km >= state.distance_travelled_km:
        # Ignore implausible single-fix snap jumps ahead if signal quality is low and step is small
        if signal_quality == "low" and (candidate_road_km - state.distance_travelled_km) > 1.0 and step_km < 0.3:
            pass
        else:
            state.max_geom_along_km = max(state.max_geom_along_km, candidate_geom_km)
            state.distance_travelled_km = round(candidate_road_km, 3)
            state.last_segment_idx = proj.segment_index
        state.backward_streak = 0
        state.backward_candidate_km = None
    else:
        back_delta = state.distance_travelled_km - candidate_road_km
        if (
            back_delta >= CONFIRMED_BACKWARD_CORRECTION_KM
            and signal_quality in ("good", "fair")
            and (fix.accuracy_m is None or fix.accuracy_m <= 60.0)
        ):
            state.backward_streak += 1
            if state.backward_streak >= CONFIRMED_BACKWARD_STREAK:
                # Genuine sustained backtrack (e.g. U-turn / missed turn recovery)
                state.max_geom_along_km = candidate_geom_km
                state.distance_travelled_km = round(candidate_road_km, 3)
                state.last_segment_idx = proj.segment_index
                state.backward_streak = 0
                state.backward_candidate_km = None
        else:
            state.backward_streak = 0
            state.backward_candidate_km = None

    progress_advanced = state.distance_travelled_km > (prev_travelled + 0.02)

    # Deviation & recovery hysteresis
    cross_m = proj.cross_track_distance_m
    acc_cushion_m = (
        min(ACCEPTABLE_DEV_ACCURACY_METERS, max(0.0, float(fix.accuracy_m))) * 0.5
        if fix.accuracy_m is not None and math.isfinite(fix.accuracy_m)
        else 15.0
    )
    effective_dev_threshold_m = DEVIATION_DISTANCE_THRESHOLD_M + acc_cushion_m

    deviation_just_confirmed = False
    recovery_just_confirmed = False

    if signal_quality == "low":
        # Poor GPS accuracy never triggers false deviation
        if state.deviation_status != "deviated":
            state.deviation_status = "uncertain_signal" if cross_m > DEVIATION_DISTANCE_THRESHOLD_M else "on_route"
    elif cross_m >= effective_dev_threshold_m:
        state.recovery_streak = 0
        state.off_route_streak += 1
        if state.off_route_started_at is None:
            state.off_route_started_at = rec_at
        off_dur = (rec_at - state.off_route_started_at).total_seconds()
        if state.deviation_status == "deviated":
            pass
        elif (
            state.off_route_streak >= DEVIATION_CONSECUTIVE_POINTS
            and off_dur >= DEVIATION_MIN_DURATION_SECONDS
        ):
            state.deviation_status = "deviated"
            state.deviation_confirmed_count += 1
            deviation_just_confirmed = True
        else:
            state.deviation_status = "potential_deviation"
    elif cross_m <= RECOVERY_DISTANCE_THRESHOLD_M:
        state.off_route_streak = 0
        state.off_route_started_at = None
        if state.deviation_status == "deviated":
            state.recovery_streak += 1
            if state.recovery_streak >= RECOVERY_CONSECUTIVE_POINTS:
                state.deviation_status = "recovered"
                state.recovery_streak = 0
                recovery_just_confirmed = True
        else:
            state.recovery_streak = 0
            state.deviation_status = "on_route"
    else:
        # Hysteresis deadband between RECOVERY_DISTANCE_THRESHOLD_M and effective_dev_threshold_m
        if state.deviation_status == "recovered":
            state.deviation_status = "on_route"
        elif state.deviation_status in ("potential_deviation", "uncertain_signal"):
            state.off_route_started_at = None
            state.off_route_streak = 0
            state.deviation_status = "on_route"

    is_deviated = state.deviation_status == "deviated"

    # Remaining distance (include cautious off-route correction if confirmed deviated)
    base_remaining_km = max(0.0, route.total_distance_km - state.distance_travelled_km)
    if is_deviated:
        extra_off_km = max(0.0, (cross_m - RECOVERY_DISTANCE_THRESHOLD_M) / 1000.0)
        remaining_km = round(base_remaining_km + extra_off_km, 2)
    else:
        remaining_km = round(base_remaining_km, 2)

    completion_pct = round(
        max(0.0, min(100.0, (state.distance_travelled_km / max(route.total_distance_km, 1e-6)) * 100.0)),
        1,
    )

    # Speed smoothing & ETA computation
    inst_speed = _compute_instant_speed_kmh(prev_fix, fix) if signal_quality != "low" else None
    if inst_speed is not None and inst_speed >= MIN_VALID_GPS_SPEED_KMH and not is_stationary:
        clamped_inst = max(MIN_VALID_GPS_SPEED_KMH, min(MAX_VALID_GPS_SPEED_KMH, inst_speed))
        if state.smoothed_speed_kmh is None:
            state.smoothed_speed_kmh = clamped_inst
        else:
            state.smoothed_speed_kmh = (
                SPEED_EMA_ALPHA * clamped_inst + (1.0 - SPEED_EMA_ALPHA) * state.smoothed_speed_kmh
            )

    if state.smoothed_speed_kmh is not None:
        # Blend live EMA speed with baseline corridor speed (higher live weight once >= 2 moving fixes)
        live_weight = 0.75 if len(state.recent_fixes) >= 2 else 0.5
        effective_speed_kmh = (
            live_weight * state.smoothed_speed_kmh + (1.0 - live_weight) * route.baseline_speed_kmh
        )
        eta_source = "blended_traffic" if is_stationary else "live_speed"
    else:
        effective_speed_kmh = route.baseline_speed_kmh
        eta_source = "baseline_fallback"

    effective_speed_kmh = max(MIN_VALID_GPS_SPEED_KMH, min(MAX_VALID_GPS_SPEED_KMH, effective_speed_kmh))

    next_stop_name, next_stop_dist, next_stop_eta = _resolve_next_pending_stop(
        route, state.distance_travelled_km, effective_speed_kmh
    )

    if is_stale_or_paused:
        eta_minutes = None
        estimated_arrival_at = None
        eta_is_live = False
        eta_source = "stale_suppressed"
        next_stop_eta = None
    elif remaining_km <= ARRIVAL_DISTANCE_KM:
        eta_minutes = 0
        estimated_arrival_at = eval_now
        eta_is_live = True
        eta_source = "arrived"
        completion_pct = 100.0
    else:
        raw_eta_mins = (remaining_km / effective_speed_kmh) * 60.0
        # Slight stationary dwell penalty without blowing up to infinity
        if is_stationary and state.stationary_seconds >= 30.0:
            raw_eta_mins += min(5.0, state.stationary_seconds / 60.0)
        eta_minutes = max(1, min(MAX_ETA_MINUTES, int(round(raw_eta_mins))))
        estimated_arrival_at = eval_now + timedelta(minutes=eta_minutes)
        eta_is_live = True

    # Significant ETA change check + churn protection
    eta_delta = 0
    eta_changed_significantly = False
    notify_eta_change = False
    if eta_minutes is not None:
        if state.last_eta_minutes is None:
            state.last_eta_minutes = eta_minutes
            eta_changed_significantly = True
        else:
            eta_delta = eta_minutes - state.last_eta_minutes
            if abs(eta_delta) >= ETA_EVENT_CHANGE_MIN_MINUTES:
                eta_changed_significantly = True
                state.last_eta_minutes = eta_minutes

        if state.last_notified_eta_minutes is None:
            state.last_notified_eta_minutes = eta_minutes
        else:
            notif_delta = abs(eta_minutes - state.last_notified_eta_minutes)
            rel_delta = notif_delta / max(state.last_notified_eta_minutes, 1)
            cooldown_ok = (
                state.last_eta_notified_at is None
                or (eval_now - state.last_eta_notified_at).total_seconds()
                >= ETA_NOTIFICATION_COOLDOWN_SECONDS
            )
            if (
                cooldown_ok
                and (
                    (notif_delta >= ETA_NOTIFICATION_MIN_DELTA_MINUTES and rel_delta >= ETA_NOTIFICATION_MIN_REL_CHANGE)
                    or notif_delta >= 8
                )
            ):
                notify_eta_change = True
                state.last_notified_eta_minutes = eta_minutes
                state.last_eta_notified_at = eval_now

    notify_deviation = False
    if deviation_just_confirmed:
        if (
            state.last_deviation_notified_at is None
            or (eval_now - state.last_deviation_notified_at).total_seconds()
            >= DEVIATION_NOTIFICATION_COOLDOWN_SECONDS
        ):
            notify_deviation = True
            state.last_deviation_notified_at = eval_now

    notify_recovery = False
    if recovery_just_confirmed:
        if (
            state.last_recovery_notified_at is None
            or (eval_now - state.last_recovery_notified_at).total_seconds()
            >= RECOVERY_NOTIFICATION_COOLDOWN_SECONDS
        ):
            notify_recovery = True
            state.last_recovery_notified_at = eval_now

    # Append bounded fix history (max 10 points in RAM per active trip)
    state.last_recorded_at = rec_at
    state.last_lat = fix.latitude
    state.last_lon = fix.longitude
    state.recent_fixes.append(fix)
    if len(state.recent_fixes) > 10:
        state.recent_fixes = state.recent_fixes[-10:]

    snapshot = RouteProgressSnapshot(
        total_distance_km=round(route.total_distance_km, 2),
        distance_travelled_km=round(state.distance_travelled_km, 2),
        remaining_distance_km=remaining_km,
        completion_pct=completion_pct,
        eta_minutes=eta_minutes,
        estimated_arrival_at=estimated_arrival_at,
        eta_is_live=eta_is_live,
        eta_source=eta_source,
        smoothed_speed_kmh=(
            round(state.smoothed_speed_kmh, 1) if state.smoothed_speed_kmh is not None else None
        ),
        is_stationary=is_stationary,
        signal_quality=signal_quality,
        deviation_status=state.deviation_status,
        is_deviated=is_deviated,
        distance_from_route_m=round(cross_m, 1),
        next_stop_name=next_stop_name,
        next_stop_distance_km=next_stop_dist,
        next_stop_eta_minutes=next_stop_eta,
        calculated_at=eval_now,
    )

    return RouteProgressEvaluation(
        snapshot=snapshot,
        eta_changed_significantly=eta_changed_significantly,
        eta_delta_minutes=eta_delta,
        notify_eta_change=notify_eta_change,
        deviation_just_confirmed=deviation_just_confirmed,
        notify_deviation=notify_deviation,
        recovery_just_confirmed=recovery_just_confirmed,
        notify_recovery=notify_recovery,
        progress_advanced=progress_advanced,
    )


def project_runtime_state_for_read(
    route: PlannedRouteGeometry,
    state: TripRouteRuntimeState,
    *,
    now_utc: Optional[datetime] = None,
    is_stale_or_paused: bool = False,
) -> Optional[RouteProgressSnapshot]:
    """
    Idempotently read current route progress & ETA without mutating streaks or history.
    Applies stale/paused ETA suppression if signal has aged or session is paused.
    """
    if state.last_lat is None or state.last_lon is None:
        return None
    eval_now = _ensure_utc(now_utc) if now_utc is not None else (state.last_recorded_at or datetime.now(timezone.utc))
    proj = project_point_onto_route(
        route,
        state.last_lat,
        state.last_lon,
        last_segment_idx=state.last_segment_idx,
        last_along_geom_km=state.max_geom_along_km if state.recent_fixes else None,
    )
    is_deviated = state.deviation_status == "deviated"
    cross_m = proj.cross_track_distance_m
    base_remaining_km = max(0.0, route.total_distance_km - state.distance_travelled_km)
    if is_deviated:
        remaining_km = round(base_remaining_km + max(0.0, (cross_m - RECOVERY_DISTANCE_THRESHOLD_M) / 1000.0), 2)
    else:
        remaining_km = round(base_remaining_km, 2)

    completion_pct = round(
        max(0.0, min(100.0, (state.distance_travelled_km / max(route.total_distance_km, 1e-6)) * 100.0)),
        1,
    )
    if state.smoothed_speed_kmh is not None:
        live_weight = 0.75 if len(state.recent_fixes) >= 2 else 0.5
        effective_speed = live_weight * state.smoothed_speed_kmh + (1.0 - live_weight) * route.baseline_speed_kmh
        eta_source = "blended_traffic" if state.stationary_seconds >= 10.0 else "live_speed"
    else:
        effective_speed = route.baseline_speed_kmh
        eta_source = "baseline_fallback"
    effective_speed = max(MIN_VALID_GPS_SPEED_KMH, min(MAX_VALID_GPS_SPEED_KMH, effective_speed))

    next_stop_name, next_stop_dist, next_stop_eta = _resolve_next_pending_stop(
        route, state.distance_travelled_km, effective_speed
    )
    last_fix = state.recent_fixes[-1] if state.recent_fixes else None
    signal_quality = _classify_signal_quality(last_fix.accuracy_m if last_fix else None)

    if is_stale_or_paused:
        eta_minutes = None
        estimated_arrival_at = None
        eta_is_live = False
        eta_source = "stale_suppressed"
        next_stop_eta = None
    elif remaining_km <= ARRIVAL_DISTANCE_KM:
        eta_minutes = 0
        estimated_arrival_at = eval_now
        eta_is_live = True
        eta_source = "arrived"
        completion_pct = 100.0
    else:
        raw_eta_mins = (remaining_km / effective_speed) * 60.0
        eta_minutes = max(1, min(MAX_ETA_MINUTES, int(round(raw_eta_mins))))
        estimated_arrival_at = eval_now + timedelta(minutes=eta_minutes)
        eta_is_live = True

    return RouteProgressSnapshot(
        total_distance_km=round(route.total_distance_km, 2),
        distance_travelled_km=round(state.distance_travelled_km, 2),
        remaining_distance_km=remaining_km,
        completion_pct=completion_pct,
        eta_minutes=eta_minutes,
        estimated_arrival_at=estimated_arrival_at,
        eta_is_live=eta_is_live,
        eta_source=eta_source,
        smoothed_speed_kmh=(
            round(state.smoothed_speed_kmh, 1) if state.smoothed_speed_kmh is not None else None
        ),
        is_stationary=state.stationary_seconds >= 10.0,
        signal_quality=signal_quality,
        deviation_status=state.deviation_status,
        is_deviated=is_deviated,
        distance_from_route_m=round(cross_m, 1),
        next_stop_name=next_stop_name,
        next_stop_distance_km=next_stop_dist,
        next_stop_eta_minutes=next_stop_eta,
        calculated_at=eval_now,
    )


class RouteProgressRuntimeStore:
    """Thread-safe, LRU-bounded single-process store of per-trip progress & deviation state."""

    def __init__(self, max_trips: int = MAX_TRACKED_TRIP_STATES) -> None:
        self._lock = threading.Lock()
        self._max_trips = max(50, int(max_trips))
        self._states: OrderedDict[str, TripRouteRuntimeState] = OrderedDict()

    def get_or_create(self, trip_id: str) -> TripRouteRuntimeState:
        with self._lock:
            existing = self._states.get(trip_id)
            if existing is not None:
                self._states.move_to_end(trip_id)
                return existing
            if len(self._states) >= self._max_trips:
                self._states.popitem(last=False)
            created = TripRouteRuntimeState(trip_id=trip_id)
            self._states[trip_id] = created
            return created

    def get(self, trip_id: str) -> Optional[TripRouteRuntimeState]:
        with self._lock:
            existing = self._states.get(trip_id)
            if existing is not None:
                self._states.move_to_end(trip_id)
            return existing

    def clear_trip(self, trip_id: str) -> None:
        with self._lock:
            self._states.pop(trip_id, None)

    def clear_all(self) -> None:
        with self._lock:
            self._states.clear()

    def size(self) -> int:
        with self._lock:
            return len(self._states)


route_progress_store = RouteProgressRuntimeStore()
