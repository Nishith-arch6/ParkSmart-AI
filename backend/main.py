"""FastAPI REST API server wrapping ParkSmart AI agent, ML model, and SQLAlchemy."""

from __future__ import annotations

import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd
from dotenv import load_dotenv
from fastapi import FastAPI, Header, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from backend.auth_service import (
    AuthService,
    AuthValidationError,
    DuplicateEmailError,
    InvalidCredentialsError,
    is_admin_role,
)
from backend.bengaluru_geo import list_zones_payload
from backend.discovery_recommender import DiscoveryRecommendationService
from backend.orm import SQLAlchemyStore
from backend.places_discovery import (
    AVAILABILITY_FULL,
    AVAILABILITY_RECENTLY_UPDATED,
    AVAILABILITY_UNKNOWN,
    AVAILABILITY_VERIFIED_LIVE,
    DiscoveredFacility,
    ParkingDiscoveryEngine,
)
from backend.reservation_service import (
    AuthenticationError,
    AuthorizationError,
    ReservationService,
    SlotConflictError,
)
from backend.routes_service import RoutesService
from backend.schemas import (
    AdminLoginRequest,
    AdminLoginResponse,
    AdminRoleUpdateRequest,
    AdminSlotCreateRequest,
    AdminSlotUpdateRequest,
    AdminTariffUpdateRequest,
    AnalyticsResponse,
    AuthTokenResponse,
    AuthUserSchema,
    BengaluruDiscoverRequest,
    BengaluruDiscoverResponse,
    BengaluruRecommendRequest,
    BengaluruRecommendResponse,
    BookingResponse,
    DemandForecastSchema,
    DiscoveredFacilitySchema,
    DrivingRouteRequest,
    DrivingRouteResponse,
    FacilityAvailabilityUpdateRequest,
    FacilityOnboardRequest,
    FeedbackRequest,
    FeedbackResponse,
    ForgotPasswordRequest,
    HistoryEntrySchema,
    HistoryResponse,
    LoginRequest,
    LotCreateRequest,
    LotUpdateRequest,
    ManagedFacilitySlotsResponse,
    ParkingLotSchema,
    ProfileUpdateRequest,
    RankedDiscoveredSchema,
    RecommendationRequest,
    RecommendationResponse,
    RegisterRequest,
    ReservationCreateRequest,
    RouteEstimateSchema,
    ScoreBreakdownSchema,
    ScoredLotSchema,
    SlotActionRequest,
    VehicleSlotSchema,
)
from backend.ws_manager import ParkingWebSocketManager
from modules.agent import WEIGHT_PRESETS, ParkingAgent
from modules.config import DEFAULT_CONFIG_PATH
from modules.database import ParkingLot, VehicleSlotBreakdown
from modules.prediction import DemandPrediction
from modules.recommendation import ScoredLot

load_dotenv()

SIMULATED_DATA_NOTICE = (
    "Simulated dataset active: parking slots and historical occupancy are synthetic "
    "demonstration data, not live street sensor feeds."
)


class AppState:
    """Container holding the live ParkingAgent, SQLAlchemyStore, and discovery services."""

    def __init__(self, config_path: str | Path = DEFAULT_CONFIG_PATH, lazy: bool = False) -> None:
        self.config_path = Path(config_path)
        self._agent: ParkingAgent | None = None
        self._store: SQLAlchemyStore | None = None
        self._discovery: ParkingDiscoveryEngine | None = None
        self._routes: RoutesService | None = None
        self._disc_recommender: DiscoveryRecommendationService | None = None
        self._reservations: ReservationService | None = None
        self._auth: AuthService | None = None
        self.ws_manager = ParkingWebSocketManager()
        if not lazy:
            self.reset_from_config(self.config_path)

    @property
    def agent(self) -> ParkingAgent:
        """Lazily initialize and return the live ParkingAgent."""
        if self._agent is None:
            self.reset_from_config(self.config_path)
        assert self._agent is not None
        return self._agent

    @property
    def store(self) -> SQLAlchemyStore:
        """Lazily initialize and return the SQLAlchemyStore."""
        if self._store is None:
            self.reset_from_config(self.config_path)
        assert self._store is not None
        return self._store

    @property
    def discovery(self) -> ParkingDiscoveryEngine:
        """Lazily initialize and return the Bengaluru ParkingDiscoveryEngine."""
        if self._discovery is None:
            self._discovery = ParkingDiscoveryEngine(self.agent.db)
        return self._discovery

    @property
    def routes(self) -> RoutesService:
        """Lazily initialize and return the RoutesService."""
        if self._routes is None:
            self._routes = RoutesService()
        return self._routes

    @property
    def disc_recommender(self) -> DiscoveryRecommendationService:
        """Lazily initialize and return DiscoveryRecommendationService."""
        if self._disc_recommender is None:
            self._disc_recommender = DiscoveryRecommendationService(
                self.agent.predictor, self.routes
            )
        return self._disc_recommender

    @property
    def reservations(self) -> ReservationService:
        """Lazily initialize and return the ReservationService."""
        if self._reservations is None:
            self._reservations = ReservationService(self.store, self.agent.availability)
        return self._reservations

    @property
    def auth(self) -> AuthService:
        """Lazily initialize and return the AuthService."""
        if self._auth is None:
            self._auth = AuthService(self.store)
        return self._auth

    def reset_from_config(self, config_path: str | Path) -> None:
        """Re-initialize agent and SQLAlchemy store (used in testing and startup)."""
        self.config_path = Path(config_path)
        self._agent = ParkingAgent.from_config(self.config_path)
        self._store = SQLAlchemyStore(self._agent.config.database.path)
        self._discovery = ParkingDiscoveryEngine(self._agent.db)
        self._routes = RoutesService()
        self._disc_recommender = DiscoveryRecommendationService(self._agent.predictor, self._routes)
        self._reservations = ReservationService(self._store, self._agent.availability)
        self._auth = AuthService(self._store)


state = AppState(lazy=True)


def _serialize_demand(demand: DemandPrediction) -> DemandForecastSchema:
    return DemandForecastSchema(
        level=demand.level,
        probabilities=demand.probabilities,
        demand_risk=demand.demand_risk,
        used_fallback=demand.used_fallback,
    )


def _serialize_lot(
    lot: ParkingLot,
    vslots: list[VehicleSlotBreakdown] | None = None,
    demand: DemandPrediction | None = None,
) -> ParkingLotSchema:
    return ParkingLotSchema(
        lot_id=lot.lot_id,
        name=lot.name,
        area=lot.area,
        latitude=lot.latitude,
        longitude=lot.longitude,
        total_slots=lot.total_slots,
        occupied_slots=lot.occupied_slots,
        available_slots=lot.available_slots,
        occupancy_rate=round(lot.occupancy_rate, 4),
        price_per_hour=lot.price_per_hour,
        distance_m=lot.distance_m,
        vehicle_types=list(lot.vehicle_types),
        dedicated_bays=list(lot.dedicated_bays),
        is_open=lot.is_open,
        vehicle_slots=[
            VehicleSlotSchema(
                vehicle_type=v.vehicle_type,
                total_slots=v.total_slots,
                occupied_slots=v.occupied_slots,
                available_slots=v.available_slots,
            )
            for v in (vslots or [])
        ],
        demand=_serialize_demand(demand) if demand is not None else None,
    )


