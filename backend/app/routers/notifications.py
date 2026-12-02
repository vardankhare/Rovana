"""
Authenticated User Notifications Router (Day 8 Phase 4B).
Derives recipient identity strictly from validated Bearer JWT (`get_current_user`).
"""

from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from ..auth_jwt import get_current_user
from ..database import get_db
from ..models import UserModel
from ..schemas_phase4b import (
    MarkAllReadResponse,
    NotificationDeleteResponse,
    NotificationResponse,
    PaginatedNotificationsResponse,
    UnreadCountResponse,
)
from ..services import notification_service

router = APIRouter(prefix="/notifications", tags=["Notifications"])


@router.get("", response_model=PaginatedNotificationsResponse)
def list_my_notifications(
    is_read: Optional[bool] = Query(None),
    category: Optional[str] = Query(None),
    include_archived: bool = Query(False),
    limit: int = Query(20, ge=1, le=50),
    offset: int = Query(0, ge=0, le=10000),
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """List paginated persistent notifications belonging exclusively to the signed-in user."""
    return notification_service.list_user_notifications(
        db=db,
        current_user=current_user,
        is_read=is_read,
        category=category,
        include_archived=include_archived,
        limit=limit,
        offset=offset,
    )


@router.get("/unread-count", response_model=UnreadCountResponse)
def get_my_unread_count(
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Return active unread notification count for the authenticated user."""
    return notification_service.get_unread_count(db, current_user)


@router.post("/read-all", response_model=MarkAllReadResponse)
def mark_all_notifications_read(
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Mark all unread notifications belonging to the authenticated user as read."""
    return notification_service.mark_all_notifications_read(db, current_user)


@router.post("/{notification_id}/read", response_model=NotificationResponse)
def mark_notification_read(
    notification_id: str,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Mark a single notification as read after strict owner verification."""
    return notification_service.mark_notification_read(
        db=db,
        current_user=current_user,
        notification_id=notification_id,
    )


@router.delete("/{notification_id}", response_model=NotificationDeleteResponse)
def delete_notification(
    notification_id: str,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Archive/delete a single notification owned by the authenticated user."""
    return notification_service.delete_notification(
        db=db,
        current_user=current_user,
        notification_id=notification_id,
    )
