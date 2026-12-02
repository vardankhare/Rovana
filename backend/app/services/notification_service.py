"""
Centralized Notification Service (Day 8 Phase 4B).
Provides validated, deduplicated, PII-safe notification creation, post-commit
fault-isolated batch dispatch (so notification issues never corrupt critical booking
or seat allocation transactions), paginated retrieval, read/unread management,
and soft-archival deletion.
"""

from dataclasses import dataclass
from datetime import datetime, timezone
import logging
import re
from typing import Any, Dict, List, Optional
import uuid

from fastapi import HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..models import NotificationModel, UserModel
from ..repositories import booking_repo, notification_repo
from ..schemas_phase4b import (
    MarkAllReadResponse,
    NotificationDeleteResponse,
    NotificationResponse,
    PaginatedNotificationsResponse,
    UnreadCountResponse,
)

logger = logging.getLogger("rovana.notifications")

VALID_CATEGORIES = frozenset(
    {"match", "booking", "trip", "driver_fleet", "admin_ops", "account"}
)
VALID_ENTITY_TYPES = frozenset(
    {
        "match_offer",
        "booking",
        "shared_trip",
        "driver_trip",
        "driver_profile",
        "vehicle",
        "ride_request",
        "admin_fleet",
        "account",
    }
)
SENSITIVE_KEYS = frozenset(
    {
        "password",
        "token",
        "jwt",
        "otp",
        "code",
        "secret",
        "email",
        "phone",
        "license_number",
        "plate_number",
        "authorization",
        "url",
        "redirect",
        "href",
    }
)
SAFE_ID_PATTERN = re.compile(r"^[A-Za-z0-9_\-:]{1,64}$")


@dataclass(frozen=True)
class PendingNotificationSpec:
    user_id: str
    category: str
    event_key: str
    title: str
    message: str
    related_entity_type: Optional[str] = None
    related_entity_id: Optional[str] = None
    dedupe_key: Optional[str] = None
    metadata: Optional[Dict[str, Any]] = None
    expires_at: Optional[datetime] = None


