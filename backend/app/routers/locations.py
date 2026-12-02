"""
Locations API Router for Rovana.
"""

from fastapi import APIRouter
from typing import List
from ..locations import LOCATIONS
from ..schemas import LocationResponse

router = APIRouter(prefix="/locations", tags=["Locations"])

@router.get("", response_model=List[LocationResponse])
def get_locations():
    """Retrieve list of pre-configured Mumbai transit locations with coordinates."""
    return LOCATIONS
