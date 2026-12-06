"""Grid-based Bengaluru parking discovery engine (Google Places New + OSM Overpass + Manual DB)."""

from __future__ import annotations

import json
import logging
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from backend.bengaluru_geo import (
    BENGALURU_CENTER,
    GridCell,
    generate_overlapping_grid,
    haversine_distance_m,
    resolve_locality,
)
from modules.database import ParkingDatabase

logger = logging.getLogger(__name__)

PLACES_NEARBY_URL = "https://places.googleapis.com/v1/places:searchNearby"
PLACES_TEXT_URL = "https://places.googleapis.com/v1/places:searchText"
OVERPASS_URL = "https://overpass-api.de/api/interpreter"
OVERPASS_MIRRORS: tuple[str, ...] = (
    OVERPASS_URL,
    "https://overpass.kumi.systems/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
)
NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"

# Billing-conscious field mask requesting only necessary location & metadata fields
PLACES_FIELD_MASK = ",".join(
    [
        "places.id",
        "places.displayName",
        "places.formattedAddress",
        "places.location",
        "places.types",
        "places.primaryType",
        "places.businessStatus",
        "places.priceLevel",
        "places.currentOpeningHours.openNow",
        "places.rating",
        "places.userRatingCount",
    ]
)

AVAILABILITY_VERIFIED_LIVE = "VERIFIED LIVE"
AVAILABILITY_RECENTLY_UPDATED = "RECENTLY UPDATED"
AVAILABILITY_UNKNOWN = "UNKNOWN"
AVAILABILITY_FULL = "FULL"


@dataclass(frozen=True)
class DiscoveredFacility:
    """Unified geographical parking facility representation with strict availability transparency."""

    place_id: str
    name: str
    address: str
    latitude: float
    longitude: float
    facility_type: str
    vehicle_types: list[str]
    dedicated_bays: list[str]
    price_per_hour: float | None
    price_verified: bool
    available_slots: int | None
    total_slots: int | None
    availability_status: str
    last_updated: str
    source: str
    is_open: bool
    locality: str
    zone: str
    straight_distance_m: float
    rating: float | None = None
    user_rating_count: int | None = None
    linked_lot_id: int | None = None
    noise_level: str = "Moderate"
    quiet_score: float = 0.60
    safety_note: str = ""
    is_managed: bool = False
    reserved_slots: int = 0


@dataclass
class QuotaTracker:
    """In-memory API quota & TTL cache tracker adhering to Google Maps Platform policies."""

    daily_limit: int = 500
    cache_ttl_seconds: int = 600
    day_key: str = field(default_factory=lambda: datetime.now(timezone.utc).strftime("%Y-%m-%d"))
    requests_today: int = 0
    cache: dict[str, tuple[float, list[DiscoveredFacility]]] = field(default_factory=dict)

    def _roll_day_if_needed(self) -> None:
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        if today != self.day_key:
            self.day_key = today
            self.requests_today = 0

    def can_consume(self, count: int = 1) -> bool:
        """Return True if remaining daily quota accommodates ``count`` requests."""
        self._roll_day_if_needed()
        return (self.requests_today + count) <= self.daily_limit

    def consume(self, count: int = 1) -> None:
        """Record ``count`` upstream API calls."""
        self._roll_day_if_needed()
        self.requests_today += count

    def get_cached(self, cache_key: str) -> list[DiscoveredFacility] | None:
        """Retrieve non-expired cached facilities for ``cache_key``."""
        entry = self.cache.get(cache_key)
        if entry is None:
            return None
        ts, items = entry
        if (time.monotonic() - ts) > self.cache_ttl_seconds:
            self.cache.pop(cache_key, None)
            return None
        return items

    def put_cached(self, cache_key: str, items: list[DiscoveredFacility]) -> None:
        """Store discovered facilities under ``cache_key`` with current monotonic timestamp."""
        if len(self.cache) > 120:
            # Evict oldest entry to keep memory bounded
            oldest_key = min(self.cache.keys(), key=lambda k: self.cache[k][0])
            self.cache.pop(oldest_key, None)
        self.cache[cache_key] = (time.monotonic(), items)


