"""
Trip-Scoped WebSocket Connection Manager, Security Gate & Fan-Out (Phase 5B).

Architecture Note (Single-Process Scope):
- This manager stores active trip subscriptions in-process for single-worker FastAPI/Uvicorn
  deployments, avoiding unnecessary external infrastructure such as Redis during local/demo stage.
- Multi-worker or multi-instance horizontal scaling requires replacing or backing this registry
  with a shared pub/sub transport (e.g., Redis Pub/Sub) and centralized connection/session state.
"""

import asyncio
from dataclasses import dataclass
import os
import time
from typing import Dict, List, Optional, Set, Tuple

from fastapi import HTTPException, WebSocket
from sqlalchemy.orm import Session

from ..auth_jwt import decode_access_token, resolve_authenticated_user_from_token
from ..models import UserModel
from ..repositories import booking_repo, tracking_repo
from ..schemas_phase5a import TripTrackingStateResponse
from ..schemas_phase5b import (
    WS_CLOSE_FORBIDDEN,
    WS_CLOSE_GOING_AWAY,
    WS_CLOSE_INVALID_STATE,
    WS_CLOSE_NORMAL,
    WS_CLOSE_NOT_FOUND,
    WS_CLOSE_RATE_LIMITED,
    WS_CLOSE_UNAUTHORIZED,
    WebSocketErrorPayload,
    WebSocketEventType,
    WebSocketLocationProjection,
    WebSocketTrackingEventPayload,
)
from .tracking_diagnostics import safe_record_tracking_event, tracking_diagnostics


MAX_WS_CONNECTIONS_PER_USER = 5
MAX_WS_SUBSCRIBERS_PER_TRIP = 25
WS_AUTH_TIMEOUT_SECONDS = 5.0
WS_MAX_FRAME_BYTES = 8192
WS_SEND_TIMEOUT_SECONDS = 1.5
WS_IDLE_HEARTBEAT_TIMEOUT_SECONDS = 45.0


@dataclass
class SubscriberConnection:
    conn_id: str
    websocket: WebSocket
    trip_id: str
    user_id: str
    participant_role: str  # "driver" | "passenger" | "admin"
    token_exp: int
    client_key: Optional[str] = None


def _get_allowed_origins() -> Set[str]:
    raw_origins = os.getenv(
        "CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000"
    )
    return {
        origin.strip().rstrip("/")
        for origin in raw_origins.split(",")
        if origin.strip() and origin.strip() != "*"
    }


def is_ws_origin_allowed(origin_header: Optional[str]) -> bool:
    """
    Validate browser Origin against explicit CORS_ORIGINS allowlist (CSWSH mitigation).
    Clients without an Origin header (e.g., programmatic clients / TestClient) are permitted
    and still gated by cryptographic JWT + trip participant checks.
    """
    if not origin_header:
        return True
    normalized = origin_header.strip().rstrip("/")
    if not normalized:
        return False
    return normalized in _get_allowed_origins()


def extract_bearer_token_from_header(auth_header: Optional[str]) -> Optional[str]:
    if not auth_header:
        return None
    parts = auth_header.strip().split(None, 1)
    if len(parts) != 2 or parts[0].lower() != "bearer":
        return None
    token = parts[1].strip()
    return token or None


def project_state_to_ws_event(
    event_type: WebSocketEventType,
    state: TripTrackingStateResponse,
    event_seq: int = 0,
) -> WebSocketTrackingEventPayload:
    """Project TripTrackingStateResponse to a minimal privacy-safe WebSocket payload."""
    loc_proj = None
    if (
        state.location is not None
        and state.trip_status == "in_progress"
        and state.tracking_status in ("active", "paused")
    ):
        loc_proj = WebSocketLocationProjection(
            latitude=state.location.latitude,
            longitude=state.location.longitude,
            accuracy_m=state.location.accuracy_m,
            heading_deg=state.location.heading_deg,
            speed_mps=state.location.speed_mps,
            recorded_at=state.location.recorded_at,
            received_at=state.location.received_at,
        )

    progress_proj = (
        state.route_progress
        if state.route_progress is not None
        and state.trip_status == "in_progress"
        and state.tracking_status in ("active", "paused")
        else None
    )

    return WebSocketTrackingEventPayload(
        type=event_type,
        trip_id=state.trip_id,
        trip_status=state.trip_status,
        tracking_status=state.tracking_status,
        is_active=state.is_active,
        freshness_status=state.freshness_status,
        is_stale=state.is_stale,
        last_updated_at=state.last_updated_at,
        age_seconds=state.age_seconds,
        updates_count=state.updates_count,
        started_at=state.started_at,
        paused_at=state.paused_at,
        stopped_at=state.stopped_at,
        location=loc_proj,
        route_progress=progress_proj,
        message=state.message,
        event_seq=event_seq,
    )


