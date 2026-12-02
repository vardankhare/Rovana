"""
Trip Safety & Emergency Reporting Service (Phase 7C-12).
Provides authenticated in-trip incident logging with strict trip-participant authorization,
persistent database records, and persistent administrator notification dispatch.
Explicitly does NOT simulate external police, ambulance, or PSAP dispatch.
"""

from datetime import datetime, timezone
from typing import List, Optional
import uuid

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from ..models import (
    TripBookingModel,
    TripModel,
    TripSafetyIncidentModel,
    UserModel,
)
from ..repositories import booking_repo, notification_repo
from ..schemas_normalized import (
    AdminSafetyIncidentAckRequest,
    TripSafetyIncidentResponse,
    TripSafetyReportRequest,
)
from . import notification_service

SAFETY_NOTICE = (
    "Safety incident recorded and available administrators notified. "
    "Does not contact police or external emergency services—call local emergency services if in immediate danger."
)


def _redacted_reporter_label(role: str, user_id: str) -> str:
    prefix = role.capitalize() if role else "User"
    return f"{prefix} ({str(user_id)[-6:]})"


def _serialize_incident(
    inc: TripSafetyIncidentModel,
    *,
    admins_notified_count: int = 0,
) -> TripSafetyIncidentResponse:
    return TripSafetyIncidentResponse(
        id=str(inc.id),
        trip_id=str(inc.trip_id),
        reporter_role=str(inc.reporter_role),
        reporter_label=_redacted_reporter_label(inc.reporter_role, inc.reporter_user_id),
        incident_type=str(inc.incident_type),
        severity=str(inc.severity),
        description=str(inc.description),
        latitude=float(inc.latitude) if inc.latitude is not None else None,
        longitude=float(inc.longitude) if inc.longitude is not None else None,
        status=str(inc.status),
        admins_notified_count=int(admins_notified_count),
        acknowledged_at=inc.acknowledged_at,
        resolution_notes=inc.resolution_notes,
        resolved_at=inc.resolved_at,
        created_at=inc.created_at,
        notice=SAFETY_NOTICE,
    )


def report_trip_emergency(
    db: Session,
    current_user: UserModel,
    trip_id: str,
    payload: TripSafetyReportRequest,
    now_utc: Optional[datetime] = None,
) -> TripSafetyIncidentResponse:
    now = now_utc or datetime.now(timezone.utc)
    caller_id = str(current_user.id)
    is_admin = getattr(current_user, "role", "commuter") == "admin"

    with booking_repo.atomic_write_transaction(db):
        trip = booking_repo.lock_trip_for_write(db, trip_id)
        if not trip:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Shared trip not found.",
            )

        is_driver = bool(trip.driver and trip.driver.user_id == caller_id)
        active_booking: Optional[TripBookingModel] = None
        if not is_admin and not is_driver:
            active_booking = (
                db.query(TripBookingModel)
                .filter(
                    TripBookingModel.trip_id == trip.id,
                    TripBookingModel.user_id == caller_id,
                    TripBookingModel.status.in_(("confirmed", "boarded")),
                )
                .first()
            )
            if not active_booking:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Access forbidden: only active trip participants, the assigned driver, or an administrator may submit safety reports.",
                )

        if trip.status not in ("scheduled", "upcoming", "in_progress"):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Cannot submit trip safety report while trip status is '{trip.status}'.",
            )

        reporter_role = "admin" if is_admin else ("driver" if is_driver else "passenger")
        inc = TripSafetyIncidentModel(
            id=f"saf_{uuid.uuid4().hex[:12]}",
            trip_id=trip.id,
            booking_id=active_booking.id if active_booking else None,
            reporter_user_id=caller_id,
            reporter_role=reporter_role,
            incident_type=payload.incident_type,
            severity=payload.severity,
            description=payload.description,
            latitude=payload.latitude,
            longitude=payload.longitude,
            status="open",
            created_at=now,
            updated_at=now,
        )
        db.add(inc)
        db.flush()

        orig_n = trip.origin_location.name if trip.origin_location else "Origin"
        dest_n = (
            trip.destination_location.name
            if trip.destination_location
            else "Destination"
        )
        route_label = f"{orig_n} to {dest_n}"
        incident_id = inc.id

    admin_uids = notification_repo.list_active_admin_user_ids(db)
    if admin_uids:
        notification_service.dispatch_safe_batch(
            db,
            [
                notification_service.PendingNotificationSpec(
                    user_id=adm_uid,
                    category="admin_ops",
                    event_key="trip_safety_emergency",
                    title=f"Trip Safety Alert ({payload.severity.upper()})",
                    message=(
                        f"{reporter_role.capitalize()} reported '{payload.incident_type}' on "
                        f"{route_label} ({payload.description[:140]})."
                    ),
                    related_entity_type="shared_trip",
                    related_entity_id=trip_id,
                    dedupe_key=f"safety_alert:{incident_id}:{adm_uid}",
                    metadata={
                        "incident_id": incident_id,
                        "trip_id": trip_id,
                        "incident_type": payload.incident_type,
                        "severity": payload.severity,
                    },
                )
                for adm_uid in admin_uids
            ],
            now,
        )

    reloaded = (
        db.query(TripSafetyIncidentModel)
        .filter(TripSafetyIncidentModel.id == incident_id)
        .first()
    )
    assert reloaded is not None
    return _serialize_incident(reloaded, admins_notified_count=len(admin_uids))


