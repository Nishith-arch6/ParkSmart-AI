"""Pydantic v2 request and response schemas for the ParkSmart AI REST API."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class VehicleSlotSchema(BaseModel):
    """Per-vehicle-type slot breakdown."""

    vehicle_type: str
    total_slots: int
    occupied_slots: int
    available_slots: int


class DemandForecastSchema(BaseModel):
    """Demand classification and probabilities."""

    level: str
    probabilities: dict[str, float]
    demand_risk: float
    used_fallback: bool


class ParkingLotSchema(BaseModel):
    """Parking lot state including current demand prediction."""

    lot_id: int
    name: str
    area: str
    latitude: float
    longitude: float
    total_slots: int
    occupied_slots: int
    available_slots: int
    occupancy_rate: float
    price_per_hour: float
    distance_m: float
    vehicle_types: list[str]
    dedicated_bays: list[str]
    is_open: bool
    vehicle_slots: list[VehicleSlotSchema] = Field(default_factory=list)
    demand: DemandForecastSchema | None = None


class ScoreBreakdownSchema(BaseModel):
    """Per-criterion contribution to a lot's utility score."""

    distance: float
    price: float
    availability: float
    vehicle_match: float
    demand_risk: float
    feedback_bonus: float
    explanation: str


class ScoredLotSchema(BaseModel):
    """Ranked lot candidate returned by the AI recommendation engine."""

    rank: int
    lot: ParkingLotSchema
    available_for_vehicle: int
    score: float
    breakdown: ScoreBreakdownSchema
    demand: DemandForecastSchema


class RecommendationRequest(BaseModel):
    """Driver preference and constraint payload."""

    vehicle_type: str = "car"
    area: str = "All Areas"
    max_distance: float | None = Field(default=None, gt=0)
    max_price: float | None = Field(default=None, ge=0)
    weights: dict[str, float] | None = None
    top_k: int | None = Field(default=None, ge=1, le=20)
    active_lot_id: int | None = None
    persist: bool = True
    simulated_hour: int | None = Field(default=None, ge=0, le=23)
    simulated_weekend: bool | None = None


class RecommendationResponse(BaseModel):
    """Complete output of the agent perceive -> reason -> decide -> act cycle."""

    rec_id: int | None
    best: ScoredLotSchema | None
    alternatives: list[ScoredLotSchema]
    ranked: list[ScoredLotSchema]
    used_fallback_model: bool
    replan_notice: str
    from_cache: bool
    weights: dict[str, float]
    simulated_data_notice: str


class SlotActionRequest(BaseModel):
    """Occupy or release slots for a specific vehicle type."""

    vehicle_type: str = "car"
    count: int = Field(default=1, ge=1, le=50)


class LotCreateRequest(BaseModel):
    """Admin payload to create a parking lot."""

    name: str = Field(min_length=2, max_length=120)
    area: str = Field(min_length=2, max_length=120)
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    total_slots: int = Field(ge=1, le=5000)
    occupied_slots: int = Field(ge=0, le=5000)
    price_per_hour: float = Field(ge=0, le=10000)
    distance_m: float = Field(ge=0, le=50000)
    vehicle_types: list[str] = Field(min_length=1)
    dedicated_bays: list[str] = Field(default_factory=list)
    is_open: bool = True


class LotUpdateRequest(BaseModel):
    """Admin payload to update parking lot attributes."""

    name: str | None = Field(default=None, min_length=2, max_length=120)
    area: str | None = Field(default=None, min_length=2, max_length=120)
    total_slots: int | None = Field(default=None, ge=1, le=5000)
    occupied_slots: int | None = Field(default=None, ge=0, le=5000)
    price_per_hour: float | None = Field(default=None, ge=0, le=10000)
    distance_m: float | None = Field(default=None, ge=0, le=50000)
    vehicle_types: list[str] | None = None
    dedicated_bays: list[str] | None = None
    is_open: bool | None = None


class FeedbackRequest(BaseModel):
    """User feedback submission payload."""

    rec_id: int
    rating: int = Field(ge=1, le=5)
    accepted: bool
    comment: str = Field(default="", max_length=500)


class FeedbackResponse(BaseModel):
    """Feedback persistence acknowledgement."""

    feedback_id: int
    rec_id: int
    message: str


class HistoryEntrySchema(BaseModel):
    """Joined recommendation + feedback audit record."""

    rec_id: int
    created_at: str
    vehicle_type: str
    destination_area: str
    lot_name: str
    lot_area: str
    score: float
    predicted_demand: str
    weights_json: str
    rating: int | None = None
    accepted: bool | None = None
    comment: str | None = None


class HistoryResponse(BaseModel):
    """History list plus aggregate feedback metrics."""

    entries: list[HistoryEntrySchema]
    summary: dict[str, Any]