def authorize_ws_user_and_trip(
    db: Session,
    token: str,
    trip_id: str,
    *,
    require_active_trip: bool = True,
) -> Tuple[UserModel, str, int]:
    """
    Authenticate JWT token and enforce strict trip-scoped authorization.
    Returns `(user, participant_role, token_exp)` or raises HTTPException.
    """
    user, payload = resolve_authenticated_user_from_token(db, token)
    exp_raw = payload.get("exp")
    if not isinstance(exp_raw, (int, float)):
        raise HTTPException(status_code=401, detail="Token missing expiration claim.")
    token_exp = int(exp_raw)

    trip = booking_repo.get_trip_with_details(db, trip_id)
    if not trip:
        raise HTTPException(status_code=404, detail="Shared trip not found.")

    caller_id = str(user.id)
    is_admin = getattr(user, "role", "commuter") == "admin"
    is_driver_owner = bool(trip.driver and trip.driver.user_id == caller_id)
    is_active_passenger = tracking_repo.has_active_passenger_booking(
        db, trip.id, caller_id
    )

    if is_admin:
        participant_role = "admin"
    elif is_driver_owner:
        if (
            not trip.driver
            or trip.driver.status != "active"
            or trip.driver.verification_status != "verified"
        ):
            raise HTTPException(
                status_code=403,
                detail="Driver account is suspended or unverified.",
            )
        if (
            not trip.vehicle
            or trip.vehicle.status != "active"
            or trip.vehicle.verification_status != "verified"
        ):
            raise HTTPException(
                status_code=409,
                detail="Assigned vehicle is inactive or unverified for live tracking.",
            )
        participant_role = "driver"
    elif is_active_passenger:
        participant_role = "passenger"
    else:
        raise HTTPException(
            status_code=403,
            detail="Access forbidden: live tracking WebSocket requires an active booking, assigned driver ownership, or admin role.",
        )

    if require_active_trip:
        if str(trip.status) != "in_progress":
            raise HTTPException(
                status_code=409,
                detail=f"Live tracking WebSocket requires trip status 'in_progress' (current: '{trip.status}').",
            )
        session = tracking_repo.get_session_by_trip_id(db, trip.id)
        if session is not None and session.status == "stopped":
            raise HTTPException(
                status_code=409,
                detail="Live tracking session has stopped for this trip.",
            )

    return user, participant_role, token_exp


def http_status_to_ws_close_code(status_code: int) -> int:
    if status_code == 401:
        return WS_CLOSE_UNAUTHORIZED
    if status_code == 403:
        return WS_CLOSE_FORBIDDEN
    if status_code == 404:
        return WS_CLOSE_NOT_FOUND
    if status_code == 409:
        return WS_CLOSE_INVALID_STATE
    if status_code == 429:
        return WS_CLOSE_RATE_LIMITED
    return WS_CLOSE_FORBIDDEN


MAX_TRACKED_TRIP_META = 1000