def sanitize_metadata(raw: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Allow only bounded scalar non-PII, non-URL metadata values."""
    if not raw or not isinstance(raw, dict):
        return {}
    cleaned: Dict[str, Any] = {}
    for k, v in list(raw.items())[:12]:
        key_clean = str(k).strip().lower()[:40]
        if not key_clean or key_clean in SENSITIVE_KEYS:
            continue
        if isinstance(v, bool):
            cleaned[key_clean] = v
        elif isinstance(v, (int, float)):
            cleaned[key_clean] = v
        elif isinstance(v, str):
            val = v.strip()[:120]
            if not val:
                continue
            low = val.lower()
            if (
                "http://" in low
                or "https://" in low
                or "javascript:" in low
                or "@" in val
            ):
                continue
            cleaned[key_clean] = val
    return cleaned


def serialize_notification(row: NotificationModel) -> NotificationResponse:
    """Project `NotificationModel` cleanly omitting internal user_id and secret fields."""
    meta = sanitize_metadata(
        row.metadata_json if isinstance(row.metadata_json, dict) else {}
    )
    return NotificationResponse(
        id=row.id,
        category=row.category,
        event_key=row.event_key,
        title=row.title,
        message=row.message,
        related_entity_type=row.related_entity_type,
        related_entity_id=row.related_entity_id,
        metadata=meta,
        is_read=bool(row.is_read),
        read_at=row.read_at,
        expires_at=row.expires_at,
        created_at=row.created_at,
    )


def _create_single_in_session(
    db: Session,
    spec: PendingNotificationSpec,
    now_utc: datetime,
) -> Optional[NotificationModel]:
    if not spec.user_id:
        return None
    if spec.category not in VALID_CATEGORIES:
        raise ValueError(f"Unsupported notification category '{spec.category}'.")
    if spec.related_entity_type is not None and spec.related_entity_type not in VALID_ENTITY_TYPES:
        raise ValueError(
            f"Unsupported notification entity type '{spec.related_entity_type}'."
        )

    entity_id = (
        spec.related_entity_id.strip()[:64]
        if spec.related_entity_id and SAFE_ID_PATTERN.match(spec.related_entity_id.strip())
        else None
    )
    dedupe = spec.dedupe_key.strip()[:120] if spec.dedupe_key else None
    if dedupe and notification_repo.find_existing_by_dedupe(db, spec.user_id, dedupe):
        return None

    title_clean = spec.title.strip()[:120]
    msg_clean = spec.message.strip()[:400]
    if not title_clean or not msg_clean:
        raise ValueError("Notification title and message must be non-empty.")

    notif = NotificationModel(
        id=str(uuid.uuid4()),
        user_id=str(spec.user_id),
        category=spec.category,
        event_key=spec.event_key.strip()[:64],
        dedupe_key=dedupe,
        title=title_clean,
        message=msg_clean,
        related_entity_type=spec.related_entity_type,
        related_entity_id=entity_id,
        metadata_json=sanitize_metadata(spec.metadata),
        is_read=False,
        read_at=None,
        expires_at=spec.expires_at,
        archived_at=None,
        created_at=now_utc,
    )
    try:
        with db.begin_nested():
            db.add(notif)
            db.flush()
        return notif
    except IntegrityError:
        # Duplicate dedupe_key or missing/deleted FK user: keep savepoint failure isolated
        return None


def create_notification(
    db: Session,
    spec: PendingNotificationSpec,
    now_utc: Optional[datetime] = None,
) -> Optional[NotificationModel]:
    """Persist a single validated notification explicitly and commit cleanly."""
    now = now_utc or datetime.now(timezone.utc)
    created = _create_single_in_session(db, spec, now)
    if created is not None:
        db.commit()
        db.refresh(created)
    return created


def dispatch_safe_batch(
    db: Session,
    specs: List[PendingNotificationSpec],
    now_utc: Optional[datetime] = None,
) -> int:
    """
    Fault-isolated post-commit dispatcher used after critical booking/seat/trip/fleet
    transactions succeed. Never raises to callers so notification errors cannot
    corrupt committed transactional domain state.
    """
    if not specs:
        return 0
    now = now_utc or datetime.now(timezone.utc)
    created_count = 0
    try:
        for spec in specs:
            created = _create_single_in_session(db, spec, now)
            if created is not None:
                created_count += 1
        if created_count > 0:
            db.commit()
        else:
            if db.in_transaction():
                db.rollback()
    except Exception as exc:
        logger.warning(
            "Non-blocking notification dispatch failure (%d specs): %s",
            len(specs),
            exc.__class__.__name__,
        )
        try:
            db.rollback()
        except Exception:
            pass
        return 0
    return created_count


def list_user_notifications(
    db: Session,
    current_user: UserModel,
    is_read: Optional[bool] = None,
    category: Optional[str] = None,
    include_archived: bool = False,
    limit: int = 20,
    offset: int = 0,
    now_utc: Optional[datetime] = None,
) -> PaginatedNotificationsResponse:
    if category and category not in VALID_CATEGORIES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid notification category '{category}'.",
        )
    now = now_utc or datetime.now(timezone.utc)
    items, total, unread = notification_repo.list_for_user(
        db=db,
        user_id=str(current_user.id),
        now_utc=now,
        is_read=is_read,
        category=category,
        include_archived=include_archived,
        limit=limit,
        offset=offset,
    )
    return PaginatedNotificationsResponse(
        items=[serialize_notification(r) for r in items],
        total=total,
        unread_count=unread,
        limit=limit,
        offset=offset,
    )


def get_unread_count(
    db: Session,
    current_user: UserModel,
    now_utc: Optional[datetime] = None,
) -> UnreadCountResponse:
    now = now_utc or datetime.now(timezone.utc)
    uid = str(current_user.id)
    notification_repo.archive_expired_for_user(db, uid, now)
    return UnreadCountResponse(
        unread_count=notification_repo.count_unread_for_user(db, uid, now)
    )


def _get_authorized_active_notification(
    db: Session,
    current_user: UserModel,
    notification_id: str,
) -> NotificationModel:
    cleaned = notification_id.strip()
    if not cleaned or len(cleaned) > 64 or any(ord(ch) < 32 for ch in cleaned):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid notification identifier format.",
        )
    notif = notification_repo.get_by_id(db, cleaned)
    if not notif or notif.archived_at is not None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Notification not found.",
        )
    if notif.user_id != str(current_user.id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access forbidden: you cannot access another user's notifications.",
        )
    return notif


def mark_notification_read(
    db: Session,
    current_user: UserModel,
    notification_id: str,
    now_utc: Optional[datetime] = None,
) -> NotificationResponse:
    now = now_utc or datetime.now(timezone.utc)
    with booking_repo.atomic_write_transaction(db):
        notif = _get_authorized_active_notification(db, current_user, notification_id)
        if not notif.is_read:
            notif.is_read = True
            notif.read_at = now
    reloaded = notification_repo.get_by_id(db, notification_id.strip())
    assert reloaded is not None
    return serialize_notification(reloaded)


def mark_all_notifications_read(
    db: Session,
    current_user: UserModel,
    now_utc: Optional[datetime] = None,
) -> MarkAllReadResponse:
    now = now_utc or datetime.now(timezone.utc)
    uid = str(current_user.id)
    notification_repo.archive_expired_for_user(db, uid, now)
    marked = notification_repo.mark_all_read_for_user(db, uid, now)
    remaining_unread = notification_repo.count_unread_for_user(db, uid, now)
    return MarkAllReadResponse(marked_count=marked, unread_count=remaining_unread)


def delete_notification(
    db: Session,
    current_user: UserModel,
    notification_id: str,
    now_utc: Optional[datetime] = None,
) -> NotificationDeleteResponse:
    """Soft-archive the user's notification while preserving underlying history cleanly."""
    now = now_utc or datetime.now(timezone.utc)
    uid = str(current_user.id)
    with booking_repo.atomic_write_transaction(db):
        notif = _get_authorized_active_notification(db, current_user, notification_id)
        notif.archived_at = now
        notif.is_read = True
        if notif.read_at is None:
            notif.read_at = now
    remaining_unread = notification_repo.count_unread_for_user(db, uid, now)
    return NotificationDeleteResponse(
        deleted=True,
        id=notification_id.strip(),
        unread_count=remaining_unread,
    )
