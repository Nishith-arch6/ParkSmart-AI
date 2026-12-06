"""Traffic-aware driving route distance and ETA service (Google Routes API + road fallback)."""

from __future__ import annotations

import json
import os
import time
import urllib.request
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from backend.bengaluru_geo import haversine_distance_m

ROUTES_API_URL = "https://routes.googleapis.com/directions/v2:computeRoutes"
ROUTES_FIELD_MASK = "routes.distanceMeters,routes.duration,routes.staticDuration"
ROUTES_POLYLINE_FIELD_MASK = (
    "routes.distanceMeters,routes.duration,routes.staticDuration,routes.polyline.encodedPolyline"
)
OSRM_ROUTE_URL = "https://router.project-osrm.org/route/v1/driving"


@dataclass(frozen=True)
class RouteEstimate:
    """Road distance and ETA estimate between origin and a parking facility."""

    distance_m: float
    duration_seconds: int
    eta_minutes: float
    traffic_aware: bool
    source: str


@dataclass(frozen=True)
class RouteGeometryResult:
    """Full driving route estimate including decoded [[lat, lon], ...] polyline."""

    distance_m: float
    duration_seconds: int
    eta_minutes: float
    traffic_aware: bool
    source: str
    polyline: list[list[float]]


def decode_encoded_polyline(encoded: str) -> list[list[float]]:
    """Decode a Google encoded polyline string into [[lat, lon], ...] coordinates."""
    coords: list[list[float]] = []
    index = 0
    lat = 0
    lng = 0
    length = len(encoded)
    while index < length:
        for is_lng in (False, True):
            shift = 0
            result = 0
            while index < length:
                b = ord(encoded[index]) - 63
                index += 1
                result |= (b & 0x1F) << shift
                shift += 5
                if b < 0x20:
                    break
            delta = ~(result >> 1) if (result & 1) else (result >> 1)
            if is_lng:
                lng += delta
            else:
                lat += delta
        coords.append([round(lat / 1e5, 6), round(lng / 1e5, 6)])
    return coords


def _parse_google_duration(raw: str | None) -> int:
    if not raw:
        return 0
    cleaned = raw.strip().rstrip("s")
    try:
        return max(1, int(round(float(cleaned))))
    except ValueError:
        return 0


