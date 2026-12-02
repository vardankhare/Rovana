"""
Live GPS Tracking Router (Phase 5A + Phase 5B Real-Time WebSockets).
Authenticated, trip-scoped endpoints for tracking lifecycle, GPS ingestion,
authorized snapshot retrieval, and real-time WebSocket subscriptions.
"""

import asyncio
from contextlib import contextmanager
import json
import time
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, WebSocket, WebSocketDisconnect
from sqlalchemy.orm import Session

from ..auth_jwt import get_current_user
from ..database import get_db
from ..models import UserModel
from ..schemas_phase5a import (
    LocationUpdateRequest,
    TrackingStopRequest,
    TripTrackingStateResponse,
)
from ..schemas_phase5b import (
    WS_CLOSE_FORBIDDEN,
    WS_CLOSE_RATE_LIMITED,
    WS_CLOSE_UNAUTHORIZED,
    WebSocketErrorPayload,
)
from ..services import tracking_service
from ..services.tracking_diagnostics import safe_record_tracking_event, tracking_diagnostics
from ..services.tracking_ws import (
    WS_AUTH_TIMEOUT_SECONDS,
    WS_IDLE_HEARTBEAT_TIMEOUT_SECONDS,
    WS_MAX_FRAME_BYTES,
    authorize_ws_user_and_trip,
    extract_bearer_token_from_header,
    http_status_to_ws_close_code,
    is_ws_origin_allowed,
    project_state_to_ws_event,
    tracking_ws_manager,
)

router = APIRouter(prefix="/trips", tags=["Live GPS Tracking"])

FORBIDDEN_QUERY_TOKEN_KEYS = ("token", "access_token", "jwt", "authorization", "auth")


@contextmanager
def _short_lived_db(websocket: WebSocket):
    """
    Open a short-lived DB session strictly for auth/revalidation and close it immediately
    so long-lived WebSocket connections never pin SQLite/pool connections.
    """
    app_ref = websocket.scope.get("app")
    override = app_ref.dependency_overrides.get(get_db) if app_ref else None
    gen = override() if override is not None else get_db()
    db = next(gen)
    try:
        yield db
    finally:
        try:
            next(gen, None)
        except Exception:
            pass


def _ws_http_reason_code(status_code: int) -> str:
    if status_code == 401:
        return "auth_failure"
    if status_code == 403:
        return "authorization_failure"
    if status_code == 409:
        return "lifecycle_rejected"
    if status_code == 429:
        return "rate_limited"
    return "lifecycle_rejected"


async def _send_ws_error_and_close(
    websocket: WebSocket, code: int, err_code: str, detail: str
) -> None:
    try:
        payload = WebSocketErrorPayload(code=err_code, detail=detail).model_dump(mode="json")
        await asyncio.wait_for(websocket.send_json(payload), timeout=1.5)
    except Exception:
        pass
    try:
        await asyncio.wait_for(websocket.close(code=code, reason=detail[:120]), timeout=1.5)
    except Exception:
        pass


def _revalidate_conn_with_state(db: Session, trip_id: str, user_id: str):
    """Verify current user, trip status, fleet verification, and tracking session state."""
    from ..repositories import booking_repo as bk_repo
    from ..repositories import tracking_repo as tr_repo
    from ..schemas_phase5b import WS_CLOSE_INVALID_STATE

    u_row = db.query(UserModel).filter(UserModel.id == user_id).first()
    tr_row = bk_repo.get_trip_with_details(db, trip_id)
    if (
        not u_row
        or not u_row.is_verified
        or not bool(getattr(u_row, "is_active", True))
        or not tr_row
    ):
        return False, "Tracking access no longer permitted.", WS_CLOSE_FORBIDDEN, None, None

    if str(tr_row.status) != "in_progress":
        return False, "Trip is no longer in progress.", WS_CLOSE_INVALID_STATE, None, None

    is_adm = getattr(u_row, "role", "commuter") == "admin"
    is_drv = bool(
        tr_row.driver
        and tr_row.driver.user_id == user_id
        and tr_row.driver.status == "active"
        and tr_row.driver.verification_status == "verified"
        and tr_row.vehicle
        and tr_row.vehicle.status == "active"
        and tr_row.vehicle.verification_status == "verified"
    )
    is_pax = tr_repo.has_active_passenger_booking(db, tr_row.id, user_id)
    if not (is_adm or is_drv or is_pax):
        return False, "Participant eligibility revoked.", WS_CLOSE_FORBIDDEN, None, None

    sess = tr_repo.get_session_by_trip_id(db, tr_row.id)
    if (sess is not None and sess.status == "stopped") or tracking_ws_manager.is_trip_terminated(trip_id):
        return False, "Tracking session stopped.", WS_CLOSE_INVALID_STATE, None, None

    return True, "", WS_CLOSE_FORBIDDEN, tr_row, sess


