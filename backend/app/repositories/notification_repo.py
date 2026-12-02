"""Repository persistence & indexed queries for `notifications`."""

from datetime import datetime
from typing import List, Optional, Tuple

from sqlalchemy import func, or_, update
from sqlalchemy.orm import Session

from ..models import NotificationModel, UserModel


def archive_expired_for_user(
    db: Session,
    user_id: str,
    now_utc: datetime,
) -> int:
    """Soft-archive past-expiration notifications for a user consistently on read."""
    rows = (
        db.query(NotificationModel)
        .filter(
            NotificationModel.user_id == user_id,
            NotificationModel.archived_at.is_(None),
            NotificationModel.expires_at.is_not(None),
        )
        .all()
    )
    archived = 0
    for row in rows:
        exp = row.expires_at
        if exp is None:
            continue
        if exp.tzinfo is None and now_utc.tzinfo is not None:
            exp = exp.replace(tzinfo=now_utc.tzinfo)
        if exp <= now_utc:
            row.archived_at = now_utc
            row.is_read = True
            if row.read_at is None:
                row.read_at = now_utc
            archived += 1
    if archived > 0:
        db.commit()
    return archived


def count_unread_for_user(
    db: Session,
    user_id: str,
    now_utc: datetime,
) -> int:
    """Fast indexed count of active unread notifications belonging strictly to `user_id`."""
    cutoff = now_utc.replace(tzinfo=None) if (db.bind and db.bind.dialect.name == "sqlite") else now_utc
    return int(
        db.query(func.count(NotificationModel.id))
        .filter(
            NotificationModel.user_id == user_id,
            NotificationModel.is_read == False,
            NotificationModel.archived_at.is_(None),
            or_(
                NotificationModel.expires_at.is_(None),
                NotificationModel.expires_at > cutoff,
            ),
        )
        .scalar()
        or 0
    )


def list_for_user(
    db: Session,
    user_id: str,
    now_utc: datetime,
    is_read: Optional[bool] = None,
    category: Optional[str] = None,
    include_archived: bool = False,
    limit: int = 20,
    offset: int = 0,
) -> Tuple[List[NotificationModel], int, int]:
    """Return paginated notifications, matching total count, and active unread count."""
    archive_expired_for_user(db, user_id, now_utc)
    unread_count = count_unread_for_user(db, user_id, now_utc)

    query = db.query(NotificationModel).filter(NotificationModel.user_id == user_id)
    if not include_archived:
        query = query.filter(NotificationModel.archived_at.is_(None))
    if is_read is not None:
        query = query.filter(NotificationModel.is_read == is_read)
    if category:
        query = query.filter(NotificationModel.category == category)

    total = int(query.count())
    items = (
        query.order_by(NotificationModel.created_at.desc(), NotificationModel.id.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )
    return items, total, unread_count


def get_by_id(db: Session, notification_id: str) -> Optional[NotificationModel]:
    return (
        db.query(NotificationModel)
        .filter(NotificationModel.id == notification_id)
        .first()
    )


def find_existing_by_dedupe(
    db: Session, user_id: str, dedupe_key: str
) -> Optional[NotificationModel]:
    return (
        db.query(NotificationModel)
        .filter(
            NotificationModel.user_id == user_id,
            NotificationModel.dedupe_key == dedupe_key,
        )
        .first()
    )


def mark_all_read_for_user(
    db: Session,
    user_id: str,
    now_utc: datetime,
) -> int:
    stmt = (
        update(NotificationModel)
        .where(
            NotificationModel.user_id == user_id,
            NotificationModel.is_read == False,
            NotificationModel.archived_at.is_(None),
        )
        .values(is_read=True, read_at=now_utc)
    )
    res = db.execute(stmt)
    db.commit()
    return int(res.rowcount or 0)


def list_active_admin_user_ids(
    db: Session,
    exclude_user_id: Optional[str] = None,
) -> List[str]:
    query = db.query(UserModel.id).filter(
        UserModel.role == "admin",
        UserModel.is_verified == True,
        UserModel.is_active == True,
    )
    if exclude_user_id:
        query = query.filter(UserModel.id != exclude_user_id)
    return [str(row[0]) for row in query.order_by(UserModel.created_at.asc()).all()]
