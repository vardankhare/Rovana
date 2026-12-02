"""
Isolated Guided Demo Journey API Router (`/api/v1/demo-journey`).

Strictly non-production and non-DB-mutating: exposes the Mumbai Airport
shared cab pooling demonstration journey without touching real user data,
bookings, payments, OTPs, or GPS tracking tables.
"""

from typing import Optional
from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from ..services.demo_fleet_data import list_demo_drivers_showcase
from ..services.demo_journey_service import (
    DemoActionKey,
    _assert_demo_allowed,
    execute_demo_journey_action,
    get_demo_journey_state,
)

router = APIRouter(prefix="/demo-journey", tags=["Demo Journey (Presentation)"])


class DemoJourneyActionRequest(BaseModel):
    session_id: Optional[str] = Field(None, max_length=64)
    action: DemoActionKey
    safety_note: Optional[str] = Field(None, max_length=180)


@router.get("/drivers")
def demo_drivers(
    search: Optional[str] = Query(None, max_length=100),
    availability: Optional[str] = Query(None, max_length=32),
    category: Optional[str] = Query(None, max_length=32),
):
    """Return isolated demo driver and vehicle showcase profiles."""
    _assert_demo_allowed()
    return list_demo_drivers_showcase(
        search=search,
        availability=availability,
        category=category,
    )


@router.get("/state")
def demo_state(session_id: Optional[str] = Query(None, max_length=64)):
    """Return or initialize an isolated interactive demo journey session."""
    return get_demo_journey_state(session_id=session_id)


@router.post("/action")
def demo_action(payload: DemoJourneyActionRequest):
    """Execute a guided demo stage transition or reset the demo session."""
    return execute_demo_journey_action(
        payload.action,
        session_id=payload.session_id,
        safety_note=payload.safety_note,
    )