def list_trip_emergencies(
    db: Session,
    current_user: UserModel,
    trip_id: str,
) -> List[TripSafetyIncidentResponse]:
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
            detail="Access forbidden: you are not authorized to view safety reports for this trip.",
        )

    q = db.query(TripSafetyIncidentModel).filter(TripSafetyIncidentModel.trip_id == trip_id)
    if not (is_admin or is_driver):
        q = q.filter(TripSafetyIncidentModel.reporter_user_id == caller_id)

    rows = q.order_by(TripSafetyIncidentModel.created_at.desc()).limit(50).all()
    return [_serialize_incident(r) for r in rows]


def admin_list_safety_incidents(
    db: Session,
    status_filter: Optional[str] = None,
    limit: int = 50,
    offset: int = 0,
) -> List[TripSafetyIncidentResponse]:
    q = db.query(TripSafetyIncidentModel)
    if status_filter:
        if status_filter not in ("open", "acknowledged", "resolved"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid safety incident status filter '{status_filter}'.",
            )
        q = q.filter(TripSafetyIncidentModel.status == status_filter)
    rows = (
        q.order_by(TripSafetyIncidentModel.created_at.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )
    return [_serialize_incident(r) for r in rows]


def admin_acknowledge_safety_incident(
    db: Session,
    admin_user: UserModel,
    incident_id: str,
    payload: AdminSafetyIncidentAckRequest,
    now_utc: Optional[datetime] = None,
) -> TripSafetyIncidentResponse:
    now = now_utc or datetime.now(timezone.utc)
    admin_id = str(admin_user.id)

    with booking_repo.atomic_write_transaction(db):
        q = db.query(TripSafetyIncidentModel).filter(
            TripSafetyIncidentModel.id == incident_id
        )
        if db.bind is not None and db.bind.dialect.name == "postgresql":
            q = q.with_for_update(of=TripSafetyIncidentModel)
        inc = q.first()
        if not inc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Safety incident not found.",
            )

        if inc.status == "resolved":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Safety incident is already resolved.",
            )
        if payload.status == "acknowledged" and inc.status == "acknowledged":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Safety incident is already acknowledged.",
            )

        inc.status = payload.status
        inc.acknowledged_by_user_id = admin_id
        if inc.acknowledged_at is None:
            inc.acknowledged_at = now
        if payload.resolution_notes is not None:
            inc.resolution_notes = payload.resolution_notes
        if payload.status == "resolved":
            inc.resolved_at = now
        inc.updated_at = now

    reloaded = (
        db.query(TripSafetyIncidentModel)
        .filter(TripSafetyIncidentModel.id == incident_id)
        .first()
    )
    assert reloaded is not None
    return _serialize_incident(reloaded)