def _classify_facility_type(
    name: str, tags_or_types: list[str]
) -> tuple[str, list[str], list[str]]:
    lower_name = name.lower()
    joined = " ".join(tags_or_types).lower()

    if "ev" in lower_name or "charging" in lower_name or "electric" in lower_name:
        return "EV Charging & Parking", ["car", "ev", "suv", "bike"], ["ev", "car"]
    if "metro" in lower_name or "transit" in lower_name or "station" in lower_name:
        return "Transit / Metro Parking", ["car", "bike", "ev"], ["bike", "car"]
    if "mall" in lower_name or "plaza" in lower_name or "shopping" in joined:
        return "Commercial / Mall Garage", ["car", "bike", "ev", "suv"], ["car", "suv"]
    if "hospital" in lower_name or "medical" in lower_name:
        return "Hospital Parking", ["car", "suv", "bike"], ["car"]
    if "multi" in lower_name or "underground" in joined or "garage" in joined:
        return "Multi-Level Parking Structure", ["car", "bike", "ev", "suv"], ["car", "ev"]
    if "two wheeler" in lower_name or "bike" in lower_name:
        return "Two-Wheeler Bay", ["bike"], ["bike"]
    return "Public Parking Facility", ["car", "bike", "suv"], ["car"]


class GooglePlacesAPIError(RuntimeError):
    """Raised when Google Places API returns a structured HTTP/API error."""

    def __init__(self, status_code: int, message: str) -> None:
        self.status_code = status_code
        super().__init__(message)


def _post_json(url: str, body: dict[str, Any], headers: dict[str, str]) -> dict[str, Any]:
    req = urllib.request.Request(
        url=url,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json", **headers},
        method="POST",
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=10.0) as resp:
            return json.loads(resp.read().decode("utf-8"))  # type: ignore[no-any-return]
    except urllib.error.HTTPError as exc:
        detail = f"HTTP {exc.code}: {exc.reason}"
        try:
            raw_err = exc.read().decode("utf-8", errors="ignore")
            err_json = json.loads(raw_err)
            api_msg = err_json.get("error", {}).get("message")
            if api_msg:
                detail = f"HTTP {exc.code}: {api_msg}"
        except Exception:
            pass
        raise GooglePlacesAPIError(exc.code, detail) from exc


def _query_google_places_nearby(
    api_key: str,
    cell: GridCell,
    max_results: int = 20,
) -> list[dict[str, Any]]:
    payload = {
        "includedTypes": ["parking"],
        "maxResultCount": min(20, max(1, max_results)),
        "locationRestriction": {
            "circle": {
                "center": {"latitude": cell.latitude, "longitude": cell.longitude},
                "radius": float(cell.radius_m),
            }
        },
    }
    data = _post_json(
        PLACES_NEARBY_URL,
        payload,
        headers={
            "X-Goog-Api-Key": api_key,
            "X-Goog-FieldMask": PLACES_FIELD_MASK,
        },
    )
    places = data.get("places", [])
    return places if isinstance(places, list) else []


def _query_google_places_text(
    api_key: str,
    query_text: str,
    center_lat: float,
    center_lon: float,
    radius_m: int,
    max_results: int = 20,
) -> list[dict[str, Any]]:
    payload = {
        "textQuery": query_text,
        "maxResultCount": min(20, max(1, max_results)),
        "locationBias": {
            "circle": {
                "center": {"latitude": center_lat, "longitude": center_lon},
                "radius": float(min(50000, max(500, radius_m))),
            }
        },
    }
    data = _post_json(
        PLACES_TEXT_URL,
        payload,
        headers={
            "X-Goog-Api-Key": api_key,
            "X-Goog-FieldMask": PLACES_FIELD_MASK,
        },
    )
    places = data.get("places", [])
    return places if isinstance(places, list) else []


def _geocode_bengaluru_nominatim(query_text: str) -> tuple[float, float, str] | None:
    """Resolve any Bengaluru landmark, street, or destination via free OSM Nominatim."""
    cleaned = query_text.strip()
    if not cleaned:
        return None
    params = urllib.parse.urlencode(
        {
            "q": f"{cleaned}, Bengaluru, Karnataka, India",
            "format": "json",
            "limit": 1,
            "viewbox": "77.45,13.15,77.80,12.80",
            "bounded": 1,
        }
    )
    req = urllib.request.Request(
        f"{NOMINATIM_URL}?{params}",
        headers={"User-Agent": "ParkSmartAI/2.0 (Free Bengaluru Parking Discovery)"},
        method="GET",
    )
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(req, timeout=5.0) as resp:
            results = json.loads(resp.read().decode("utf-8"))
        if isinstance(results, list) and results:
            first = results[0]
            return (
                float(first["lat"]),
                float(first["lon"]),
                str(first.get("display_name") or cleaned).split(",")[0],
            )
    except Exception:
        return None
    return None