def _serialize_scored_lot(
    item: ScoredLot, vslots_map: dict[int, dict[str, VehicleSlotBreakdown]]
) -> ScoredLotSchema:
    lot_vslots = list(vslots_map.get(item.lot.lot_id, {}).values())
    return ScoredLotSchema(
        rank=item.rank,
        lot=_serialize_lot(item.lot, vslots=lot_vslots, demand=item.demand),
        available_for_vehicle=item.available_for_vehicle,
        score=item.score,
        breakdown=ScoreBreakdownSchema(
            distance=item.breakdown.distance,
            price=item.breakdown.price,
            availability=item.breakdown.availability,
            vehicle_match=item.breakdown.vehicle_match,
            demand_risk=item.breakdown.demand_risk,
            feedback_bonus=item.breakdown.feedback_bonus,
            explanation=item.breakdown.explanation_line(item.score),
        ),
        demand=_serialize_demand(item.demand),
    )


def _resolve_target_time(
    simulated_hour: int | None, simulated_weekend: bool | None
) -> datetime | None:
    if simulated_hour is None and simulated_weekend is None:
        return None
    now = datetime.now()
    hour = now.hour if simulated_hour is None else simulated_hour
    if simulated_weekend is None:
        return now.replace(hour=hour, minute=0, second=0, microsecond=0)
    # Use deterministic weekday (Wed 2026-06-03) or weekend (Sat 2026-06-06)
    day = 6 if simulated_weekend else 3
    return datetime(2026, 6, day, hour, 0, 0)


def _apply_overrides(facilities: list[DiscoveredFacility]) -> list[DiscoveredFacility]:
    overrides = state.store.get_facility_overrides_map()
    managed_map = {str(m["place_id"]): m for m in state.reservations.list_managed_facilities()}
    merged: list[DiscoveredFacility] = []
    for fac in facilities:
        managed = managed_map.get(fac.place_id)
        ov = overrides.get(fac.place_id)
        is_managed = bool(managed and managed.get("is_managed"))
        reserved_cnt = int((managed or {}).get("slot_summary", {}).get("reserved", 0))
        avail_from_managed = (
            int((managed or {}).get("slot_summary", {}).get("available", 0)) if is_managed else None
        )
        total_from_managed = (
            int((managed or {}).get("slot_summary", {}).get("total", 0)) if is_managed else None
        )

        if ov is None:
            merged.append(
                DiscoveredFacility(
                    place_id=fac.place_id,
                    name=fac.name,
                    address=fac.address,
                    latitude=fac.latitude,
                    longitude=fac.longitude,
                    facility_type=fac.facility_type,
                    vehicle_types=fac.vehicle_types,
                    dedicated_bays=fac.dedicated_bays,
                    price_per_hour=fac.price_per_hour,
                    price_verified=fac.price_verified,
                    available_slots=(avail_from_managed if is_managed else fac.available_slots),
                    total_slots=total_from_managed if is_managed else fac.total_slots,
                    availability_status=(
                        AVAILABILITY_FULL
                        if (is_managed and avail_from_managed == 0)
                        else fac.availability_status
                    ),
                    last_updated=fac.last_updated,
                    source=fac.source,
                    is_open=fac.is_open,
                    locality=fac.locality,
                    zone=fac.zone,
                    straight_distance_m=fac.straight_distance_m,
                    rating=fac.rating,
                    user_rating_count=fac.user_rating_count,
                    linked_lot_id=fac.linked_lot_id,
                    noise_level=fac.noise_level,
                    quiet_score=fac.quiet_score,
                    safety_note=fac.safety_note,
                    is_managed=is_managed,
                    reserved_slots=reserved_cnt,
                )
            )
            continue
        status = str(ov["availability_status"])
        price = ov["price_per_hour"] if ov["price_per_hour"] is not None else fac.price_per_hour
        merged.append(
            DiscoveredFacility(
                place_id=fac.place_id,
                name=fac.name,
                address=fac.address,
                latitude=fac.latitude,
                longitude=fac.longitude,
                facility_type=fac.facility_type,
                vehicle_types=fac.vehicle_types,
                dedicated_bays=fac.dedicated_bays,
                price_per_hour=float(price) if price is not None else None,
                price_verified=ov["price_per_hour"] is not None or fac.price_verified,
                available_slots=ov["available_slots"],
                total_slots=ov["total_slots"] if ov["total_slots"] is not None else fac.total_slots,
                availability_status=status,
                last_updated=str(ov["updated_at"]),
                source=fac.source,
                is_open=status != AVAILABILITY_FULL,
                locality=fac.locality,
                zone=fac.zone,
                straight_distance_m=fac.straight_distance_m,
                rating=fac.rating,
                user_rating_count=fac.user_rating_count,
                linked_lot_id=fac.linked_lot_id,
                noise_level=fac.noise_level,
                quiet_score=fac.quiet_score,
                safety_note=fac.safety_note,
                is_managed=is_managed,
                reserved_slots=reserved_cnt,
            )
        )
    return merged


def _serialize_discovered(
    fac: DiscoveredFacility,
    *,
    route: Any | None = None,
    demand: DemandPrediction | None = None,
) -> DiscoveredFacilitySchema:
    return DiscoveredFacilitySchema(
        place_id=fac.place_id,
        name=fac.name,
        address=fac.address,
        latitude=fac.latitude,
        longitude=fac.longitude,
        facility_type=fac.facility_type,
        vehicle_types=fac.vehicle_types,
        dedicated_bays=fac.dedicated_bays,
        price_per_hour=fac.price_per_hour,
        price_verified=fac.price_verified,
        available_slots=fac.available_slots,
        total_slots=fac.total_slots,
        availability_status=fac.availability_status,
        last_updated=fac.last_updated,
        source=fac.source,
        is_open=fac.is_open,
        locality=fac.locality,
        zone=fac.zone,
        straight_distance_m=fac.straight_distance_m,
        rating=fac.rating,
        user_rating_count=fac.user_rating_count,
        linked_lot_id=fac.linked_lot_id,
        noise_level=fac.noise_level,
        quiet_score=fac.quiet_score,
        safety_note=fac.safety_note,
        is_managed=fac.is_managed,
        reserved_slots=fac.reserved_slots,
        route=(
            RouteEstimateSchema(
                distance_m=route.distance_m,
                duration_seconds=route.duration_seconds,
                eta_minutes=route.eta_minutes,
                traffic_aware=route.traffic_aware,
                source=route.source,
            )
            if route is not None
            else None
        ),
        demand=_serialize_demand(demand) if demand is not None else None,
    )