class AnalyticsResponse(BaseModel):
    """Occupancy analytics, hourly/daily aggregations, and ML evaluation metadata."""

    system_summary: dict[str, Any]
    hourly_profile: list[dict[str, Any]]
    weekday_profile: list[dict[str, Any]]
    recent_trend: list[dict[str, Any]]
    area_summary: list[dict[str, Any]]
    model_metadata: dict[str, Any]
    simulated_data_notice: str


class RouteEstimateSchema(BaseModel):
    """Road distance and traffic-aware ETA metadata."""

    distance_m: float
    duration_seconds: int
    eta_minutes: float
    traffic_aware: bool
    source: str


class DiscoveredFacilitySchema(BaseModel):
    """Discovered parking facility with strict availability transparency."""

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
    route: RouteEstimateSchema | None = None
    demand: DemandForecastSchema | None = None


class ViewportBoundsSchema(BaseModel):
    """Map viewport bounding box for pan/zoom discovery."""

    sw_lat: float
    sw_lon: float
    ne_lat: float
    ne_lon: float


class BengaluruDiscoverRequest(BaseModel):
    """Geographical parking discovery query payload."""

    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    user_latitude: float | None = Field(default=None, ge=-90, le=90)
    user_longitude: float | None = Field(default=None, ge=-180, le=180)
    locality_id: str | None = None
    query: str | None = None
    radius_m: int = Field(default=1800, ge=300, le=10000)
    bounds: ViewportBoundsSchema | None = None
    vehicle_type: str | None = None
    facility_type: str | None = None
    prefer_quiet_roads: bool = False
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=50)
    simulated_hour: int | None = Field(default=None, ge=0, le=23)
    simulated_weekend: bool | None = None


class BengaluruDiscoverResponse(BaseModel):
    """Paginated geographical discovery response."""

    center: dict[str, float]
    locality: str
    zone: str
    radius_m: int
    grid_cells_searched: int
    cache_hit: bool
    provider: str
    quota_used_today: int
    quota_daily_limit: int
    total_discovered: int
    page: int
    page_size: int
    has_more: bool
    warnings: list[str]
    facilities: list[DiscoveredFacilitySchema]


class RankedDiscoveredSchema(BaseModel):
    """AI-scored discovered facility with utility breakdown and route ETA."""

    rank: int
    facility: DiscoveredFacilitySchema
    route: RouteEstimateSchema
    score: float
    breakdown: ScoreBreakdownSchema
    demand: DemandForecastSchema


class BengaluruRecommendRequest(BaseModel):
    """AI recommendation request across discovered Bengaluru facilities."""

    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    user_latitude: float | None = Field(default=None, ge=-90, le=90)
    user_longitude: float | None = Field(default=None, ge=-180, le=180)
    locality_id: str | None = None
    query: str | None = None
    radius_m: int = Field(default=2500, ge=300, le=10000)
    vehicle_type: str = "car"
    facility_type: str | None = None
    prefer_quiet_roads: bool = False
    max_distance: float = Field(default=5000.0, gt=0)
    max_price: float = Field(default=250.0, ge=0)
    weights: dict[str, float] | None = None
    top_k: int = Field(default=8, ge=1, le=20)
    active_place_id: str | None = None
    simulated_hour: int | None = Field(default=None, ge=0, le=23)
    simulated_weekend: bool | None = None


class BengaluruRecommendResponse(BaseModel):
    """AI recommendation response for Bengaluru discovery."""

    best: RankedDiscoveredSchema | None
    alternatives: list[RankedDiscoveredSchema]
    ranked: list[RankedDiscoveredSchema]
    replan_notice: str
    weights: dict[str, float]
    used_fallback_model: bool
    discovery_meta: dict[str, Any]


class FacilityAvailabilityUpdateRequest(BaseModel):
    """Manual availability/pricing report for a discovered facility."""

    place_id: str = Field(min_length=2, max_length=200)
    availability_status: str
    available_slots: int | None = Field(default=None, ge=0, le=5000)
    total_slots: int | None = Field(default=None, ge=1, le=5000)
    price_per_hour: float | None = Field(default=None, ge=0, le=5000)


class DrivingRouteRequest(BaseModel):
    """Driving route request between user origin (or selected starting point) and parking spot."""

    origin_lat: float = Field(ge=-90, le=90)
    origin_lon: float = Field(ge=-180, le=180)
    dest_lat: float = Field(ge=-90, le=90)
    dest_lon: float = Field(ge=-180, le=180)
    place_id: str | None = None
    origin_label: str | None = None


class DrivingRouteResponse(BaseModel):
    """Driving route metrics and decoded polyline coordinates for map rendering."""

    place_id: str | None = None
    origin_label: str
    origin: dict[str, float]
    destination: dict[str, float]
    distance_m: float
    duration_seconds: int
    eta_minutes: float
    traffic_aware: bool
    source: str
    polyline: list[list[float]]