class TrackingWebSocketManager:
    """In-process trip-scoped WebSocket registry with resource bounds and broadcast dedupe."""

    def __init__(self) -> None:
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._trip_connections: Dict[str, Dict[str, SubscriberConnection]] = {}
        self._user_connections: Dict[str, Set[str]] = {}
        self._conn_by_id: Dict[str, SubscriberConnection] = {}
        self._trip_seq: Dict[str, int] = {}
        self._last_location_dedupe: Dict[str, Tuple[int, str]] = {}
        self._terminated_trips: Dict[str, float] = {}

    def bind_loop(self, loop: Optional[asyncio.AbstractEventLoop]) -> None:
        if loop is not None and not loop.is_closed():
            self._loop = loop

    def mark_trip_terminated(self, trip_id: str) -> None:
        if len(self._terminated_trips) >= MAX_TRACKED_TRIP_META:
            oldest_key = next(iter(self._terminated_trips), None)
            if oldest_key is not None:
                self._terminated_trips.pop(oldest_key, None)
        self._terminated_trips[trip_id] = time.time()
        self._last_location_dedupe.pop(trip_id, None)

    def clear_trip_terminated(self, trip_id: str) -> None:
        self._terminated_trips.pop(trip_id, None)

    def is_trip_terminated(self, trip_id: str) -> bool:
        return trip_id in self._terminated_trips

    def _next_seq(self, trip_id: str) -> int:
        if trip_id not in self._trip_seq and len(self._trip_seq) >= MAX_TRACKED_TRIP_META:
            oldest_key = next(iter(self._trip_seq), None)
            if oldest_key is not None:
                self._trip_seq.pop(oldest_key, None)
        next_val = self._trip_seq.get(trip_id, 0) + 1
        self._trip_seq[trip_id] = next_val
        return next_val

    def active_trip_subscriber_count(self, trip_id: str) -> int:
        return len(self._trip_connections.get(trip_id, {}))

    def active_user_connection_count(self, user_id: str) -> int:
        return len(self._user_connections.get(user_id, set()))

    def get_runtime_metrics(self) -> Dict[str, int]:
        return {
            "total_connections": len(self._conn_by_id),
            "active_trip_channels": len(self._trip_connections),
        }

    def _remove_conn_records(self, conn_id: str) -> Optional[SubscriberConnection]:
        conn = self._conn_by_id.pop(conn_id, None)
        if conn is None:
            return None

        trip_map = self._trip_connections.get(conn.trip_id)
        if trip_map is not None:
            trip_map.pop(conn_id, None)
            if not trip_map:
                self._trip_connections.pop(conn.trip_id, None)

        user_set = self._user_connections.get(conn.user_id)
        if user_set is not None:
            user_set.discard(conn_id)
            if not user_set:
                self._user_connections.pop(conn.user_id, None)

        return conn

    async def register_connection(
        self,
        *,
        websocket: WebSocket,
        trip_id: str,
        user_id: str,
        participant_role: str,
        token_exp: int,
        client_key: Optional[str] = None,
    ) -> Tuple[Optional[SubscriberConnection], Optional[Tuple[int, str]]]:
        """
        Register an already-accepted & authenticated socket into a trip channel.
        Enforces duplicate prevention and per-user / per-trip bounds.
        Returns `(conn, None)` on success or `(None, (close_code, reason))` on rejection.
        """
        try:
            self.bind_loop(asyncio.get_running_loop())
        except RuntimeError:
            pass

        conn_id = str(id(websocket))
        if conn_id in self._conn_by_id:
            return None, (WS_CLOSE_INVALID_STATE, "Duplicate WebSocket registration rejected.")
        if self.is_trip_terminated(trip_id):
            return None, (WS_CLOSE_INVALID_STATE, "Live tracking session has stopped for this trip.")

        # Replace prior socket from identical client tab key cleanly to prevent duplicate subscriptions
        superseded: Optional[SubscriberConnection] = None
        if client_key:
            existing_trip_conns = list(self._trip_connections.get(trip_id, {}).values())
            for existing in existing_trip_conns:
                if existing.user_id == user_id and existing.client_key == client_key:
                    superseded = self._remove_conn_records(existing.conn_id)
                    break

        if superseded is not None:
            await self._safe_close(
                superseded.websocket,
                WS_CLOSE_NORMAL,
                "Replaced by newer subscription from same tab.",
            )

        if self.active_user_connection_count(user_id) >= MAX_WS_CONNECTIONS_PER_USER:
            return (
                None,
                (
                    WS_CLOSE_RATE_LIMITED,
                    f"Maximum concurrent tracking WebSocket connections per user ({MAX_WS_CONNECTIONS_PER_USER}) exceeded.",
                ),
            )

        if self.active_trip_subscriber_count(trip_id) >= MAX_WS_SUBSCRIBERS_PER_TRIP:
            return (
                None,
                (
                    WS_CLOSE_RATE_LIMITED,
                    f"Maximum tracking subscribers for this trip ({MAX_WS_SUBSCRIBERS_PER_TRIP}) reached.",
                ),
            )

        conn = SubscriberConnection(
            conn_id=conn_id,
            websocket=websocket,
            trip_id=trip_id,
            user_id=user_id,
            participant_role=participant_role,
            token_exp=token_exp,
            client_key=client_key,
        )
        self._conn_by_id[conn_id] = conn
        self._trip_connections.setdefault(trip_id, {})[conn_id] = conn
        self._user_connections.setdefault(user_id, set()).add(conn_id)
        safe_record_tracking_event(
            event_name="tracking_ws_connected",
            category="websocket",
            severity="info",
            trip_id=trip_id,
            participant_role=participant_role,
            detail_summary="Authorized subscriber joined trip tracking channel.",
        )
        return conn, None

    def unregister_connection(self, websocket: WebSocket) -> None:
        removed = self._remove_conn_records(str(id(websocket)))
        if removed is not None:
            safe_record_tracking_event(
                event_name="tracking_ws_disconnected",
                category="websocket",
                severity="info",
                trip_id=removed.trip_id,
                participant_role=removed.participant_role,
                detail_summary="Tracking WebSocket subscriber disconnected cleanly.",
            )

    async def _safe_send_json(
        self, conn: SubscriberConnection, payload_dict: dict
    ) -> bool:
        try:
            await asyncio.wait_for(
                conn.websocket.send_json(payload_dict),
                timeout=WS_SEND_TIMEOUT_SECONDS,
            )
            return True
        except Exception:
            self._remove_conn_records(conn.conn_id)
            safe_record_tracking_event(
                event_name="tracking_ws_disconnected",
                category="websocket",
                severity="warning",
                reason_code="ws_broadcast_failure",
                trip_id=conn.trip_id,
                participant_role=conn.participant_role,
                detail_summary="WebSocket delivery failed or timed out; connection removed.",
            )
            return False

    async def _safe_close(
        self, websocket: WebSocket, code: int, reason: str
    ) -> None:
        try:
            await asyncio.wait_for(
                websocket.close(code=code, reason=reason[:120]),
                timeout=WS_SEND_TIMEOUT_SECONDS,
            )
        except Exception:
            pass

    async def send_initial_snapshot(
        self, conn: SubscriberConnection, state: TripTrackingStateResponse
    ) -> bool:
        seq = self._next_seq(conn.trip_id)
        event_payload = project_state_to_ws_event(
            "tracking.snapshot", state, event_seq=seq
        )
        return await self._safe_send_json(
            conn, event_payload.model_dump(mode="json")
        )

    async def broadcast_trip_event(
        self,
        event_type: WebSocketEventType,
        state: TripTrackingStateResponse,
        *,
        close_after: bool = False,
        close_code: int = WS_CLOSE_NORMAL,
        close_reason: str = "Live tracking terminated.",
    ) -> int:
        trip_id = state.trip_id
        # Deduplicate repeated location broadcasts for identical persisted coordinate snapshots
        if event_type == "tracking.location" and state.location is not None:
            dedupe_sig = (
                int(state.updates_count),
                state.location.recorded_at.isoformat(),
            )
            if self._last_location_dedupe.get(trip_id) == dedupe_sig:
                return 0
            self._last_location_dedupe[trip_id] = dedupe_sig

        conns = list(self._trip_connections.get(trip_id, {}).values())
        if not conns:
            if close_after:
                self._last_location_dedupe.pop(trip_id, None)
            return 0

        now_ts = int(time.time())
        seq = self._next_seq(trip_id)
        event_dict = project_state_to_ws_event(
            event_type, state, event_seq=seq
        ).model_dump(mode="json")

        # Detach connections synchronously before awaiting closes when terminating trip tracking
        if close_after:
            self.mark_trip_terminated(trip_id)
            for c in conns:
                self._remove_conn_records(c.conn_id)

        async def _deliver_one(c: SubscriberConnection) -> int:
            # Enforce token expiration even on open connections
            if now_ts >= c.token_exp:
                if not close_after:
                    self._remove_conn_records(c.conn_id)
                err_payload = WebSocketErrorPayload(
                    code="token_expired",
                    detail="Authentication token expired. Please reconnect with a valid session.",
                ).model_dump(mode="json")
                try:
                    await asyncio.wait_for(
                        c.websocket.send_json(err_payload),
                        timeout=WS_SEND_TIMEOUT_SECONDS,
                    )
                except Exception:
                    pass
                await self._safe_close(
                    c.websocket, WS_CLOSE_UNAUTHORIZED, "Token expired"
                )
                return 0

            sent = await self._safe_send_json(c, event_dict)
            if close_after:
                await self._safe_close(c.websocket, close_code, close_reason)
            return 1 if sent else 0

        results = await asyncio.gather(
            *(_deliver_one(c) for c in conns),
            return_exceptions=True,
        )
        delivered = sum(r for r in results if isinstance(r, int))
        if event_type == "tracking.location" and delivered > 0:
            safe_record_tracking_event(
                event_name="tracking_location_broadcast",
                category="websocket",
                severity="info",
                trip_id=trip_id,
                participant_role="system",
                detail_summary=f"Delivered real-time projection to {delivered} authorized subscriber(s).",
                emit_log=False,
            )
        return delivered

    async def disconnect_user(
        self,
        user_id: str,
        *,
        trip_id: Optional[str] = None,
        code: int = WS_CLOSE_FORBIDDEN,
        reason: str = "Tracking access revoked.",
        error_code: str = "access_revoked",
    ) -> int:
        conn_ids = list(self._user_connections.get(user_id, set()))
        targets: List[SubscriberConnection] = []
        for cid in conn_ids:
            conn = self._conn_by_id.get(cid)
            if conn is None:
                continue
            if trip_id is not None and conn.trip_id != trip_id:
                continue
            removed = self._remove_conn_records(cid)
            if removed is not None:
                targets.append(removed)

        if not targets:
            return 0

        err_payload = WebSocketErrorPayload(
            code=error_code, detail=reason
        ).model_dump(mode="json")

        async def _close_one(conn: SubscriberConnection) -> None:
            try:
                await asyncio.wait_for(
                    conn.websocket.send_json(err_payload),
                    timeout=WS_SEND_TIMEOUT_SECONDS,
                )
            except Exception:
                pass
            await self._safe_close(conn.websocket, code, reason)

        await asyncio.gather(
            *(_close_one(c) for c in targets),
            return_exceptions=True,
        )
        return len(targets)

    async def close_all(
        self, code: int = WS_CLOSE_GOING_AWAY, reason: str = "Server shutting down"
    ) -> int:
        conns = list(self._conn_by_id.values())
        self._trip_connections.clear()
        self._user_connections.clear()
        self._conn_by_id.clear()
        self._last_location_dedupe.clear()
        self._terminated_trips.clear()

        if not conns:
            return 0

        await asyncio.gather(
            *(self._safe_close(c.websocket, code, reason) for c in conns),
            return_exceptions=True,
        )
        return len(conns)

    def _schedule_coro(self, coro) -> None:
        loop = self._loop
        if loop is None or loop.is_closed():
            try:
                loop = asyncio.get_running_loop()
                self._loop = loop
            except RuntimeError:
                coro.close()
                return

        def _spawn() -> None:
            task = loop.create_task(coro)
            task.add_done_callback(lambda t: t.exception() if not t.cancelled() else None)

        try:
            running = None
            try:
                running = asyncio.get_running_loop()
            except RuntimeError:
                running = None
            if running is loop:
                _spawn()
            else:
                loop.call_soon_threadsafe(_spawn)
        except Exception:
            coro.close()

    def publish_state_nonblocking(
        self,
        event_type: WebSocketEventType,
        state: TripTrackingStateResponse,
        *,
        close_after: bool = False,
        close_code: int = WS_CLOSE_NORMAL,
        close_reason: str = "Live tracking terminated.",
    ) -> None:
        """
        Schedule asynchronous WebSocket broadcast without blocking sync GPS ingestion
        or SQLite/transaction commits. Exceptions are isolated cleanly.
        """
        if not self._trip_connections.get(state.trip_id):
            if close_after:
                self.mark_trip_terminated(state.trip_id)
            return
        if close_after:
            self.mark_trip_terminated(state.trip_id)
        self._schedule_coro(
            self.broadcast_trip_event(
                event_type,
                state,
                close_after=close_after,
                close_code=close_code,
                close_reason=close_reason,
            )
        )

    def revoke_user_nonblocking(
        self,
        user_id: str,
        *,
        trip_id: Optional[str] = None,
        code: int = WS_CLOSE_FORBIDDEN,
        reason: str = "Live tracking access revoked.",
        error_code: str = "access_revoked",
    ) -> None:
        if not self._user_connections.get(user_id):
            return
        self._schedule_coro(
            self.disconnect_user(
                user_id,
                trip_id=trip_id,
                code=code,
                reason=reason,
                error_code=error_code,
            )
        )


tracking_ws_manager = TrackingWebSocketManager()
