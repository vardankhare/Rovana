"""
Pydantic v2 Schemas for Phase 4B:
Persistent User Notifications (redacted metadata, zero arbitrary external URLs or PII).
"""

from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class NotificationResponse(BaseModel):
    """Privacy-safe user notification projection (internal entities only, zero user PII/secrets)."""

    id: str
    category: str
    event_key: str
    title: str
    message: str
    related_entity_type: Optional[str] = None
    related_entity_id: Optional[str] = None
    metadata: Dict[str, Any] = Field(default_factory=dict)
    is_read: bool
    read_at: Optional[datetime] = None
    expires_at: Optional[datetime] = None
    created_at: datetime


class PaginatedNotificationsResponse(BaseModel):
    items: List[NotificationResponse]
    total: int
    unread_count: int
    limit: int
    offset: int


class UnreadCountResponse(BaseModel):
    unread_count: int


class MarkAllReadResponse(BaseModel):
    marked_count: int
    unread_count: int


class NotificationDeleteResponse(BaseModel):
    deleted: bool
    id: str
    unread_count: int
