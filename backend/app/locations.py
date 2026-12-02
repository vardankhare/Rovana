"""
Realistic Mumbai Location Presets for Rovana Demo
Includes coordinates, zone categories, and human-readable names.
"""

from typing import Dict, List, Optional
from pydantic import BaseModel

class Location(BaseModel):
    id: str
    name: str
    category: str  # Station, Airport, Business, Residential
    lat: float
    lng: float
    address: str
    popular: bool = False

LOCATIONS: List[Location] = [
    Location(
        id="csmt",
        name="Chhatrapati Shivaji Maharaj Terminus (CSMT)",
        category="Station",
        lat=18.9401,
        lng=72.8347,
        address="Fort, South Mumbai",
        popular=True
    ),
    Location(
        id="churchgate",
        name="Churchgate Railway Station",
        category="Station",
        lat=18.9322,
        lng=72.8264,
        address="Churchgate, South Mumbai",
        popular=False
    ),
    Location(
        id="dadar",
        name="Dadar Central & Western Junction",
        category="Station",
        lat=19.0178,
        lng=72.8478,
        address="Dadar East/West Interchange",
        popular=True
    ),
    Location(
        id="bkc",
        name="Bandra Kurla Complex (BKC)",
        category="Business",
        lat=19.0657,
        lng=72.8687,
        address="BKC Financial Hub, Bandra East",
        popular=True
    ),
    Location(
        id="bandra_stn",
        name="Bandra Railway Station (Terminus)",
        category="Station",
        lat=19.0544,
        lng=72.8402,
        address="Bandra West/East, Western Suburbs",
        popular=True
    ),
    Location(
        id="lower_parel",
        name="Lower Parel (One World Center / High Street Phoenix)",
        category="Business",
        lat=18.9953,
        lng=72.8298,
        address="Senapati Bapat Marg, Lower Parel",
        popular=True
    ),
    Location(
        id="airport_t2",
        name="Chhatrapati Shivaji Maharaj Intl Airport (T2)",
        category="Airport",
        lat=19.0974,
        lng=72.8744,
        address="Sahar, Andheri East",
        popular=True
    ),
    Location(
        id="airport_t1",
        name="Domestic Airport (Terminal 1)",
        category="Airport",
        lat=19.0902,
        lng=72.8533,
        address="Vile Parle East",
        popular=False
    ),
    Location(
        id="andheri_stn",
        name="Andheri Railway Station & Metro Interchange",
        category="Station",
        lat=19.1197,
        lng=72.8464,
        address="Andheri West/East",
        popular=True
    ),
    Location(
        id="powai",
        name="Powai (Hiranandani Gardens & IIT Bombay)",
        category="Business",
        lat=19.1176,
        lng=72.9060,
        address="Central Ave, Powai",
        popular=True
    ),
    Location(
        id="nesco_goregaon",
        name="NESCO Exhibition Centre / Goregaon Hub",
        category="Business",
        lat=19.1553,
        lng=72.8542,
        address="Western Express Highway, Goregaon East",
        popular=False
    ),
    Location(
        id="vashi_navi_mumbai",
        name="Vashi Railway Station & Commercial Hub",
        category="Station",
        lat=19.0645,
        lng=72.9984,
        address="Sector 30A, Vashi, Navi Mumbai",
        popular=True
    ),
    Location(
        id="thane_stn",
        name="Thane Junction Railway Station",
        category="Station",
        lat=19.1860,
        lng=72.9756,
        address="Station Road, Thane West",
        popular=True
    ),
    Location(
        id="borivali_stn",
        name="Borivali Railway Station (North Hub)",
        category="Station",
        lat=19.2294,
        lng=72.8574,
        address="Borivali West, Western Suburbs",
        popular=True
    )
]

LOCATION_DICT: Dict[str, Location] = {loc.id: loc for loc in LOCATIONS}

def get_location_by_id(loc_id: str) -> Optional[Location]:
    return LOCATION_DICT.get(loc_id)

def find_or_create_location(name_or_id: str, default_lat: float = 19.0760, default_lng: float = 72.8777) -> Location:
    if name_or_id in LOCATION_DICT:
        return LOCATION_DICT[name_or_id]
    for loc in LOCATIONS:
        if loc.name.lower() == name_or_id.lower() or loc.id.lower() == name_or_id.lower():
            return loc
    # Return synthetic location if user typed custom
    return Location(
        id=name_or_id.lower().replace(" ", "_"),
        name=name_or_id,
        category="Custom",
        lat=default_lat,
        lng=default_lng,
        address=f"Location around {name_or_id}, Mumbai",
        popular=False
    )