def _query_osm_overpass_parking(
    center_lat: float,
    center_lon: float,
    radius_m: int,
) -> list[dict[str, Any]]:
    """Query public OpenStreetMap parking facilities & quiet residential streets across mirrors."""
    clamped_radius = min(3500, max(400, radius_m))
    quiet_radius = min(800, clamped_radius)
    query = (
        f"[out:json][timeout:12];"
        f"("
        f'node["amenity"~"^(parking|parking_entrance|motorcycle_parking)$"](around:{clamped_radius},{center_lat},{center_lon});'
        f'way["amenity"="parking"](around:{clamped_radius},{center_lat},{center_lon});'
        f'way["highway"~"^(residential|living_street)$"]["name"]["parking:both"!="no"](around:{quiet_radius},{center_lat},{center_lon});'
        f");"
        f"out center 50;"
    )
    encoded = urllib.parse.urlencode({"data": query}).encode("utf-8")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    last_exc: Exception | None = None
    for mirror in OVERPASS_MIRRORS:
        req = urllib.request.Request(
            mirror,
            data=encoded,
            headers={"User-Agent": "ParkSmartAI/2.0 (Bengaluru Free Smart Parking Discovery)"},
            method="POST",
        )
        try:
            with opener.open(req, timeout=12.0) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
            elements = payload.get("elements", [])
            if isinstance(elements, list):
                return elements
        except Exception as exc:
            last_exc = exc
            logger.debug("Overpass mirror %s failed: %s", mirror, exc)
            continue
    if last_exc is not None:
        raise last_exc
    return []


