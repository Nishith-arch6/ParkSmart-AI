"""Integrates geographically discovered facilities with the AI recommendation & ML engines."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from backend.places_discovery import (
    AVAILABILITY_FULL,
    AVAILABILITY_UNKNOWN,
    DiscoveredFacility,
)
from backend.routes_service import RouteEstimate, RoutesService
from modules.config import validate_weights
from modules.database import ParkingLot
from modules.prediction import DemandPrediction, DemandPredictor
from modules.recommendation import VALID_VEHICLE_TYPES, ScoreBreakdown


@dataclass(frozen=True)
class RankedDiscoveredFacility:
    """Ranked geographical facility with road route, demand forecast, and score breakdown."""

    rank: int
    facility: DiscoveredFacility
    route: RouteEstimate
    score: float
    breakdown: ScoreBreakdown
    demand: DemandPrediction


def _min_max(val: float, vmin: float, vmax: float) -> float:
    if vmax <= vmin:
        return 0.0
    return (val - vmin) / (vmax - vmin)


class DiscoveryRecommendationService:
    """Applies the ParkSmart AI utility algorithm and Random Forest model to discovered facilities."""

    def __init__(self, predictor: DemandPredictor, routes_service: RoutesService) -> None:
        self.predictor = predictor
        self.routes = routes_service

    def recommend_for_facilities(
        self,
        facilities: list[DiscoveredFacility],
        *,
        origin_lat: float,
        origin_lon: float,
        vehicle_type: str,
        weights: Mapping[str, float],
        max_distance_m: float,
        max_price_per_hour: float,
        top_k: int = 8,
        active_place_id: str | None = None,
        target_time: datetime | None = None,
        facility_type_filter: str | None = None,
        prefer_quiet_roads: bool = False,
    ) -> dict[str, Any]:
        """Filter, route, predict demand, score, and rank discovered facilities."""
        vtype = vehicle_type.strip().lower()
        if vtype not in VALID_VEHICLE_TYPES:
            raise ValueError(
                f"Unsupported vehicle_type '{vehicle_type}'. "
                f"Expected one of: {', '.join(sorted(VALID_VEHICLE_TYPES))}"
            )
        w = validate_weights(weights)

        # Preliminary filter before routing
        candidates: list[DiscoveredFacility] = []
        for fac in facilities:
            if not fac.is_open or fac.availability_status == AVAILABILITY_FULL:
                continue
            if fac.available_slots is not None and fac.available_slots <= 0:
                continue
            if vtype not in fac.vehicle_types:
                continue
            if (
                facility_type_filter
                and facility_type_filter != "All Types"
                and fac.facility_type != facility_type_filter
            ):
                continue
            if (
                fac.price_verified
                and fac.price_per_hour is not None
                and fac.price_per_hour > max_price_per_hour
            ):
                continue
            candidates.append(fac)

        # Sort by straight distance first; query traffic-aware Google Routes only for closest 10
        candidates.sort(key=lambda f: f.straight_distance_m)
        routed: list[tuple[DiscoveredFacility, RouteEstimate]] = []
        for idx, fac in enumerate(candidates):
            route = self.routes.estimate_route(
                origin_lat,
                origin_lon,
                fac.latitude,
                fac.longitude,
                allow_remote=idx < 10,
                target_time=target_time,
            )
            if route.distance_m <= max_distance_m:
                routed.append((fac, route))

        if not routed:
            replan_msg = (
                f"Previously selected facility '{active_place_id}' is unavailable, "
                "and no nearby facilities match your constraints."
                if active_place_id
                else ""
            )
            return {
                "best": None,
                "alternatives": [],
                "ranked": [],
                "replan_notice": replan_msg,
                "weights": w,
                "used_fallback_model": self.predictor.using_fallback,
            }

        distances = [r.distance_m for _, r in routed]
        etas = [r.eta_minutes for _, r in routed]
        verified_prices = [
            f.price_per_hour for f, _ in routed if f.price_verified and f.price_per_hour is not None
        ]
        d_min, d_max = min(distances), max(distances)
        e_min, e_max = min(etas), max(etas)
        p_min = min(verified_prices) if verified_prices else 0.0
        p_max = max(verified_prices) if verified_prices else 0.0

        scored_entries: list[
            tuple[DiscoveredFacility, RouteEstimate, float, ScoreBreakdown, DemandPrediction]
        ] = []
        for fac, route in routed:
            d_norm = _min_max(route.distance_m, d_min, d_max)
            e_norm = _min_max(route.eta_minutes, e_min, e_max)
            # Combine road distance (70%) and traffic-aware ETA (30%) for travel cost
            travel_norm = 0.7 * d_norm + 0.3 * e_norm

            if fac.price_verified and fac.price_per_hour is not None:
                p_norm = _min_max(fac.price_per_hour, p_min, p_max)
            else:
                # Neutral prior when tariff is unverified (never invent fake pricing)
                p_norm = 0.50

            if (
                fac.availability_status != AVAILABILITY_UNKNOWN
                and fac.available_slots is not None
                and fac.total_slots
            ):
                a_norm = max(0.0, min(1.0, fac.available_slots / fac.total_slots))
            else:
                # Neutral prior when real-time vacancy is UNKNOWN
                a_norm = 0.50

            v_match = 1.0 if vtype in fac.dedicated_bays else 0.60

            # Adapt facility into ParkingLot for Random Forest demand prediction
            est_cap = fac.total_slots or 80
            est_occ = (
                max(0, est_cap - fac.available_slots)
                if fac.available_slots is not None
                else int(round(est_cap * 0.50))
            )
            lot_adapter = ParkingLot(
                lot_id=fac.linked_lot_id or 1,
                name=fac.name,
                area=fac.locality,
                latitude=fac.latitude,
                longitude=fac.longitude,
                total_slots=est_cap,
                occupied_slots=est_occ,
                price_per_hour=fac.price_per_hour or 40.0,
                distance_m=route.distance_m,
                vehicle_types=tuple(fac.vehicle_types),
                dedicated_bays=tuple(fac.dedicated_bays),
                is_open=fac.is_open,
            )
            demand = self.predictor.predict(lot_adapter, target_time=target_time)
            h_risk = min(1.0, max(0.0, demand.demand_risk))

            c_dist = w["distance"] * (1.0 - travel_norm)
            c_price = w["price"] * (1.0 - p_norm)
            c_avail = w["availability"] * a_norm
            c_veh = w["vehicle_match"] * v_match
            c_dem = w["demand_risk"] * (1.0 - h_risk)
            # When driver prioritizes calm/quiet inner roads off noisy main arteries, apply bounded bonus
            quiet_bonus = round((fac.quiet_score - 0.50) * 0.20, 4) if prefer_quiet_roads else 0.0

            total_score = round(
                min(1.0, max(0.0, c_dist + c_price + c_avail + c_veh + c_dem + quiet_bonus)), 4
            )
            breakdown = ScoreBreakdown(
                distance=round(c_dist, 4),
                price=round(c_price, 4),
                availability=round(c_avail, 4),
                vehicle_match=round(c_veh, 4),
                demand_risk=round(c_dem, 4),
                feedback_bonus=quiet_bonus,
            )
            scored_entries.append((fac, route, total_score, breakdown, demand))

        scored_entries.sort(key=lambda item: (-item[2], item[1].distance_m, item[0].place_id))
        limited = scored_entries[: max(1, top_k)]
        ranked = [
            RankedDiscoveredFacility(
                rank=idx + 1,
                facility=fac,
                route=route,
                score=score,
                breakdown=breakdown,
                demand=demand,
            )
            for idx, (fac, route, score, breakdown, demand) in enumerate(limited)
        ]

        replan_notice = ""
        if active_place_id and not any(
            item.facility.place_id == active_place_id for item in ranked
        ):
            top = ranked[0]
            replan_notice = (
                f"Selected facility '{active_place_id}' became unavailable. "
                f"Automatically promoted {top.facility.name} (score {top.score:.2f})."
            )

        return {
            "best": ranked[0],
            "alternatives": ranked[1:],
            "ranked": ranked,
            "replan_notice": replan_notice,
            "weights": w,
            "used_fallback_model": self.predictor.using_fallback,
        }