def create_app(config_path: str | Path | None = None) -> FastAPI:
    """Build and configure the FastAPI application."""
    if config_path is not None:
        state.reset_from_config(config_path)

    api = FastAPI(
        title="ParkSmart AI API",
        version="2.0.0",
        description="REST API for the ParkSmart AI intelligent parking agent.",
    )

    api.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @api.get("/api/health")
    def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "model_loaded": not state.agent.predictor.using_fallback,
            "using_fallback_model": state.agent.predictor.using_fallback,
            "lots_count": state.agent.db.count_lots(),
            "google_places_configured": bool(os.getenv("GOOGLE_MAPS_API_KEY", "").strip()),
            "simulated_data_notice": SIMULATED_DATA_NOTICE,
        }

    @api.get("/api/bengaluru/zones")
    def get_bengaluru_zones() -> dict[str, Any]:
        return {
            "city": "Bengaluru",
            "center": {"latitude": 12.9716, "longitude": 77.5946},
            "google_places_configured": bool(os.getenv("GOOGLE_MAPS_API_KEY", "").strip()),
            "zones": list_zones_payload(),
        }

    @api.post("/api/bengaluru/discover", response_model=BengaluruDiscoverResponse)
    def discover_bengaluru_parking(
        payload: BengaluruDiscoverRequest,
    ) -> BengaluruDiscoverResponse:
        bounds_tuple = (
            (
                payload.bounds.sw_lat,
                payload.bounds.sw_lon,
                payload.bounds.ne_lat,
                payload.bounds.ne_lon,
            )
            if payload.bounds is not None
            else None
        )
        raw_res = state.discovery.discover(
            latitude=payload.latitude,
            longitude=payload.longitude,
            locality_id=payload.locality_id,
            query=payload.query,
            radius_m=payload.radius_m,
            bounds=bounds_tuple,
            page=payload.page,
            page_size=payload.page_size,
        )
        facilities: list[DiscoveredFacility] = _apply_overrides(raw_res["facilities"])

        if payload.vehicle_type:
            vt = payload.vehicle_type.strip().lower()
            facilities = [f for f in facilities if vt in f.vehicle_types]
        if payload.facility_type and payload.facility_type != "All Types":
            facilities = [f for f in facilities if f.facility_type == payload.facility_type]
        if payload.prefer_quiet_roads:
            facilities.sort(key=lambda f: (-f.quiet_score, f.straight_distance_m))

        origin_lat = (
            payload.user_latitude
            if payload.user_latitude is not None
            else raw_res["center"]["latitude"]
        )
        origin_lon = (
            payload.user_longitude
            if payload.user_longitude is not None
            else raw_res["center"]["longitude"]
        )
        target_time = _resolve_target_time(payload.simulated_hour, payload.simulated_weekend)

        serialized: list[DiscoveredFacilitySchema] = []
        for idx, fac in enumerate(facilities):
            route = state.routes.estimate_route(
                origin_lat,
                origin_lon,
                fac.latitude,
                fac.longitude,
                allow_remote=idx < 8,
                target_time=target_time,
            )
            est_cap = fac.total_slots or 80
            est_occ = (
                max(0, est_cap - fac.available_slots)
                if fac.available_slots is not None
                else int(round(est_cap * 0.5))
            )
            demand = state.agent.predictor.predict(
                ParkingLot(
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
                ),
                target_time=target_time,
            )
            serialized.append(_serialize_discovered(fac, route=route, demand=demand))

        return BengaluruDiscoverResponse(
            center=raw_res["center"],
            locality=raw_res["locality"],
            zone=raw_res["zone"],
            radius_m=raw_res["radius_m"],
            grid_cells_searched=raw_res["grid_cells_searched"],
            cache_hit=raw_res["cache_hit"],
            provider=raw_res["provider"],
            quota_used_today=raw_res["quota_used_today"],
            quota_daily_limit=raw_res["quota_daily_limit"],
            total_discovered=raw_res["total_discovered"],
            page=raw_res["page"],
            page_size=raw_res["page_size"],
            has_more=raw_res["has_more"],
            warnings=raw_res["warnings"],
            facilities=serialized,
        )

    @api.post("/api/bengaluru/recommend", response_model=BengaluruRecommendResponse)
    def recommend_bengaluru_parking(
        payload: BengaluruRecommendRequest,
    ) -> BengaluruRecommendResponse:
        raw_res = state.discovery.discover(
            latitude=payload.latitude,
            longitude=payload.longitude,
            locality_id=payload.locality_id,
            query=payload.query,
            radius_m=payload.radius_m,
            page=1,
            page_size=40,
        )
        facilities: list[DiscoveredFacility] = _apply_overrides(raw_res["facilities"])
        origin_lat = (
            payload.user_latitude
            if payload.user_latitude is not None
            else raw_res["center"]["latitude"]
        )
        origin_lon = (
            payload.user_longitude
            if payload.user_longitude is not None
            else raw_res["center"]["longitude"]
        )
        target_time = _resolve_target_time(payload.simulated_hour, payload.simulated_weekend)

        try:
            rec_out = state.disc_recommender.recommend_for_facilities(
                facilities,
                origin_lat=origin_lat,
                origin_lon=origin_lon,
                vehicle_type=payload.vehicle_type,
                weights=payload.weights or state.agent.config.scoring.weights,
                max_distance_m=payload.max_distance,
                max_price_per_hour=payload.max_price,
                top_k=payload.top_k,
                active_place_id=payload.active_place_id,
                target_time=target_time,
                facility_type_filter=payload.facility_type,
                prefer_quiet_roads=payload.prefer_quiet_roads,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        def _pack(item: Any) -> RankedDiscoveredSchema:
            return RankedDiscoveredSchema(
                rank=item.rank,
                facility=_serialize_discovered(item.facility, route=item.route, demand=item.demand),
                route=RouteEstimateSchema(
                    distance_m=item.route.distance_m,
                    duration_seconds=item.route.duration_seconds,
                    eta_minutes=item.route.eta_minutes,
                    traffic_aware=item.route.traffic_aware,
                    source=item.route.source,
                ),
                score=item.score,
                breakdown=ScoreBreakdownSchema(
                    distance=item.breakdown.distance,
                    price=item.breakdown.price,
                    availability=item.breakdown.availability,
                    vehicle_match=item.breakdown.vehicle_match,
                    demand_risk=item.breakdown.demand_risk,
                    feedback_bonus=item.breakdown.feedback_bonus,
                    explanation=item.breakdown.explanation_line(item.score),
                ),
                demand=_serialize_demand(item.demand),
            )

        ranked_packed = [_pack(r) for r in rec_out["ranked"]]
        if ranked_packed:
            state.ws_manager.broadcast_sync(
                "bengaluru_recommendation",
                {
                    "locality": raw_res["locality"],
                    "vehicle_type": payload.vehicle_type,
                    "top_pick": ranked_packed[0].facility.name,
                    "score": ranked_packed[0].score,
                    "total_candidates": len(ranked_packed),
                },
            )
        return BengaluruRecommendResponse(
            best=ranked_packed[0] if ranked_packed else None,
            alternatives=ranked_packed[1:] if len(ranked_packed) > 1 else [],
            ranked=ranked_packed,
            replan_notice=rec_out["replan_notice"],
            weights=rec_out["weights"],
            used_fallback_model=rec_out["used_fallback_model"],
            discovery_meta={
                "center": raw_res["center"],
                "locality": raw_res["locality"],
                "zone": raw_res["zone"],
                "provider": raw_res["provider"],
                "grid_cells_searched": raw_res["grid_cells_searched"],
                "total_discovered": raw_res["total_discovered"],
                "warnings": raw_res["warnings"],
            },
        )

    @api.post("/api/bengaluru/availability")
    def update_discovered_availability(
        payload: FacilityAvailabilityUpdateRequest,
    ) -> dict[str, Any]:
        allowed_statuses = {
            AVAILABILITY_VERIFIED_LIVE,
            AVAILABILITY_RECENTLY_UPDATED,
            AVAILABILITY_UNKNOWN,
            AVAILABILITY_FULL,
        }
        status = payload.availability_status.strip().upper()
        if status not in allowed_statuses:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid availability_status '{payload.availability_status}'. "
                f"Expected one of: {', '.join(sorted(allowed_statuses))}",
            )
        if (
            payload.available_slots is not None
            and payload.total_slots is not None
            and payload.available_slots > payload.total_slots
        ):
            raise HTTPException(
                status_code=400, detail="available_slots cannot exceed total_slots."
            )

        # Also sync SQLite PARKING_LOT if this is a managed sqlite_lot:<id>
        if payload.place_id.startswith("sqlite_lot:"):
            lot_id = int(payload.place_id.split(":", 1)[1])
            lot = state.agent.availability.get_lot(lot_id)
            if lot is not None:
                if status == AVAILABILITY_FULL:
                    state.agent.availability.update_occupancy(lot_id, lot.total_slots)
                elif payload.available_slots is not None:
                    new_occ = max(
                        0, min(lot.total_slots, lot.total_slots - payload.available_slots)
                    )
                    state.agent.availability.update_occupancy(lot_id, new_occ)

        now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")
        record = state.store.upsert_facility_override(
            place_id=payload.place_id,
            availability_status=status,
            available_slots=0 if status == AVAILABILITY_FULL else payload.available_slots,
            total_slots=payload.total_slots,
            price_per_hour=payload.price_per_hour,
            updated_at=now_iso,
        )
        state.ws_manager.broadcast_sync(
            "facility_availability_updated",
            {
                "place_id": payload.place_id,
                "availability_status": status,
                "available_slots": record["available_slots"],
            },
        )
        return {"updated": True, **record}

    @api.post("/api/bengaluru/route", response_model=DrivingRouteResponse)
    def compute_driving_route(payload: DrivingRouteRequest) -> DrivingRouteResponse:
        route = state.routes.get_route_with_geometry(
            payload.origin_lat,
            payload.origin_lon,
            payload.dest_lat,
            payload.dest_lon,
        )
        return DrivingRouteResponse(
            place_id=payload.place_id,
            origin_label=payload.origin_label or "Starting Point",
            origin={"latitude": payload.origin_lat, "longitude": payload.origin_lon},
            destination={"latitude": payload.dest_lat, "longitude": payload.dest_lon},
            distance_m=route.distance_m,
            duration_seconds=route.duration_seconds,
            eta_minutes=route.eta_minutes,
            traffic_aware=route.traffic_aware,
            source=route.source,
            polyline=route.polyline,
        )

    def _extract_bearer(authorization: str | None) -> str | None:
        if not authorization:
            return None
        parts = authorization.strip().split(" ", 1)
        if len(parts) == 2 and parts[0].lower() == "bearer":
            return parts[1].strip()
        return authorization.strip()

    def _require_auth_user(authorization: str | None) -> dict[str, Any]:
        token = _extract_bearer(authorization)
        if not token:
            raise HTTPException(
                status_code=401,
                detail="Authentication required. Please log in to continue.",
            )
        user = state.auth.verify_jwt(token)
        if user is None:
            raise HTTPException(
                status_code=401,
                detail="Session expired or invalid. Please log in again.",
            )
        return user

    def _require_admin(
        user_id: int | None,
        role_header: str | None,
        admin_token: str | None = None,
        authorization: str | None = None,
    ) -> dict[str, Any]:
        bearer = _extract_bearer(authorization)
        if bearer:
            user_info = state.auth.verify_jwt(bearer)
            if user_info is None:
                raise HTTPException(
                    status_code=401,
                    detail="Session expired or invalid. Please log in again.",
                )
            if not is_admin_role(str(user_info.get("role"))):
                raise HTTPException(
                    status_code=403,
                    detail="Administrator role required for this action.",
                )
            return user_info
        if admin_token:
            verified = state.reservations.verify_admin_token(admin_token)
            if verified is None:
                raise HTTPException(
                    status_code=401,
                    detail="Administrator session expired or invalid. Please sign in again.",
                )
            return verified
        if user_id is not None:
            user = state.reservations.get_user(user_id)
            if user is not None and is_admin_role(user.role):
                return {
                    "user_id": user.user_id,
                    "username": user.username,
                    "full_name": user.full_name,
                    "email": user.email,
                    "role": "ADMIN",
                }
        if role_header and is_admin_role(role_header):
            return {
                "user_id": user_id or 0,
                "username": "admin_ops",
                "full_name": "Operations Admin",
                "email": "admin@parksmart.ai",
                "role": "ADMIN",
            }
        raise HTTPException(status_code=403, detail="Administrator role required for this action.")

    @api.post("/api/auth/register", response_model=AuthTokenResponse, status_code=201)
    def register_user(payload: RegisterRequest) -> AuthTokenResponse:
        try:
            session = state.auth.register_user(
                full_name=payload.full_name,
                email=payload.email,
                phone=payload.phone,
                password=payload.password,
                confirm_password=payload.confirm_password,
            )
        except DuplicateEmailError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except AuthValidationError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        state.ws_manager.broadcast_sync(
            "user_registered",
            {"user_id": session["user"]["id"], "full_name": session["user"]["full_name"]},
        )
        return AuthTokenResponse(**session)

    @api.post("/api/auth/login", response_model=AuthTokenResponse)
    def login_user(payload: LoginRequest) -> AuthTokenResponse:
        try:
            session = state.auth.login_user(
                email=payload.email,
                password=payload.password,
                remember_me=payload.remember_me,
            )
        except InvalidCredentialsError as exc:
            raise HTTPException(status_code=401, detail=str(exc)) from exc
        state.ws_manager.broadcast_sync(
            "user_logged_in",
            {
                "user_id": session["user"]["id"],
                "full_name": session["user"]["full_name"],
                "role": session["user"]["role"],
            },
        )
        return AuthTokenResponse(**session)

    @api.post("/api/auth/logout")
    def logout_user(authorization: str | None = Header(default=None)) -> dict[str, Any]:
        token = _extract_bearer(authorization)
        state.auth.logout_token(token)
        return {"logged_out": True}

    @api.post("/api/auth/forgot-password")
    def forgot_password(payload: ForgotPasswordRequest) -> dict[str, str]:
        try:
            return state.auth.request_password_reset(payload.email)
        except AuthValidationError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @api.get("/api/auth/me", response_model=AuthUserSchema)
    def get_current_user(authorization: str | None = Header(default=None)) -> AuthUserSchema:
        user = _require_auth_user(authorization)
        return AuthUserSchema(**user)

    @api.get("/api/users/profile", response_model=AuthUserSchema)
    def get_user_profile(authorization: str | None = Header(default=None)) -> AuthUserSchema:
        user = _require_auth_user(authorization)
        return AuthUserSchema(**state.auth.get_profile(int(user["user_id"])))

    @api.put("/api/users/profile", response_model=AuthUserSchema)
    def update_user_profile(
        payload: ProfileUpdateRequest,
        authorization: str | None = Header(default=None),
    ) -> AuthUserSchema:
        user = _require_auth_user(authorization)
        try:
            updated = state.auth.update_profile(
                user_id=int(user["user_id"]),
                full_name=payload.full_name,
                phone=payload.phone,
                current_password=payload.current_password,
                new_password=payload.new_password,
            )
        except InvalidCredentialsError as exc:
            raise HTTPException(status_code=401, detail=str(exc)) from exc
        except AuthValidationError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return AuthUserSchema(**updated)

    @api.post("/api/auth/admin/login", response_model=AdminLoginResponse)
    def admin_login(payload: AdminLoginRequest) -> AdminLoginResponse:
        try:
            session = state.reservations.authenticate_admin(payload.username, payload.password)
        except AuthenticationError as exc:
            raise HTTPException(status_code=401, detail=str(exc)) from exc
        state.ws_manager.broadcast_sync(
            "admin_signed_in",
            {"username": session["user"]["username"], "full_name": session["user"]["full_name"]},
        )
        return AdminLoginResponse(**session)

    @api.get("/api/auth/admin/session")
    def verify_admin_session(
        x_admin_token: str | None = Header(default=None),
    ) -> dict[str, Any]:
        verified = state.reservations.verify_admin_token(x_admin_token)
        if verified is None:
            raise HTTPException(status_code=401, detail="Not signed in as administrator.")
        return {"authenticated": True, "user": verified}

    @api.get("/api/users")
    def list_users() -> dict[str, Any]:
        return {"users": state.reservations.list_users()}

    @api.get("/api/facilities/managed")
    def list_managed_facilities() -> dict[str, Any]:
        return {"facilities": state.reservations.list_managed_facilities()}

    @api.get("/api/facilities/slots", response_model=ManagedFacilitySlotsResponse)
    def get_facility_slots(
        place_id: str | None = Query(default=None),
        facility_id: int | None = Query(default=None),
        entry_time: str | None = Query(default=None),
        exit_time: str | None = Query(default=None),
    ) -> ManagedFacilitySlotsResponse:
        if place_id is None and facility_id is None:
            raise HTTPException(status_code=400, detail="Provide either place_id or facility_id.")
        res = state.reservations.get_facility_slots(
            place_id=place_id,
            facility_id=facility_id,
            entry_time=entry_time,
            exit_time=exit_time,
        )
        if res is None:
            raise HTTPException(
                status_code=404,
                detail="Individual slot inventory is only available for managed/connected facilities.",
            )
        return ManagedFacilitySlotsResponse(**res)

    @api.post("/api/facilities/onboard", response_model=ManagedFacilitySlotsResponse)
    def onboard_discovered_facility(
        payload: FacilityOnboardRequest,
    ) -> ManagedFacilitySlotsResponse:
        res = state.reservations.onboard_discovered_facility(
            place_id=payload.place_id,
            name=payload.name,
            address=payload.address,
            area=payload.area,
            latitude=payload.latitude,
            longitude=payload.longitude,
            facility_type=payload.facility_type,
            price_per_hour=payload.price_per_hour,
            entry_time=payload.entry_time,
            exit_time=payload.exit_time,
        )
        return ManagedFacilitySlotsResponse(**res)

    @api.get("/api/bookings/my-bookings")
    def get_jwt_my_bookings(authorization: str | None = Header(default=None)) -> dict[str, Any]:
        user = _require_auth_user(authorization)
        return {"bookings": state.reservations.list_user_bookings(int(user["user_id"]))}

    @api.post("/api/bookings", response_model=BookingResponse, status_code=201)
    async def create_jwt_booking(
        payload: ReservationCreateRequest,
        authorization: str | None = Header(default=None),
    ) -> BookingResponse:
        user = _require_auth_user(authorization)
        try:
            booking = state.reservations.create_reservation(
                slot_id=payload.slot_id,
                user_id=int(user["user_id"]),
                vehicle_type=payload.vehicle_type,
                vehicle_number=payload.vehicle_number,
                entry_time=payload.entry_time,
                exit_time=payload.exit_time,
            )
        except SlotConflictError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        await state.ws_manager.broadcast(
            "reservation_confirmed",
            {
                "booking_id": booking["booking_id"],
                "facility_id": booking["facility_id"],
                "place_id": booking["place_id"],
                "slot_id": booking["slot_id"],
                "slot_number": booking["slot_number"],
                "slot_status": booking["slot_status"],
            },
        )
        return BookingResponse(**booking)

    @api.get("/api/bookings/{booking_id}", response_model=BookingResponse)
    def get_jwt_booking(
        booking_id: str,
        authorization: str | None = Header(default=None),
    ) -> BookingResponse:
        user = _require_auth_user(authorization)
        booking = state.reservations.get_booking(booking_id)
        if booking is None:
            raise HTTPException(status_code=404, detail=f"Booking '{booking_id}' not found.")
        if not is_admin_role(str(user.get("role"))) and int(booking["user_id"]) != int(
            user["user_id"]
        ):
            raise HTTPException(status_code=403, detail="You can only view your own bookings.")
        return BookingResponse(**booking)

    @api.post("/api/bookings/{booking_id}/cancel", response_model=BookingResponse)
    async def cancel_jwt_booking(
        booking_id: str,
        authorization: str | None = Header(default=None),
    ) -> BookingResponse:
        user = _require_auth_user(authorization)
        try:
            cancelled = state.reservations.cancel_reservation(
                booking_id=booking_id,
                actor_user_id=int(user["user_id"]),
                actor_role=str(user["role"]),
            )
        except AuthorizationError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except ValueError as exc:
            status = 404 if "not found" in str(exc).lower() else 400
            raise HTTPException(status_code=status, detail=str(exc)) from exc

        await state.ws_manager.broadcast(
            "reservation_cancelled",
            {
                "booking_id": cancelled["booking_id"],
                "facility_id": cancelled["facility_id"],
                "place_id": cancelled["place_id"],
                "slot_id": cancelled["slot_id"],
                "slot_status": cancelled["slot_status"],
            },
        )
        return BookingResponse(**cancelled)

    @api.post("/api/reservations", response_model=BookingResponse, status_code=201)
    async def create_reservation(
        payload: ReservationCreateRequest,
        x_user_id: int = Header(default=1),
        authorization: str | None = Header(default=None),
    ) -> BookingResponse:
        bearer = _extract_bearer(authorization)
        effective_uid = x_user_id
        if bearer:
            auth_user = _require_auth_user(authorization)
            effective_uid = int(auth_user["user_id"])
        try:
            booking = state.reservations.create_reservation(
                slot_id=payload.slot_id,
                user_id=effective_uid,
                vehicle_type=payload.vehicle_type,
                vehicle_number=payload.vehicle_number,
                entry_time=payload.entry_time,
                exit_time=payload.exit_time,
            )
        except SlotConflictError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        await state.ws_manager.broadcast(
            "reservation_confirmed",
            {
                "booking_id": booking["booking_id"],
                "facility_id": booking["facility_id"],
                "place_id": booking["place_id"],
                "slot_id": booking["slot_id"],
                "slot_number": booking["slot_number"],
                "slot_status": booking["slot_status"],
            },
        )
        return BookingResponse(**booking)

    @api.get("/api/reservations/my")
    def get_my_bookings(
        x_user_id: int = Header(default=1),
        authorization: str | None = Header(default=None),
    ) -> dict[str, Any]:
        bearer = _extract_bearer(authorization)
        effective_uid = x_user_id
        if bearer:
            auth_user = _require_auth_user(authorization)
            effective_uid = int(auth_user["user_id"])
        return {"bookings": state.reservations.list_user_bookings(effective_uid)}

    @api.post("/api/reservations/{booking_id}/cancel", response_model=BookingResponse)
    async def cancel_my_reservation(
        booking_id: str,
        x_user_id: int = Header(default=1),
        x_user_role: str = Header(default="USER"),
        authorization: str | None = Header(default=None),
    ) -> BookingResponse:
        bearer = _extract_bearer(authorization)
        try:
            if bearer:
                auth_user = _require_auth_user(authorization)
                actor_uid = int(auth_user["user_id"])
                eff_role = str(auth_user["role"])
            else:
                user = state.reservations.get_user(x_user_id)
                actor_uid = x_user_id
                eff_role = user.role if user is not None else x_user_role
            cancelled = state.reservations.cancel_reservation(
                booking_id=booking_id,
                actor_user_id=actor_uid,
                actor_role=eff_role,
            )
        except AuthorizationError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except ValueError as exc:
            status = 404 if "not found" in str(exc).lower() else 400
            raise HTTPException(status_code=status, detail=str(exc)) from exc

        await state.ws_manager.broadcast(
            "reservation_cancelled",
            {
                "booking_id": cancelled["booking_id"],
                "facility_id": cancelled["facility_id"],
                "place_id": cancelled["place_id"],
                "slot_id": cancelled["slot_id"],
                "slot_status": cancelled["slot_status"],
            },
        )
        return BookingResponse(**cancelled)

    @api.get("/api/admin/activity")
    def admin_activity_feed(
        limit: int = Query(default=40, ge=5, le=100),
        x_user_id: int | None = Header(default=None),
        x_user_role: str | None = Header(default=None),
        x_admin_token: str | None = Header(default=None),
        authorization: str | None = Header(default=None),
    ) -> dict[str, Any]:
        _require_admin(x_user_id, x_user_role, x_admin_token, authorization)
        feed = state.reservations.get_admin_activity_feed(limit=limit)
        live_events = state.ws_manager.get_recent_events(limit=limit)
        return {
            **feed,
            "live_events": live_events,
            "ws_clients": len(state.ws_manager._connections),
        }

    @api.get("/api/admin/users")
    def admin_list_users(
        x_user_id: int | None = Header(default=None),
        x_user_role: str | None = Header(default=None),
        x_admin_token: str | None = Header(default=None),
        authorization: str | None = Header(default=None),
    ) -> dict[str, Any]:
        _require_admin(x_user_id, x_user_role, x_admin_token, authorization)
        return {"users": state.auth.list_all_users()}

    @api.patch("/api/admin/users/{user_id}/role")
    def admin_update_user_role(
        user_id: int,
        payload: AdminRoleUpdateRequest,
        x_user_id: int | None = Header(default=None),
        x_user_role: str | None = Header(default=None),
        x_admin_token: str | None = Header(default=None),
        authorization: str | None = Header(default=None),
    ) -> dict[str, Any]:
        admin_info = _require_admin(x_user_id, x_user_role, x_admin_token, authorization)
        try:
            updated = state.auth.update_user_role(
                target_user_id=user_id,
                new_role=payload.role,
                actor_user_id=int(admin_info["user_id"]),
            )
        except AuthValidationError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        state.ws_manager.broadcast_sync(
            "user_role_updated",
            {"user_id": updated["id"], "role": updated["role"]},
        )
        return updated

    @api.get("/api/admin/reservations")
    def admin_list_reservations(
        booking_id: str | None = Query(default=None),
        x_user_id: int | None = Header(default=None),
        x_user_role: str | None = Header(default=None),
        x_admin_token: str | None = Header(default=None),
        authorization: str | None = Header(default=None),
    ) -> dict[str, Any]:
        _require_admin(x_user_id, x_user_role, x_admin_token, authorization)
        return {"bookings": state.reservations.list_all_bookings(search_booking_id=booking_id)}

    @api.get("/api/admin/reservations/stats")
    def admin_reservation_stats(
        x_user_id: int | None = Header(default=None),
        x_user_role: str | None = Header(default=None),
        x_admin_token: str | None = Header(default=None),
        authorization: str | None = Header(default=None),
    ) -> dict[str, Any]:
        _require_admin(x_user_id, x_user_role, x_admin_token, authorization)
        return state.reservations.get_reservation_stats()

    @api.post("/api/admin/reservations/{booking_id}/checkin", response_model=BookingResponse)
    async def admin_checkin_booking(
        booking_id: str,
        x_user_id: int | None = Header(default=None),
        x_user_role: str | None = Header(default=None),
        x_admin_token: str | None = Header(default=None),
        authorization: str | None = Header(default=None),
    ) -> BookingResponse:
        _require_admin(x_user_id, x_user_role, x_admin_token, authorization)
        try:
            updated = state.reservations.admin_checkin(booking_id)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        await state.ws_manager.broadcast("reservation_checked_in", updated)
        return BookingResponse(**updated)

    @api.post("/api/admin/reservations/{booking_id}/checkout", response_model=BookingResponse)
    async def admin_checkout_booking(
        booking_id: str,
        x_user_id: int | None = Header(default=None),
        x_user_role: str | None = Header(default=None),
        x_admin_token: str | None = Header(default=None),
        authorization: str | None = Header(default=None),
    ) -> BookingResponse:
        _require_admin(x_user_id, x_user_role, x_admin_token, authorization)
        try:
            updated = state.reservations.admin_checkout(booking_id)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        await state.ws_manager.broadcast("reservation_completed", updated)
        return BookingResponse(**updated)

    @api.post("/api/admin/reservations/{booking_id}/cancel", response_model=BookingResponse)
    async def admin_cancel_booking(
        booking_id: str,
        x_user_id: int | None = Header(default=None),
        x_user_role: str | None = Header(default=None),
        x_admin_token: str | None = Header(default=None),
        authorization: str | None = Header(default=None),
    ) -> BookingResponse:
        admin_info = _require_admin(x_user_id, x_user_role, x_admin_token, authorization)
        try:
            cancelled = state.reservations.cancel_reservation(
                booking_id=booking_id,
                actor_user_id=int(admin_info["user_id"]),
                actor_role="ADMIN",
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        await state.ws_manager.broadcast("reservation_cancelled", cancelled)
        return BookingResponse(**cancelled)

    @api.post("/api/admin/reservations/expire")
    async def admin_run_expiry(
        x_user_id: int | None = Header(default=None),
        x_user_role: str | None = Header(default=None),
        x_admin_token: str | None = Header(default=None),
        authorization: str | None = Header(default=None),
    ) -> dict[str, Any]:
        _require_admin(x_user_id, x_user_role, x_admin_token, authorization)
        expired_ids = state.reservations.expire_stale_bookings()
        if expired_ids:
            await state.ws_manager.broadcast(
                "reservations_expired", {"expired_booking_ids": expired_ids}
            )
        return {"expired_count": len(expired_ids), "expired_booking_ids": expired_ids}

    @api.post("/api/admin/slots", status_code=201)
    async def admin_create_slot(
        payload: AdminSlotCreateRequest,
        x_user_id: int | None = Header(default=None),
        x_user_role: str | None = Header(default=None),
        x_admin_token: str | None = Header(default=None),
        authorization: str | None = Header(default=None),
    ) -> dict[str, Any]:
        _require_admin(x_user_id, x_user_role, x_admin_token, authorization)
        try:
            slot = state.reservations.admin_create_slot(
                facility_id=payload.facility_id,
                slot_number=payload.slot_number,
                vehicle_type=payload.vehicle_type,
                hourly_price=payload.hourly_price,
                status=payload.status,
            )
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        await state.ws_manager.broadcast("slot_updated", slot)
        return slot

    @api.patch("/api/admin/slots/{slot_id}")
    async def admin_update_slot(
        slot_id: int,
        payload: AdminSlotUpdateRequest,
        x_user_id: int | None = Header(default=None),
        x_user_role: str | None = Header(default=None),
        x_admin_token: str | None = Header(default=None),
        authorization: str | None = Header(default=None),
    ) -> dict[str, Any]:
        _require_admin(x_user_id, x_user_role, x_admin_token, authorization)
        try:
            slot = state.reservations.admin_update_slot(
                slot_id,
                status=payload.status,
                hourly_price=payload.hourly_price,
                vehicle_type=payload.vehicle_type,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        await state.ws_manager.broadcast("slot_updated", slot)
        return slot

    @api.put("/api/admin/tariffs")
    async def admin_update_tariff(
        payload: AdminTariffUpdateRequest,
        x_user_id: int | None = Header(default=None),
        x_user_role: str | None = Header(default=None),
        x_admin_token: str | None = Header(default=None),
        authorization: str | None = Header(default=None),
    ) -> dict[str, Any]:
        _require_admin(x_user_id, x_user_role, x_admin_token, authorization)
        try:
            tariff = state.reservations.admin_update_tariff(
                facility_id=payload.facility_id,
                vehicle_type=payload.vehicle_type,
                hourly_rate=payload.hourly_rate,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        await state.ws_manager.broadcast("tariff_updated", tariff)
        return tariff

    @api.websocket("/ws/parking")
    async def websocket_parking_updates(websocket: WebSocket) -> None:
        await state.ws_manager.connect(websocket)
        try:
            while True:
                await websocket.receive_text()
        except WebSocketDisconnect:
            state.ws_manager.disconnect(websocket)
        except Exception:
            state.ws_manager.disconnect(websocket)

    @api.get("/api/areas")
    def get_areas() -> dict[str, list[str]]:
        return {"areas": state.agent.availability.get_areas()}

    @api.get("/api/presets")
    def get_presets() -> dict[str, Any]:
        return {
            "presets": WEIGHT_PRESETS,
            "default_constraints": {
                "max_distance_m": state.agent.config.constraints.max_distance_m,
                "max_price_per_hour": state.agent.config.constraints.max_price_per_hour,
                "top_k": state.agent.config.scoring.top_k,
            },
        }

    @api.get("/api/lots", response_model=list[ParkingLotSchema])
    def list_lots(
        area: str | None = Query(default=None),
        only_open: bool = Query(default=False),
        simulated_hour: int | None = Query(default=None, ge=0, le=23),
        simulated_weekend: bool | None = Query(default=None),
    ) -> list[ParkingLotSchema]:
        lots = state.agent.availability.get_all_lots(area=area, only_open=only_open)
        vslots_map = state.agent.availability.get_all_vehicle_slots_map()
        target_time = _resolve_target_time(simulated_hour, simulated_weekend)

        results: list[ParkingLotSchema] = []
        for lot in lots:
            logs = state.agent.db.get_recent_occupancy_logs(lot.lot_id, limit=12)
            recent_rates = [float(entry["occupancy_rate"]) for entry in logs]
            demand = state.agent.predictor.predict(
                lot, recent_rates=recent_rates, target_time=target_time
            )
            lot_vslots = list(vslots_map.get(lot.lot_id, {}).values())
            results.append(_serialize_lot(lot, vslots=lot_vslots, demand=demand))
        return results

    @api.post("/api/recommendations", response_model=RecommendationResponse)
    def recommend_parking(payload: RecommendationRequest) -> RecommendationResponse:
        target_time = _resolve_target_time(payload.simulated_hour, payload.simulated_weekend)
        try:
            result = state.agent.recommend(
                vehicle_type=payload.vehicle_type,
                area=payload.area,
                max_distance=payload.max_distance,
                max_price=payload.max_price,
                weights=payload.weights,
                top_k=payload.top_k,
                active_lot_id=payload.active_lot_id,
                persist=payload.persist,
                target_time=target_time,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        vslots_map = state.agent.availability.get_all_vehicle_slots_map()
        ranked = [_serialize_scored_lot(item, vslots_map) for item in result.ranked]
        best = ranked[0] if ranked else None
        alternatives = ranked[1:] if len(ranked) > 1 else []
        if payload.persist and best is not None:
            state.ws_manager.broadcast_sync(
                "recommendation_generated",
                {
                    "rec_id": result.rec_id,
                    "area": payload.area,
                    "vehicle_type": payload.vehicle_type,
                    "lot_name": best.lot.name,
                    "score": best.score,
                },
            )
        return RecommendationResponse(
            rec_id=result.rec_id,
            best=best,
            alternatives=alternatives,
            ranked=ranked,
            used_fallback_model=result.used_fallback_model,
            replan_notice=result.replan_notice,
            from_cache=result.from_cache,
            weights=result.weights,
            simulated_data_notice=SIMULATED_DATA_NOTICE,
        )

    @api.post("/api/lots/{lot_id}/occupy", response_model=ParkingLotSchema)
    def occupy_slot(lot_id: int, payload: SlotActionRequest) -> ParkingLotSchema:
        try:
            updated = state.agent.availability.occupy_slot(
                lot_id, payload.vehicle_type, count=payload.count
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        vslots = state.agent.availability.get_vehicle_slots(lot_id)
        demand = state.agent.predictor.predict(updated)
        state.ws_manager.broadcast_sync(
            "lot_occupancy_changed",
            {
                "lot_id": lot_id,
                "lot_name": updated.name,
                "occupied_slots": updated.occupied_slots,
                "total_slots": updated.total_slots,
                "action": "occupy",
            },
        )
        return _serialize_lot(updated, vslots=vslots, demand=demand)

    @api.post("/api/lots/{lot_id}/release", response_model=ParkingLotSchema)
    def release_slot(lot_id: int, payload: SlotActionRequest) -> ParkingLotSchema:
        try:
            updated = state.agent.availability.release_slot(
                lot_id, payload.vehicle_type, count=payload.count
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        vslots = state.agent.availability.get_vehicle_slots(lot_id)
        demand = state.agent.predictor.predict(updated)
        state.ws_manager.broadcast_sync(
            "lot_occupancy_changed",
            {
                "lot_id": lot_id,
                "lot_name": updated.name,
                "occupied_slots": updated.occupied_slots,
                "total_slots": updated.total_slots,
                "action": "release",
            },
        )
        return _serialize_lot(updated, vslots=vslots, demand=demand)

    @api.post("/api/lots/{lot_id}/simulate-full", response_model=ParkingLotSchema)
    def simulate_lot_full(lot_id: int) -> ParkingLotSchema:
        lot = state.agent.availability.get_lot(lot_id)
        if lot is None:
            raise HTTPException(status_code=404, detail=f"Parking lot {lot_id} not found")
        updated = state.agent.availability.update_occupancy(lot_id, lot.total_slots)
        vslots = state.agent.availability.get_vehicle_slots(lot_id)
        demand = state.agent.predictor.predict(updated)
        state.ws_manager.broadcast_sync(
            "lot_occupancy_changed",
            {
                "lot_id": lot_id,
                "lot_name": updated.name,
                "occupied_slots": updated.occupied_slots,
                "total_slots": updated.total_slots,
                "action": "simulate_full",
            },
        )
        return _serialize_lot(updated, vslots=vslots, demand=demand)

    @api.post("/api/lots", response_model=ParkingLotSchema, status_code=201)
    def create_lot(payload: LotCreateRequest) -> ParkingLotSchema:
        try:
            created = state.agent.availability.add_lot(
                name=payload.name,
                area=payload.area,
                latitude=payload.latitude,
                longitude=payload.longitude,
                total_slots=payload.total_slots,
                occupied_slots=payload.occupied_slots,
                price_per_hour=payload.price_per_hour,
                distance_m=payload.distance_m,
                vehicle_types=payload.vehicle_types,
                dedicated_bays=payload.dedicated_bays,
                is_open=payload.is_open,
            )
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        state.reservations.seed_defaults()
        vslots = state.agent.availability.get_vehicle_slots(created.lot_id)
        demand = state.agent.predictor.predict(created)
        state.ws_manager.broadcast_sync(
            "lot_created",
            {"lot_id": created.lot_id, "lot_name": created.name, "area": created.area},
        )
        return _serialize_lot(created, vslots=vslots, demand=demand)

    @api.patch("/api/lots/{lot_id}", response_model=ParkingLotSchema)
    def update_lot(lot_id: int, payload: LotUpdateRequest) -> ParkingLotSchema:
        updates = payload.model_dump(exclude_none=True)
        if not updates:
            existing = state.agent.availability.get_lot(lot_id)
            if existing is None:
                raise HTTPException(status_code=404, detail=f"Parking lot {lot_id} not found")
            return _serialize_lot(existing)
        try:
            updated = state.agent.availability.edit_lot(lot_id, **updates)
        except ValueError as exc:
            status = 404 if "not found" in str(exc).lower() else 400
            raise HTTPException(status_code=status, detail=str(exc)) from exc
        vslots = state.agent.availability.get_vehicle_slots(lot_id)
        demand = state.agent.predictor.predict(updated)
        state.ws_manager.broadcast_sync(
            "lot_updated",
            {
                "lot_id": lot_id,
                "lot_name": updated.name,
                "occupied_slots": updated.occupied_slots,
                "is_open": updated.is_open,
            },
        )
        return _serialize_lot(updated, vslots=vslots, demand=demand)

    @api.delete("/api/lots/{lot_id}")
    def delete_lot(lot_id: int) -> dict[str, Any]:
        deleted = state.agent.availability.remove_lot(lot_id)
        if not deleted:
            raise HTTPException(status_code=404, detail=f"Parking lot {lot_id} not found")
        state.ws_manager.broadcast_sync("lot_deleted", {"lot_id": lot_id})
        return {"deleted": True, "lot_id": lot_id}

    @api.post("/api/feedback", response_model=FeedbackResponse)
    def submit_feedback(payload: FeedbackRequest) -> FeedbackResponse:
        try:
            fb_id = state.agent.submit_feedback(
                rec_id=payload.rec_id,
                rating=payload.rating,
                accepted=payload.accepted,
                comment=payload.comment,
            )
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        state.ws_manager.broadcast_sync(
            "feedback_submitted",
            {"feedback_id": fb_id, "rec_id": payload.rec_id, "rating": payload.rating},
        )
        return FeedbackResponse(
            feedback_id=fb_id,
            rec_id=payload.rec_id,
            message="Feedback saved; agent preference adjustments updated.",
        )

    @api.get("/api/history", response_model=HistoryResponse)
    def get_history(limit: int = Query(default=200, ge=1, le=1000)) -> HistoryResponse:
        df = state.agent.db.get_recommendation_history(limit=limit)
        entries: list[HistoryEntrySchema] = []
        for row in df.to_dict(orient="records"):
            rating_val = row.get("rating")
            acc_val = row.get("accepted")
            entries.append(
                HistoryEntrySchema(
                    rec_id=int(row["rec_id"]),
                    created_at=str(row["created_at"]),
                    vehicle_type=str(row["vehicle_type"]),
                    destination_area=str(row["destination_area"]),
                    lot_name=str(row["lot_name"]),
                    lot_area=str(row["lot_area"]),
                    score=float(row["score"]),
                    predicted_demand=str(row["predicted_demand"]),
                    weights_json=str(row["weights_json"]),
                    rating=int(rating_val) if pd.notna(rating_val) else None,
                    accepted=bool(int(acc_val)) if pd.notna(acc_val) else None,
                    comment=str(row["comment"]) if pd.notna(row.get("comment")) else None,
                )
            )
        summary = state.store.get_system_summary()
        return HistoryResponse(entries=entries, summary=summary)

    @api.get("/api/analytics", response_model=AnalyticsResponse)
    def get_analytics(area: str | None = Query(default=None)) -> AnalyticsResponse:
        system_summary = state.store.get_system_summary()
        lots = state.agent.availability.get_all_lots(area=area)
        lot_ids = {lot.lot_id for lot in lots}

        # Area summary from live SQLite lot state
        area_buckets: dict[str, dict[str, int]] = {}
        for lot in state.agent.availability.get_all_lots():
            bucket = area_buckets.setdefault(
                lot.area, {"lots": 0, "total_slots": 0, "occupied_slots": 0}
            )
            bucket["lots"] += 1
            bucket["total_slots"] += lot.total_slots
            bucket["occupied_slots"] += lot.occupied_slots

        area_summary = [
            {
                "area": area_name,
                "lots": vals["lots"],
                "total_slots": vals["total_slots"],
                "occupied_slots": vals["occupied_slots"],
                "available_slots": max(0, vals["total_slots"] - vals["occupied_slots"]),
                "occupancy_pct": (
                    round(vals["occupied_slots"] / vals["total_slots"] * 100.0, 1)
                    if vals["total_slots"]
                    else 0.0
                ),
            }
            for area_name, vals in sorted(area_buckets.items())
        ]

        hourly_profile: list[dict[str, Any]] = []
        weekday_profile: list[dict[str, Any]] = []
        recent_trend: list[dict[str, Any]] = []

        history_path = state.agent.config.data.history_csv_path
        if history_path.exists():
            hist_df = pd.read_csv(history_path)
            if area and area != "All Areas" and lot_ids:
                hist_df = hist_df[hist_df["lot_id"].isin(lot_ids)]

            if not hist_df.empty:
                hr = (
                    hist_df.groupby("hour", as_index=False)["occupancy_rate"]
                    .mean()
                    .sort_values("hour")
                )
                hourly_profile = [
                    {
                        "hour": f"{int(r['hour']):02d}:00",
                        "occupancy_pct": round(float(r["occupancy_rate"]) * 100.0, 1),
                    }
                    for r in hr.to_dict(orient="records")
                ]

                day_names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
                wd = (
                    hist_df.groupby("day_of_week", as_index=False)["occupancy_rate"]
                    .mean()
                    .sort_values("day_of_week")
                )
                weekday_profile = [
                    {
                        "day": day_names[int(r["day_of_week"])],
                        "occupancy_pct": round(float(r["occupancy_rate"]) * 100.0, 1),
                    }
                    for r in wd.to_dict(orient="records")
                ]

                hist_df["timestamp_dt"] = pd.to_datetime(hist_df["timestamp"])
                latest_ts = hist_df["timestamp_dt"].max()
                last_7d = hist_df[hist_df["timestamp_dt"] >= latest_ts - pd.Timedelta(days=7)]
                trend_df = (
                    last_7d.assign(date_hour=last_7d["timestamp_dt"].dt.strftime("%m-%d %H:00"))
                    .groupby("date_hour", as_index=False)["occupancy_rate"]
                    .mean()
                    .tail(48)
                )
                recent_trend = [
                    {
                        "label": str(r["date_hour"]),
                        "occupancy_pct": round(float(r["occupancy_rate"]) * 100.0, 1),
                    }
                    for r in trend_df.to_dict(orient="records")
                ]

        return AnalyticsResponse(
            system_summary=system_summary,
            hourly_profile=hourly_profile,
            weekday_profile=weekday_profile,
            recent_trend=recent_trend,
            area_summary=area_summary,
            model_metadata=state.agent.predictor.metadata,
            simulated_data_notice=SIMULATED_DATA_NOTICE,
        )

    # Serve built Vite production bundle if present
    frontend_dist = Path(__file__).resolve().parent.parent / "frontend" / "dist"
    if frontend_dist.exists():
        assets_dir = frontend_dist / "assets"
        if assets_dir.exists():
            api.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")
        images_dir = frontend_dist / "images"
        if images_dir.exists():
            api.mount("/images", StaticFiles(directory=str(images_dir)), name="images")

        @api.get("/{full_path:path}")
        def serve_spa(full_path: str) -> FileResponse:
            candidate = frontend_dist / full_path
            if full_path and candidate.is_file():
                return FileResponse(candidate)
            return FileResponse(frontend_dist / "index.html")

    return api


app = create_app()