class ParkingSlotSchema(BaseModel):
    """Individual bookable slot inside a managed parking facility."""

    slot_id: int
    facility_id: int
    slot_number: str
    vehicle_type: str
    status: str
    hourly_price: float
    is_simulated: bool
    available_for_window: bool = True
    updated_at: str


class ManagedFacilitySlotsResponse(BaseModel):
    """Managed facility details, tariffs, and individual parking slots."""

    facility_id: int
    linked_lot_id: int | None = None
    place_id: str
    name: str
    address: str
    area: str
    latitude: float
    longitude: float
    is_managed: bool
    is_simulated: bool
    is_open: bool
    tariffs: dict[str, float]
    slots: list[ParkingSlotSchema]


class FacilityOnboardRequest(BaseModel):
    """On-demand onboarding request to enable simulated bay booking on a discovered facility."""

    place_id: str = Field(min_length=2, max_length=256)
    name: str = Field(min_length=1, max_length=256)
    address: str = "Bengaluru, Karnataka"
    area: str = "Bengaluru"
    latitude: float
    longitude: float
    facility_type: str = "Public Parking Facility"
    price_per_hour: float | None = None
    entry_time: str | None = None
    exit_time: str | None = None


class ReservationCreateRequest(BaseModel):
    """Reservation creation payload (payment deferred / optional)."""

    slot_id: int
    vehicle_type: str = "car"
    vehicle_number: str = Field(min_length=3, max_length=32)
    entry_time: str
    exit_time: str


class BookingResponse(BaseModel):
    """Confirmed or historical reservation record."""

    booking_id: str
    slot_id: int
    slot_number: str
    slot_status: str
    facility_id: int
    place_id: str | None = None
    facility_name: str
    facility_address: str
    facility_latitude: float
    facility_longitude: float
    is_simulated: bool
    user_id: int
    user_name: str
    vehicle_type: str
    vehicle_number: str
    entry_time: str
    exit_time: str
    estimated_fee: float
    payment_status: str
    booking_status: str
    qr_token: str
    created_at: str
    updated_at: str
    confirmation_notice: str = (
        "Your parking slot has been successfully reserved. No online payment is required at this stage."
    )


class AdminSlotCreateRequest(BaseModel):
    """Admin request to add an individual slot."""

    facility_id: int
    slot_number: str = Field(min_length=1, max_length=24)
    vehicle_type: str = "car"
    hourly_price: float = Field(ge=0, le=5000)
    status: str = "AVAILABLE"


class AdminSlotUpdateRequest(BaseModel):
    """Admin request to update a slot's status, hourly price, or vehicle type."""

    status: str | None = None
    hourly_price: float | None = Field(default=None, ge=0, le=5000)
    vehicle_type: str | None = None


class AdminTariffUpdateRequest(BaseModel):
    """Admin request to configure per-vehicle hourly tariff."""

    facility_id: int
    vehicle_type: str
    hourly_rate: float = Field(ge=0, le=5000)


class AdminLoginRequest(BaseModel):
    """Administrator sign-in credentials."""

    username: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=1, max_length=200)


class AdminUserSchema(BaseModel):
    """Authenticated administrator identity summary."""

    user_id: int
    username: str
    full_name: str
    email: str
    role: str


class AdminLoginResponse(BaseModel):
    """Signed session token and profile returned on successful admin sign-in."""

    token: str
    expires_at: str
    user: AdminUserSchema


class RegisterRequest(BaseModel):
    """New user registration payload."""

    full_name: str = Field(min_length=2, max_length=120)
    email: str = Field(min_length=5, max_length=160)
    phone: str = Field(min_length=8, max_length=25)
    password: str = Field(min_length=8, max_length=128)
    confirm_password: str = Field(min_length=8, max_length=128)


class LoginRequest(BaseModel):
    """User login payload supporting email/password and remember_me."""

    email: str = Field(min_length=3, max_length=160)
    password: str = Field(min_length=1, max_length=128)
    remember_me: bool = False


class AuthUserSchema(BaseModel):
    """Authenticated user profile returned by auth & profile endpoints."""

    id: int
    user_id: int
    username: str
    full_name: str
    email: str
    phone: str = ""
    role: str
    created_at: str


class AuthTokenResponse(BaseModel):
    """JWT access token + authenticated user profile."""

    access_token: str
    token_type: str = "bearer"
    expires_at: str
    user: AuthUserSchema


class ProfileUpdateRequest(BaseModel):
    """Authenticated user profile update payload."""

    full_name: str = Field(min_length=2, max_length=120)
    phone: str = Field(min_length=8, max_length=25)
    current_password: str | None = None
    new_password: str | None = None


class ForgotPasswordRequest(BaseModel):
    """Password recovery request payload."""

    email: str = Field(min_length=5, max_length=160)


class AdminRoleUpdateRequest(BaseModel):
    """Administrator user role assignment payload."""

    role: str = Field(min_length=4, max_length=16)