class RoutesService:
    """Computes driving distances and traffic-aware ETAs with caching."""

    def __init__(self, cache_ttl_seconds: int = 300) -> None:
        self.cache_ttl_seconds = cache_ttl_seconds
        self._cache: dict[str, tuple[float, RouteEstimate]] = {}

    @property
    def google_api_key(self) -> str:
        """Read Google Maps API key dynamically from environment."""
        return os.getenv("GOOGLE_MAPS_API_KEY", "").strip()

    @staticmethod
    def _estimate_bengaluru_speed_kmh(target_time: datetime | None = None) -> float:
        hour = (target_time or datetime.now()).hour
        # Bengaluru peak traffic slowdown during 8-11 AM and 5-9 PM
        if (8 <= hour <= 11) or (17 <= hour <= 21):
            return 16.0
        if 12 <= hour <= 16:
            return 22.0
        return 30.0

    def estimate_route(
        self,
        origin_lat: float,
        origin_lon: float,
        dest_lat: float,
        dest_lon: float,
        *,
        allow_remote: bool = True,
        target_time: datetime | None = None,
    ) -> RouteEstimate:
        """Compute driving distance and ETA, using Google Routes API when key is available."""
        key = (
            f"{round(origin_lat, 4)},{round(origin_lon, 4)}->"
            f"{round(dest_lat, 4)},{round(dest_lon, 4)}"
        )
        cached = self._cache.get(key)
        if cached is not None:
            ts, estimate = cached
            if (time.monotonic() - ts) <= self.cache_ttl_seconds:
                return estimate

        api_key = self.google_api_key
        if api_key and allow_remote:
            try:
                body: dict[str, Any] = {
                    "origin": {
                        "location": {"latLng": {"latitude": origin_lat, "longitude": origin_lon}}
                    },
                    "destination": {
                        "location": {"latLng": {"latitude": dest_lat, "longitude": dest_lon}}
                    },
                    "travelMode": "DRIVE",
                    "routingPreference": "TRAFFIC_AWARE",
                }
                req = urllib.request.Request(
                    ROUTES_API_URL,
                    data=json.dumps(body).encode("utf-8"),
                    headers={
                        "Content-Type": "application/json",
                        "X-Goog-Api-Key": api_key,
                        "X-Goog-FieldMask": ROUTES_FIELD_MASK,
                    },
                    method="POST",
                )
                opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
                with opener.open(req, timeout=8.0) as resp:
                    payload = json.loads(resp.read().decode("utf-8"))
                routes = payload.get("routes") or []
                if routes:
                    top = routes[0]
                    dist_m = float(top.get("distanceMeters") or 0.0)
                    dur_s = _parse_google_duration(top.get("duration"))
                    if dist_m > 0 and dur_s > 0:
                        est = RouteEstimate(
                            distance_m=round(dist_m, 1),
                            duration_seconds=dur_s,
                            eta_minutes=round(dur_s / 60.0, 1),
                            traffic_aware=True,
                            source="google_routes_traffic",
                        )
                        self._cache[key] = (time.monotonic(), est)
                        return est
            except Exception:
                # Fall back cleanly to free OSRM or road-tortuosity network estimate
                pass

        if allow_remote:
            try:
                osrm_url = (
                    f"{OSRM_ROUTE_URL}/{origin_lon},{origin_lat};{dest_lon},{dest_lat}"
                    "?overview=false"
                )
                req = urllib.request.Request(
                    osrm_url,
                    headers={"User-Agent": "ParkSmartAI/2.0 (Free OpenStreetMap Routing)"},
                    method="GET",
                )
                opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
                with opener.open(req, timeout=4.0) as resp:
                    osrm_data = json.loads(resp.read().decode("utf-8"))
                osrm_routes = osrm_data.get("routes") or []
                if osrm_routes:
                    top_osrm = osrm_routes[0]
                    dist_m = float(top_osrm.get("distance") or 0.0)
                    raw_dur_s = float(top_osrm.get("duration") or 0.0)
                    # Apply Bengaluru peak-hour congestion multiplier to free-flow OSRM duration
                    hour = (target_time or datetime.now()).hour
                    congestion_mult = 1.45 if (8 <= hour <= 11 or 17 <= hour <= 21) else 1.15
                    dur_s = max(60, int(round(raw_dur_s * congestion_mult)))
                    if dist_m > 0:
                        est = RouteEstimate(
                            distance_m=round(dist_m, 1),
                            duration_seconds=dur_s,
                            eta_minutes=round(dur_s / 60.0, 1),
                            traffic_aware=False,
                            source="osrm_free_road_network",
                        )
                        self._cache[key] = (time.monotonic(), est)
                        return est
            except Exception:
                # Fall back cleanly to offline road-tortuosity estimate
                pass

        straight_m = haversine_distance_m(origin_lat, origin_lon, dest_lat, dest_lon)
        # Urban road tortuosity factor (~1.32x Euclidean distance)
        road_m = max(50.0, round(straight_m * 1.32, 1))
        speed_kmh = self._estimate_bengaluru_speed_kmh(target_time)
        speed_mps = speed_kmh * 1000.0 / 3600.0
        dur_s = max(60, int(round(road_m / speed_mps)))
        est = RouteEstimate(
            distance_m=road_m,
            duration_seconds=dur_s,
            eta_minutes=round(dur_s / 60.0, 1),
            traffic_aware=False,
            source="estimated_road_network",
        )
        self._cache[key] = (time.monotonic(), est)
        return est

    def get_route_with_geometry(
        self,
        origin_lat: float,
        origin_lon: float,
        dest_lat: float,
        dest_lon: float,
        *,
        target_time: datetime | None = None,
    ) -> RouteGeometryResult:
        """Compute driving route distance, ETA, and road polyline coordinates."""
        api_key = self.google_api_key
        if api_key:
            try:
                body: dict[str, Any] = {
                    "origin": {
                        "location": {"latLng": {"latitude": origin_lat, "longitude": origin_lon}}
                    },
                    "destination": {
                        "location": {"latLng": {"latitude": dest_lat, "longitude": dest_lon}}
                    },
                    "travelMode": "DRIVE",
                    "routingPreference": "TRAFFIC_AWARE",
                }
                req = urllib.request.Request(
                    ROUTES_API_URL,
                    data=json.dumps(body).encode("utf-8"),
                    headers={
                        "Content-Type": "application/json",
                        "X-Goog-Api-Key": api_key,
                        "X-Goog-FieldMask": ROUTES_POLYLINE_FIELD_MASK,
                    },
                    method="POST",
                )
                opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
                with opener.open(req, timeout=8.0) as resp:
                    payload = json.loads(resp.read().decode("utf-8"))
                routes = payload.get("routes") or []
                if routes:
                    top = routes[0]
                    dist_m = float(top.get("distanceMeters") or 0.0)
                    dur_s = _parse_google_duration(top.get("duration"))
                    encoded_poly = str((top.get("polyline") or {}).get("encodedPolyline") or "")
                    coords = (
                        decode_encoded_polyline(encoded_poly)
                        if encoded_poly
                        else [[origin_lat, origin_lon], [dest_lat, dest_lon]]
                    )
                    if dist_m > 0 and dur_s > 0:
                        return RouteGeometryResult(
                            distance_m=round(dist_m, 1),
                            duration_seconds=dur_s,
                            eta_minutes=round(dur_s / 60.0, 1),
                            traffic_aware=True,
                            source="google_routes_traffic",
                            polyline=coords,
                        )
            except Exception:
                pass

        # Free OSRM full road geometry fallback
        try:
            osrm_url = (
                f"{OSRM_ROUTE_URL}/{origin_lon},{origin_lat};{dest_lon},{dest_lat}"
                "?overview=full&geometries=geojson"
            )
            req = urllib.request.Request(
                osrm_url,
                headers={"User-Agent": "ParkSmartAI/2.0 (Free OpenStreetMap Routing)"},
                method="GET",
            )
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with opener.open(req, timeout=5.0) as resp:
                osrm_data = json.loads(resp.read().decode("utf-8"))
            osrm_routes = osrm_data.get("routes") or []
            if osrm_routes:
                top_osrm = osrm_routes[0]
                dist_m = float(top_osrm.get("distance") or 0.0)
                raw_dur_s = float(top_osrm.get("duration") or 0.0)
                hour = (target_time or datetime.now()).hour
                congestion_mult = 1.45 if (8 <= hour <= 11 or 17 <= hour <= 21) else 1.15
                dur_s = max(60, int(round(raw_dur_s * congestion_mult)))
                raw_coords = (top_osrm.get("geometry") or {}).get("coordinates") or []
                polyline = [[float(c[1]), float(c[0])] for c in raw_coords if len(c) >= 2]
                if not polyline:
                    polyline = [[origin_lat, origin_lon], [dest_lat, dest_lon]]
                if dist_m > 0:
                    return RouteGeometryResult(
                        distance_m=round(dist_m, 1),
                        duration_seconds=dur_s,
                        eta_minutes=round(dur_s / 60.0, 1),
                        traffic_aware=False,
                        source="osrm_free_road_network",
                        polyline=polyline,
                    )
        except Exception:
            pass

        est = self.estimate_route(
            origin_lat,
            origin_lon,
            dest_lat,
            dest_lon,
            allow_remote=False,
            target_time=target_time,
        )
        return RouteGeometryResult(
            distance_m=est.distance_m,
            duration_seconds=est.duration_seconds,
            eta_minutes=est.eta_minutes,
            traffic_aware=est.traffic_aware,
            source=est.source,
            polyline=[[origin_lat, origin_lon], [dest_lat, dest_lon]],
        )