def _revalidate_conn_db(db: Session, trip_id: str, user_id: str):
    ok, detail, code, _, _ = _revalidate_conn_with_state(db, trip_id, user_id)
    return ok, detail, code


@router.websocket("/{trip_id}/tracking/ws")
async def trip_tracking_websocket(websocket: WebSocket, trip_id: str):
    """
    Trip-scoped real-time live GPS tracking WebSocket channel.
    Security:
    - Origin allowlist validation when Origin header is present.
    - Rejects query-string tokens to avoid credential leakage in URLs/logs.
    - Supports Authorization Bearer header (non-browser clients) OR first-frame JSON auth
      `{"type": "auth", "token": "<jwt>"}` inside a strict 5s timeout (browser clients).
    - Reuses JWT + DB user + strict trip participant/driver/admin authorization.
    - Closes DB session immediately after verification and cleanly removes connections on exit.
    """
    tracking_ws_manager.bind_loop(asyncio.get_running_loop())

    if not is_ws_origin_allowed(websocket.headers.get("origin")):
        safe_record_tracking_event(
            event_name="tracking_ws_rejected",
            category="websocket",
            severity="warning",
            reason_code="authorization_failure",
            trip_id=trip_id,
            participant_role="anonymous",
            detail_summary="Rejected WebSocket upgrade due to disallowed Origin header.",
        )
        await websocket.close(code=WS_CLOSE_FORBIDDEN, reason="Origin not permitted.")
        return

    # Reject insecure tokens passed via query string
    if any(k in websocket.query_params for k in FORBIDDEN_QUERY_TOKEN_KEYS):
        safe_record_tracking_event(
            event_name="tracking_ws_rejected",
            category="websocket",
            severity="warning",
            reason_code="auth_failure",
            trip_id=trip_id,
            participant_role="anonymous",
            detail_summary="Rejected WebSocket upgrade containing query-parameter token.",
        )
        await websocket.close(
            code=WS_CLOSE_UNAUTHORIZED,
            reason="Query-parameter tokens are disallowed; authenticate via initial auth frame.",
        )
        return

    header_token = extract_bearer_token_from_header(
        websocket.headers.get("authorization")
    )
    client_key: Optional[str] = None
    authed_user_id: Optional[str] = None
    participant_role: Optional[str] = None
    token_exp: int = 0
    initial_state: Optional[TripTrackingStateResponse] = None

    if header_token is not None:
        try:
            with _short_lived_db(websocket) as db:
                user, participant_role, token_exp = authorize_ws_user_and_trip(
                    db, header_token, trip_id, require_active_trip=True
                )
                authed_user_id = str(user.id)
                initial_state = tracking_service.get_trip_tracking_state(
                    db, user, trip_id
                )
        except HTTPException as exc:
            safe_record_tracking_event(
                event_name="tracking_ws_rejected",
                category="websocket",
                severity="warning",
                reason_code=_ws_http_reason_code(exc.status_code),
                trip_id=trip_id,
                participant_role="anonymous",
                detail_summary=str(exc.detail),
            )
            close_code = http_status_to_ws_close_code(exc.status_code)
            await websocket.close(code=close_code, reason=str(exc.detail)[:120])
            return
        await websocket.accept()
    else:
        await websocket.accept()
        try:
            raw_auth = await asyncio.wait_for(
                websocket.receive_text(), timeout=WS_AUTH_TIMEOUT_SECONDS
            )
        except (asyncio.TimeoutError, WebSocketDisconnect):
            safe_record_tracking_event(
                event_name="tracking_ws_rejected",
                category="websocket",
                severity="warning",
                reason_code="auth_failure",
                trip_id=trip_id,
                participant_role="anonymous",
                detail_summary="WebSocket closed before authentication frame arrived.",
            )
            await _send_ws_error_and_close(
                websocket,
                WS_CLOSE_UNAUTHORIZED,
                "auth_timeout",
                "Authentication frame was not received in time.",
            )
            return

        if len(raw_auth.encode("utf-8", errors="ignore")) > WS_MAX_FRAME_BYTES:
            safe_record_tracking_event(
                event_name="tracking_ws_rejected",
                category="websocket",
                severity="warning",
                reason_code="ws_protocol_error",
                trip_id=trip_id,
                participant_role="anonymous",
                detail_summary="Oversized WebSocket auth payload rejected.",
            )
            await _send_ws_error_and_close(
                websocket,
                WS_CLOSE_UNAUTHORIZED,
                "frame_too_large",
                "Authentication payload exceeds maximum allowed size.",
            )
            return

        try:
            auth_msg = json.loads(raw_auth)
        except Exception:
            safe_record_tracking_event(
                event_name="tracking_ws_rejected",
                category="websocket",
                severity="warning",
                reason_code="auth_failure",
                trip_id=trip_id,
                participant_role="anonymous",
                detail_summary="Malformed JSON authentication frame rejected.",
            )
            await _send_ws_error_and_close(
                websocket,
                WS_CLOSE_UNAUTHORIZED,
                "invalid_auth_frame",
                "Expected JSON authentication frame.",
            )
            return

        if (
            not isinstance(auth_msg, dict)
            or auth_msg.get("type") != "auth"
            or not isinstance(auth_msg.get("token"), str)
            or not auth_msg["token"].strip()
        ):
            safe_record_tracking_event(
                event_name="tracking_ws_rejected",
                category="websocket",
                severity="warning",
                reason_code="auth_failure",
                trip_id=trip_id,
                participant_role="anonymous",
                detail_summary="Missing or invalid Bearer token in WS auth frame.",
            )
            await _send_ws_error_and_close(
                websocket,
                WS_CLOSE_UNAUTHORIZED,
                "unauthorized",
                "Missing valid Bearer token in authentication frame.",
            )
            return

        raw_client_key = auth_msg.get("client_key")
        if isinstance(raw_client_key, str) and raw_client_key.strip():
            client_key = raw_client_key.strip()[:64]

        frame_token = auth_msg["token"].strip()
        try:
            with _short_lived_db(websocket) as db:
                user, participant_role, token_exp = authorize_ws_user_and_trip(
                    db, frame_token, trip_id, require_active_trip=True
                )
                authed_user_id = str(user.id)
                initial_state = tracking_service.get_trip_tracking_state(
                    db, user, trip_id
                )
        except HTTPException as exc:
            safe_record_tracking_event(
                event_name="tracking_ws_rejected",
                category="websocket",
                severity="warning",
                reason_code=_ws_http_reason_code(exc.status_code),
                trip_id=trip_id,
                participant_role="anonymous",
                detail_summary=str(exc.detail),
            )
            close_code = http_status_to_ws_close_code(exc.status_code)
            err_tag = "unauthorized" if exc.status_code == 401 else "forbidden"
            if exc.status_code == 409:
                err_tag = "invalid_tracking_state"
            elif exc.status_code == 404:
                err_tag = "not_found"
            await _send_ws_error_and_close(
                websocket, close_code, err_tag, str(exc.detail)
            )
            return

    assert authed_user_id is not None and participant_role is not None and initial_state is not None

    conn, reject_info = await tracking_ws_manager.register_connection(
        websocket=websocket,
        trip_id=trip_id,
        user_id=authed_user_id,
        participant_role=participant_role,
        token_exp=token_exp,
        client_key=client_key,
    )
    if conn is None:
        close_code, reason = reject_info or (WS_CLOSE_RATE_LIMITED, "Connection limit exceeded.")
        safe_record_tracking_event(
            event_name="tracking_ws_rejected",
            category="websocket",
            severity="warning",
            reason_code="rate_limited" if close_code == WS_CLOSE_RATE_LIMITED else "lifecycle_rejected",
            trip_id=trip_id,
            participant_role=participant_role,
            detail_summary=reason,
        )
        await _send_ws_error_and_close(websocket, close_code, "connection_rejected", reason)
        return

    invalid_frames = 0
    try:
        sent_ok = await tracking_ws_manager.send_initial_snapshot(conn, initial_state)
        if not sent_ok:
            return

        while True:
            try:
                raw_msg = await asyncio.wait_for(
                    websocket.receive_text(),
                    timeout=WS_IDLE_HEARTBEAT_TIMEOUT_SECONDS,
                )
            except asyncio.TimeoutError:
                if int(time.time()) >= conn.token_exp:
                    await _send_ws_error_and_close(
                        websocket,
                        WS_CLOSE_UNAUTHORIZED,
                        "token_expired",
                        "Session token expired.",
                    )
                    return
                with _short_lived_db(websocket) as db:
                    still_ok, err_detail, close_code = _revalidate_conn_db(
                        db, trip_id, conn.user_id
                    )
                    if not still_ok:
                        await _send_ws_error_and_close(
                            websocket, close_code, "access_revoked", err_detail
                        )
                        return
                continue

            if len(raw_msg.encode("utf-8", errors="ignore")) > WS_MAX_FRAME_BYTES:
                invalid_frames += 1
                await websocket.send_json(
                    WebSocketErrorPayload(
                        code="frame_too_large",
                        detail="WebSocket frame exceeds maximum allowed size.",
                    ).model_dump(mode="json")
                )
                if invalid_frames >= 3:
                    await _send_ws_error_and_close(
                        websocket, WS_CLOSE_FORBIDDEN, "frame_limit", "Too many oversized frames."
                    )
                    return
                continue

            try:
                msg = json.loads(raw_msg)
            except Exception:
                invalid_frames += 1
                if invalid_frames >= 5:
                    await _send_ws_error_and_close(
                        websocket, WS_CLOSE_FORBIDDEN, "malformed_frames", "Too many malformed frames."
                    )
                    return
                continue

            if not isinstance(msg, dict) or msg.get("type") != "ping":
                invalid_frames += 1
                if invalid_frames >= 3:
                    await _send_ws_error_and_close(
                        websocket,
                        WS_CLOSE_FORBIDDEN,
                        "unsupported_message_limit",
                        "Disconnected due to repeated unsupported client frames.",
                    )
                    return
                try:
                    await asyncio.wait_for(
                        websocket.send_json(
                            WebSocketErrorPayload(
                                code="unsupported_message",
                                detail="Only authenticated heartbeat 'ping' messages are accepted on this channel.",
                            ).model_dump(mode="json")
                        ),
                        timeout=1.5,
                    )
                except Exception:
                    return
                continue

            if int(time.time()) >= conn.token_exp:
                await _send_ws_error_and_close(
                    websocket,
                    WS_CLOSE_UNAUTHORIZED,
                    "token_expired",
                    "Authentication token expired.",
                )
                return
            with _short_lived_db(websocket) as db:
                try:
                    still_ok, err_detail, close_code, tr_row, sess = _revalidate_conn_with_state(
                        db, trip_id, conn.user_id
                    )
                    if not still_ok or tr_row is None:
                        await _send_ws_error_and_close(
                            websocket,
                            close_code,
                            "tracking_stopped"
                            if err_detail == "Tracking session stopped."
                            else "access_revoked",
                            err_detail,
                        )
                        return

                    fresh_state = tracking_service.serialize_tracking_state(
                        db, tr_row, sess
                    )
                    safe_record_tracking_event(
                        event_name="tracking_ws_revalidated",
                        category="websocket",
                        severity="info",
                        trip_id=trip_id,
                        participant_role=conn.participant_role,
                        detail_summary="Heartbeat authorization and tracking state revalidated.",
                        emit_log=False,
                    )
                    pong_payload = project_state_to_ws_event("pong", fresh_state)
                    await asyncio.wait_for(
                        websocket.send_json(pong_payload.model_dump(mode="json")),
                        timeout=1.5,
                    )
                except WebSocketDisconnect:
                    return
    except WebSocketDisconnect:
        pass
    finally:
        tracking_ws_manager.unregister_connection(websocket)


