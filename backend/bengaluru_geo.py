"""Bengaluru geographical zones, localities, landmarks, and overlapping grid generator."""

from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class LocalityDef:
    """Geographical definition of a Bengaluru locality."""

    id: str
    name: str
    zone: str
    latitude: float
    longitude: float
    default_radius_m: int
    landmarks: tuple[str, ...]


BENGALURU_CENTER: tuple[float, float] = (12.9716, 77.5946)

BENGALURU_LOCALITIES: tuple[LocalityDef, ...] = (
    # CENTRAL
    LocalityDef(
        "mg-road",
        "MG Road",
        "CENTRAL",
        12.9756,
        77.6066,
        1400,
        ("MG Road Metro", "Trinity Circle", "Church Street", "Barton Centre"),
    ),
    LocalityDef(
        "brigade-road",
        "Brigade Road",
        "CENTRAL",
        12.9719,
        77.6070,
        1200,
        ("Brigade Towers", "Rex Theatre", "Rest House Crescent"),
    ),
    LocalityDef(
        "residency-road",
        "Residency Road",
        "CENTRAL",
        12.9675,
        77.6015,
        1300,
        ("Cash Pharmacy", "Bishop Cotton", "Richmond Circle"),
    ),
    LocalityDef(
        "vasanth-nagar",
        "Vasanth Nagar",
        "CENTRAL",
        12.9896,
        77.5906,
        1500,
        ("Mount Carmel College", "Cunningham Road", "Palace Grounds"),
    ),
    # EAST
    LocalityDef(
        "whitefield",
        "Whitefield",
        "EAST",
        12.9698,
        77.7500,
        2200,
        ("ITPL", "Phoenix Marketcity", "VR Bengaluru", "Hope Farm"),
    ),
    LocalityDef(
        "marathahalli",
        "Marathahalli",
        "EAST",
        12.9591,
        77.6974,
        1800,
        ("Marathahalli Bridge", "Innovative Multiplex", "Outer Ring Road"),
    ),
    LocalityDef(
        "brookefield",
        "Brookefield",
        "EAST",
        12.9668,
        77.7176,
        1600,
        ("Brookefield Mall", "AECS Layout", "Kundalahalli Gate"),
    ),
    LocalityDef(
        "kr-puram",
        "KR Puram",
        "EAST",
        13.0012,
        77.6950,
        2000,
        ("KR Puram Railway Station", "Tin Factory", "Old Madras Road"),
    ),
    # SOUTHEAST
    LocalityDef(
        "hsr-layout",
        "HSR Layout",
        "SOUTHEAST",
        12.9121,
        77.6446,
        1800,
        ("BDA Complex HSR", "27th Main", "Agara Lake"),
    ),
    LocalityDef(
        "bellandur",
        "Bellandur",
        "SOUTHEAST",
        12.9259,
        77.6762,
        2000,
        ("Ecospace", "Bellandur Gate", "Central Mall Bellandur"),
    ),
    LocalityDef(
        "sarjapur-road",
        "Sarjapur Road",
        "SOUTHEAST",
        12.9102,
        77.6845,
        2000,
        ("Wipro Corporate", "Kaikondrahalli", "Iblur Junction"),
    ),
    LocalityDef(
        "electronic-city",
        "Electronic City",
        "SOUTHEAST",
        12.8452,
        77.6602,
        2400,
        ("Infosys Gate", "Wipro Gate", "Neeladri Road", "Phase 1"),
    ),
    LocalityDef(
        "btm-layout",
        "BTM Layout",
        "SOUTHEAST",
        12.9166,
        77.6101,
        1700,
        ("Udupi Garden", "Silk Board", "Madiwala Lake"),
    ),
    # SOUTH
    LocalityDef(
        "jayanagar",
        "Jayanagar",
        "SOUTH",
        12.9308,
        77.5838,
        1700,
        ("Jayanagar 4th Block", "Shopping Complex", "Lalbagh South Gate"),
    ),
    LocalityDef(
        "jp-nagar",
        "JP Nagar",
        "SOUTH",
        12.9063,
        77.5857,
        1900,
        ("Vega City Mall", "JP Nagar Central", "Mini Forest"),
    ),
    LocalityDef(
        "banashankari",
        "Banashankari",
        "SOUTH",
        12.9255,
        77.5468,
        1900,
        ("Banashankari Temple", "BDA Complex BSK", "Kathriguppe"),
    ),
    # NORTH
    LocalityDef(
        "hebbal",
        "Hebbal",
        "NORTH",
        13.0358,
        77.5970,
        2000,
        ("Hebbal Flyover", "Esteem Mall", "Manyata Tech Park"),
    ),
    LocalityDef(
        "yelahanka",
        "Yelahanka",
        "NORTH",
        13.1007,
        77.5963,
        2200,
        ("RMZ Galleria", "Yelahanka New Town", "Allalasandra"),
    ),
    LocalityDef(
        "thanisandra",
        "Thanisandra",
        "NORTH",
        13.0596,
        77.6326,
        1900,
        ("Bhartiya City", "Elements Mall", "Thanisandra Main Road"),
    ),
    LocalityDef(
        "jakkur",
        "Jakkur",
        "NORTH",
        13.0764,
        77.6038,
        1900,
        ("Jakkur Aerodrome", "Jakkur Lake", "Amruthahalli"),
    ),
    # WEST
    LocalityDef(
        "rajajinagar",
        "Rajajinagar",
        "WEST",
        12.9982,
        77.5530,
        1800,
        ("Orion Mall", "World Trade Center", "Dr Rajkumar Road"),
    ),
    LocalityDef(
        "vijayanagar",
        "Vijayanagar",
        "WEST",
        12.9719,
        77.5332,
        1700,
        ("Vijayanagar Metro", "Maruti Mandir", "Chord Road"),
    ),
    LocalityDef(
        "malleshwaram",
        "Malleshwaram",
        "WEST",
        13.0031,
        77.5643,
        1700,
        ("Mantri Square", "Sampige Road", "8th Cross Malleshwaram"),
    ),
    LocalityDef(
        "yeshwanthpur",
        "Yeshwanthpur",
        "WEST",
        13.0250,
        77.5340,
        1900,
        ("Yeshwanthpur Railway Station", "Vaishnavi Sapphire", "Tumkur Road"),
    ),
    # INDIRANAGAR REGION
    LocalityDef(
        "indiranagar",
        "Indiranagar",
        "INDIRANAGAR REGION",
        12.9784,
        77.6408,
        1600,
        ("100 Feet Road", "12th Main", "CMH Road Metro", "Indiranagar Metro"),
    ),
    LocalityDef(
        "domlur",
        "Domlur",
        "INDIRANAGAR REGION",
        12.9610,
        77.6387,
        1500,
        ("EGL Business Park", "Domlur Flyover", "Intermediate Ring Road"),
    ),
    LocalityDef(
        "hal",
        "HAL",
        "INDIRANAGAR REGION",
        12.9569,
        77.6648,
        1900,
        ("HAL Airport", "HAL Heritage Centre", "Old Airport Road"),
    ),
    LocalityDef(
        "cv-raman-nagar",
        "CV Raman Nagar",
        "INDIRANAGAR REGION",
        12.9855,
        77.6639,
        1700,
        ("Bagmane Tech Park", "DRDO Township", "Byrasandra"),
    ),
)