class ParkingDiscoveryEngine:
    """Geographical grid-based parking discovery with deduplication, caching, and transparency."""

    def __init__(self, db: ParkingDatabase) -> None:
        self.db = db
        self.quota = QuotaTracker(
            daily_limit=int(os.getenv("PLACES_DAILY_QUOTA", "500")),
            cache_ttl_seconds=int(os.getenv("PLACES_CACHE_TTL_SECONDS", "600")),
        )
        self.max_grid_cells = int(os.getenv("PLACES_MAX_GRID_CELLS", "4"))
        self._google_blocked_until: float = 0.0
        self._google_blocked_reason: str = ""

    @property
    def google_api_key(self) -> str:
        """Read Google Maps API key dynamically from environment."""
        return os.getenv("GOOGLE_MAPS_API_KEY", "").strip()

    def _parse_google_place(
        self,
        raw: dict[str, Any],
        *,
        ref_lat: float,
        ref_lon: float,
        locality_name: str,
        zone_name: str,
        now_iso: str,
    ) -> DiscoveredFacility | None:
        place_id = str(raw.get("id", "")).strip()
        loc = raw.get("location") or {}
        lat = loc.get("latitude")
        lon = loc.get("longitude")
        if not place_id or lat is None or lon is None:
            return None

        display_name = raw.get("displayName") or {}
        name = str(display_name.get("text") or "Unnamed Parking Facility")
        address = str(raw.get("formattedAddress") or f"{locality_name}, Bengaluru")
        types = [str(t) for t in (raw.get("types") or [])]
        ftype, vtypes, dbays = _classify_facility_type(name, types)

        business_status = str(raw.get("businessStatus") or "OPERATIONAL")
        open_hours = raw.get("currentOpeningHours") or {}
        is_open = business_status == "OPERATIONAL" and bool(open_hours.get("openNow", True))

        # Google Places API does NOT supply live vacant slot numbers — strictly mark UNKNOWN
        availability_status = AVAILABILITY_UNKNOWN if is_open else AVAILABILITY_FULL
        dist_m = round(haversine_distance_m(ref_lat, ref_lon, float(lat), float(lon)), 1)

        return DiscoveredFacility(
            place_id=f"gplace:{place_id}",
            name=name,
            address=address,
            latitude=float(lat),
            longitude=float(lon),
            facility_type=ftype,
            vehicle_types=vtypes,
            dedicated_bays=dbays,
            price_per_hour=None,
            price_verified=False,
            available_slots=None,
            total_slots=None,
            availability_status=availability_status,
            last_updated=now_iso,
            source="google_places_new",
            is_open=is_open,
            locality=locality_name,
            zone=zone_name,
            straight_distance_m=dist_m,
            rating=float(raw["rating"]) if raw.get("rating") is not None else None,
            user_rating_count=(
                int(raw["userRatingCount"]) if raw.get("userRatingCount") is not None else None
            ),
        )

    def _parse_osm_element(
        self,
        el: dict[str, Any],
        *,
        ref_lat: float,
        ref_lon: float,
        locality_name: str,
        zone_name: str,
        now_iso: str,
    ) -> DiscoveredFacility | None:
        el_type = str(el.get("type", "node"))
        el_id = el.get("id")
        center = el.get("center") or {}
        lat = el.get("lat") if el.get("lat") is not None else center.get("lat")
        lon = el.get("lon") if el.get("lon") is not None else center.get("lon")
        if el_id is None or lat is None or lon is None:
            return None

        tags = el.get("tags") or {}
        highway = str(tags.get("highway", "")).lower()
        amenity = str(tags.get("amenity", "")).lower()

        if highway in {"residential", "living_street"} and not amenity:
            street_name = str(tags.get("name") or "").strip()
            if not street_name:
                return None
            name = f"{street_name} (Quiet Inner Road)"
            address = f"{street_name}, {locality_name}, Bengaluru"
            ftype = "Quiet Inner-Road Street Parking"
            vtypes = ["car", "bike", "suv"]
            dbays = ["car", "bike"]
            noise_level = "Low Noise (Quiet Inner Road)"
            quiet_score = 0.92
            safety_note = (
                "Calm residential side street off the main road. Verify local 'No Parking' "
                "signage and keep residential gates/driveways clear."
            )
            total_slots = None
            price_val: float | None = None
        else:
            name = str(
                tags.get("name") or tags.get("operator") or f"{locality_name} Public Parking"
            )
            street = str(tags.get("addr:street") or tags.get("addr:full") or locality_name)
            address = f"{street}, Bengaluru, Karnataka"
            tag_tokens = [f"{k}={v}" for k, v in tags.items()]
            ftype, vtypes, dbays = _classify_facility_type(name, tag_tokens)
            noise_level = (
                "Low Noise (Off-Street Deck)"
                if any(tok in ftype.lower() for tok in ("garage", "multi-level"))
                else "Moderate"
            )
            quiet_score = 0.80 if "Off-Street" in noise_level else 0.70
            safety_note = "Public OpenStreetMap parking location; check signage on arrival."

            capacity_raw = tags.get("capacity")
            total_slots = (
                int(str(capacity_raw))
                if capacity_raw is not None and str(capacity_raw).isdigit()
                else None
            )
            fee_flag = str(tags.get("fee", "")).lower()
            price_val = 0.0 if fee_flag == "no" else None

        dist_m = round(haversine_distance_m(ref_lat, ref_lon, float(lat), float(lon)), 1)
        return DiscoveredFacility(
            place_id=f"osm:{el_type}:{el_id}",
            name=name,
            address=address,
            latitude=float(lat),
            longitude=float(lon),
            facility_type=ftype,
            vehicle_types=vtypes,
            dedicated_bays=dbays,
            price_per_hour=price_val,
            price_verified=price_val is not None,
            available_slots=None,  # OSM provides capacity at most, NEVER live occupancy
            total_slots=total_slots,
            availability_status=AVAILABILITY_UNKNOWN,
            last_updated=now_iso,
            source="osm_overpass",
            is_open=True,
            locality=locality_name,
            zone=zone_name,
            straight_distance_m=dist_m,
            noise_level=noise_level,
            quiet_score=quiet_score,
            safety_note=safety_note,
        )

    def _sqlite_manual_facilities(
        self,
        *,
        ref_lat: float,
        ref_lon: float,
        radius_m: int,
        locality_name: str,
        zone_name: str,
        now_iso: str,
    ) -> list[DiscoveredFacility]:
        """Include local SQLite lots within radius or matching locality with transparent labels."""
        lots = self.db.list_lots()
        results: list[DiscoveredFacility] = []
        for lot in lots:
            dist_m = round(haversine_distance_m(ref_lat, ref_lon, lot.latitude, lot.longitude), 1)
            area_match = locality_name.lower() in lot.area.lower()
            if dist_m > max(radius_m, 2500) and not area_match:
                continue

            if not lot.is_open or lot.available_slots <= 0:
                avail_status = AVAILABILITY_FULL
            else:
                avail_status = AVAILABILITY_RECENTLY_UPDATED

            results.append(
                DiscoveredFacility(
                    place_id=f"sqlite_lot:{lot.lot_id}",
                    name=lot.name,
                    address=f"{lot.area}, Bengaluru (Managed Facility)",
                    latitude=lot.latitude,
                    longitude=lot.longitude,
                    facility_type="Managed Smart Facility (Simulated / Manual)",
                    vehicle_types=list(lot.vehicle_types),
                    dedicated_bays=list(lot.dedicated_bays),
                    price_per_hour=lot.price_per_hour,
                    price_verified=True,
                    available_slots=lot.available_slots,
                    total_slots=lot.total_slots,
                    availability_status=avail_status,
                    last_updated=now_iso,
                    source="sqlite_manual",
                    is_open=lot.is_open,
                    locality=lot.area,
                    zone=zone_name,
                    straight_distance_m=dist_m,
                    linked_lot_id=lot.lot_id,
                )
            )
        return results

    def discover(
        self,
        *,
        latitude: float | None = None,
        longitude: float | None = None,
        locality_id: str | None = None,
        query: str | None = None,
        radius_m: int = 1800,
        bounds: tuple[float, float, float, float] | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> dict[str, Any]:
        """Run overlapping grid parking discovery with Place ID deduplication and caching."""
        loc = resolve_locality(locality_id) or resolve_locality(query)
        geocoded_label: str | None = None
        if latitude is None and longitude is None and loc is None and query and query.strip():
            geo_hit = _geocode_bengaluru_nominatim(query)
            if geo_hit is not None:
                latitude, longitude, geocoded_label = geo_hit

        center_lat = (
            latitude
            if latitude is not None
            else (loc.latitude if loc is not None else BENGALURU_CENTER[0])
        )
        center_lon = (
            longitude
            if longitude is not None
            else (loc.longitude if loc is not None else BENGALURU_CENTER[1])
        )
        eff_radius = (
            radius_m if radius_m > 0 else (loc.default_radius_m if loc is not None else 1800)
        )
        locality_name = loc.name if loc is not None else (geocoded_label or "Bengaluru")
        zone_name = loc.zone if loc is not None else "BENGALURU"
        now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")

        cells = generate_overlapping_grid(
            center_lat,
            center_lon,
            eff_radius,
            max_cells=self.max_grid_cells,
            bounds=bounds,
        )

        cache_key = (
            f"{round(center_lat, 3)}:{round(center_lon, 3)}:{eff_radius}:"
            f"{(query or '').strip().lower()}:{bool(self.google_api_key)}"
        )

        cached = self.quota.get_cached(cache_key)
        cache_hit = cached is not None
        warnings: list[str] = []
        provider_used = "cache"

        if cached is not None:
            discovered = list(cached)
        else:
            deduped: dict[str, DiscoveredFacility] = {}
            api_key = self.google_api_key

            if api_key:
                if time.monotonic() < self._google_blocked_until:
                    warnings.append(
                        f"Google Places API paused ({self._google_blocked_reason}); using free OpenStreetMap & Bengaluru directory."
                    )
                else:
                    provider_used = "google_places_new"
                    needed_calls = len(cells) + (1 if query else 0)
                    if not self.quota.can_consume(needed_calls):
                        warnings.append(
                            "Daily Google Places API quota cap reached; showing cached/local facilities."
                        )
                    else:
                        try:
                            for cell in cells:
                                places = _query_google_places_nearby(api_key, cell)
                                self.quota.consume(1)
                                for raw in places:
                                    parsed = self._parse_google_place(
                                        raw,
                                        ref_lat=center_lat,
                                        ref_lon=center_lon,
                                        locality_name=locality_name,
                                        zone_name=zone_name,
                                        now_iso=now_iso,
                                    )
                                    if parsed and parsed.place_id not in deduped:
                                        deduped[parsed.place_id] = parsed

                            if query and query.strip():
                                text_places = _query_google_places_text(
                                    api_key,
                                    f"parking near {query.strip()} Bengaluru",
                                    center_lat,
                                    center_lon,
                                    eff_radius,
                                )
                                self.quota.consume(1)
                                for raw in text_places:
                                    parsed = self._parse_google_place(
                                        raw,
                                        ref_lat=center_lat,
                                        ref_lon=center_lon,
                                        locality_name=locality_name,
                                        zone_name=zone_name,
                                        now_iso=now_iso,
                                    )
                                    if parsed and parsed.place_id not in deduped:
                                        deduped[parsed.place_id] = parsed
                        except (urllib.error.URLError, GooglePlacesAPIError) as exc:
                            logger.warning("Google Places API error: %s", exc)
                            if isinstance(exc, GooglePlacesAPIError) and exc.status_code in (
                                401,
                                403,
                            ):
                                self._google_blocked_until = time.monotonic() + 600.0
                                self._google_blocked_reason = str(exc)
                            warnings.append(
                                f"Google Places API unavailable ({exc}); falling back to free OpenStreetMap discovery."
                            )

            if not api_key or not deduped:
                if api_key and not deduped:
                    provider_used = "osm_overpass_fallback"
                else:
                    provider_used = "osm_overpass"
                    warnings.append(
                        "Free OpenStreetMap Overpass + OSRM discovery active (no billing required). "
                        "External OSM facility slot counts are marked UNKNOWN unless manually updated."
                    )
                try:
                    elements = _query_osm_overpass_parking(center_lat, center_lon, eff_radius)
                    seen_quiet_names: set[str] = set()
                    quiet_count = 0
                    for el in elements:
                        parsed = self._parse_osm_element(
                            el,
                            ref_lat=center_lat,
                            ref_lon=center_lon,
                            locality_name=locality_name,
                            zone_name=zone_name,
                            now_iso=now_iso,
                        )
                        if not parsed:
                            continue
                        if parsed.facility_type == "Quiet Inner-Road Street Parking":
                            if parsed.name in seen_quiet_names or quiet_count >= 8:
                                continue
                            seen_quiet_names.add(parsed.name)
                            quiet_count += 1
                        if parsed.place_id not in deduped:
                            deduped[parsed.place_id] = parsed
                except Exception as exc:
                    logger.warning(
                        "OSM Overpass query failed (%s); falling back to local lots.", exc
                    )
                    warnings.append(
                        "Public OpenStreetMap Overpass feed is temporarily unreachable; showing "
                        "Bengaluru public parking & quiet inner-road directory (occupancy UNKNOWN)."
                    )

            # Always include curated quiet inner-road & local Bengaluru directory spots for the area
            from backend.bengaluru_directory import fallback_directory_facilities

            for item in fallback_directory_facilities(
                ref_lat=center_lat,
                ref_lon=center_lon,
                radius_m=eff_radius,
                locality_name=locality_name,
                now_iso=now_iso,
            ):
                if item.place_id not in deduped:
                    deduped[item.place_id] = item

            # Merge local SQLite managed/simulated facilities for transparency & live updates
            for manual in self._sqlite_manual_facilities(
                ref_lat=center_lat,
                ref_lon=center_lon,
                radius_m=eff_radius,
                locality_name=locality_name,
                zone_name=zone_name,
                now_iso=now_iso,
            ):
                deduped[manual.place_id] = manual

            discovered = sorted(deduped.values(), key=lambda f: f.straight_distance_m)
            self.quota.put_cached(cache_key, discovered)

        # Optional text filter across name/address/facility_type when user types landmark/street
        if query and query.strip() and loc is None:
            q_lower = query.strip().lower()
            text_filtered = [
                f
                for f in discovered
                if q_lower in f.name.lower()
                or q_lower in f.address.lower()
                or q_lower in f.facility_type.lower()
            ]
            if text_filtered:
                discovered = text_filtered

        total_count = len(discovered)
        start = max(0, (page - 1) * page_size)
        end = start + page_size
        paged = discovered[start:end]

        return {
            "center": {"latitude": center_lat, "longitude": center_lon},
            "locality": locality_name,
            "zone": zone_name,
            "radius_m": eff_radius,
            "grid_cells_searched": len(cells),
            "cache_hit": cache_hit,
            "provider": provider_used,
            "quota_used_today": self.quota.requests_today,
            "quota_daily_limit": self.quota.daily_limit,
            "total_discovered": total_count,
            "page": page,
            "page_size": page_size,
            "has_more": end < total_count,
            "warnings": warnings,
            "facilities": paged,
        }