@router.get("/{trip_id}/tracking", response_model=TripTrackingStateResponse)
def get_trip_tracking_state(
    trip_id: str,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Retrieve live GPS tracking state for an authorized driver, active passenger, or admin."""
    return tracking_service.get_trip_tracking_state(db, current_user, trip_id)


@router.post("/{trip_id}/tracking/start", response_model=TripTrackingStateResponse)
def start_trip_tracking(
    trip_id: str,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Activate live GPS tracking for an in-progress trip (assigned eligible driver only)."""
    return tracking_service.start_tracking_session(db, current_user, trip_id)


@router.post("/{trip_id}/tracking/pause", response_model=TripTrackingStateResponse)
def pause_trip_tracking(
    trip_id: str,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Temporarily pause active GPS tracking on an in-progress trip (assigned driver only)."""
    return tracking_service.pause_tracking_session(db, current_user, trip_id)


@router.post("/{trip_id}/tracking/stop", response_model=TripTrackingStateResponse)
def stop_trip_tracking(
    trip_id: str,
    payload: Optional[TrackingStopRequest] = None,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Stop live GPS tracking and purge buffered coordinates (assigned driver or admin)."""
    reason = payload.reason if payload else None
    return tracking_service.stop_tracking_session(db, current_user, trip_id, reason=reason)


@router.post("/{trip_id}/tracking/location", response_model=TripTrackingStateResponse)
def update_trip_location(
    trip_id: str,
    payload: LocationUpdateRequest,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Ingest a validated live GPS update for an active tracking session (assigned driver only)."""
    return tracking_service.ingest_driver_location(db, current_user, trip_id, payload)