LOCALITY_BY_ID: dict[str, LocalityDef] = {loc.id: loc for loc in BENGALURU_LOCALITIES}
LOCALITY_BY_NAME: dict[str, LocalityDef] = {loc.name.lower(): loc for loc in BENGALURU_LOCALITIES}

ZONE_ORDER: tuple[str, ...] = (
    "CENTRAL",
    "EAST",
    "SOUTHEAST",
    "SOUTH",
    "NORTH",
    "WEST",
    "INDIRANAGAR REGION",
)


@dataclass(frozen=True)
class GridCell:
    """Single overlapping circular search cell."""

    cell_index: int
    latitude: float
    longitude: float
    radius_m: int


def haversine_distance_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Compute great-circle distance in meters between two WGS84 coordinates."""
    r = 6_371_000.0
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2.0) ** 2
    return 2.0 * r * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))


def resolve_locality(identifier: str | None) -> LocalityDef | None:
    """Resolve a locality by slug id, exact name, or partial landmark match."""
    if not identifier:
        return None
    key = identifier.strip().lower()
    if key in LOCALITY_BY_ID:
        return LOCALITY_BY_ID[key]
    if key in LOCALITY_BY_NAME:
        return LOCALITY_BY_NAME[key]
    for loc in BENGALURU_LOCALITIES:
        if key in loc.name.lower() or any(key in lm.lower() for lm in loc.landmarks):
            return loc
    return None


def generate_overlapping_grid(
    center_lat: float,
    center_lon: float,
    search_radius_m: int,
    max_cells: int = 4,
    bounds: tuple[float, float, float, float] | None = None,
) -> list[GridCell]:
    """Divide a search area or viewport into overlapping geographical circles.

    Uses a 2x2 (or 1-cell for small radii) overlapping layout with a 1.35x radius overlap
    multiplier so facilities along cell boundaries are captured cleanly without blind spots.
    """
    if bounds is not None:
        sw_lat, sw_lon, ne_lat, ne_lon = bounds
        lat_span_m = max(400.0, haversine_distance_m(sw_lat, center_lon, ne_lat, center_lon))
        lon_span_m = max(400.0, haversine_distance_m(center_lat, sw_lon, center_lat, ne_lon))
        half_diag_m = 0.5 * math.hypot(lat_span_m, lon_span_m)
        effective_radius = int(min(5000, max(600, half_diag_m)))
    else:
        effective_radius = int(min(5000, max(400, search_radius_m)))

    if max_cells <= 1 or effective_radius <= 800:
        return [
            GridCell(
                cell_index=0,
                latitude=round(center_lat, 6),
                longitude=round(center_lon, 6),
                radius_m=effective_radius,
            )
        ]

    # 2x2 overlapping grid covering the search circle/viewport
    offset_m = effective_radius * 0.48
    cell_radius = int(min(3500, max(500, effective_radius * 0.72)))
    meters_per_deg_lat = 111_320.0
    meters_per_deg_lon = max(10_000.0, 111_320.0 * math.cos(math.radians(center_lat)))

    dlat = offset_m / meters_per_deg_lat
    dlon = offset_m / meters_per_deg_lon

    offsets = [
        (-dlat, -dlon),
        (-dlat, dlon),
        (dlat, -dlon),
        (dlat, dlon),
    ]
    if max_cells >= 5:
        offsets.insert(0, (0.0, 0.0))

    cells: list[GridCell] = []
    for idx, (olat, olon) in enumerate(offsets[:max_cells]):
        cells.append(
            GridCell(
                cell_index=idx,
                latitude=round(center_lat + olat, 6),
                longitude=round(center_lon + olon, 6),
                radius_m=cell_radius,
            )
        )
    return cells


def list_zones_payload() -> list[dict[str, object]]:
    """Serialize all 7 Bengaluru zones and their localities for frontend discovery UI."""
    grouped: dict[str, list[dict[str, object]]] = {zone: [] for zone in ZONE_ORDER}
    for loc in BENGALURU_LOCALITIES:
        grouped[loc.zone].append(
            {
                "id": loc.id,
                "name": loc.name,
                "zone": loc.zone,
                "latitude": loc.latitude,
                "longitude": loc.longitude,
                "default_radius_m": loc.default_radius_m,
                "landmarks": list(loc.landmarks),
            }
        )
    return [{"zone": z, "localities": grouped[z]} for z in ZONE_ORDER]
