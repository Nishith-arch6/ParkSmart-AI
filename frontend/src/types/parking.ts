export type DemandLevel = "Low" | "Medium" | "High";
export type VehicleType = "car" | "bike" | "ev" | "suv";

export interface VehicleSlot {
  vehicle_type: string;
  total_slots: number;
  occupied_slots: number;
  available_slots: number;
}

export interface DemandForecast {
  level: DemandLevel;
  probabilities: Record<string, number>;
  demand_risk: number;
  used_fallback: boolean;
}

export interface ParkingLot {
  lot_id: number;
  name: string;
  area: string;
  latitude: number;
  longitude: number;
  total_slots: number;
  occupied_slots: number;
  available_slots: number;
  occupancy_rate: number;
  price_per_hour: number;
  distance_m: number;
  vehicle_types: string[];
  dedicated_bays: string[];
  is_open: boolean;
  vehicle_slots: VehicleSlot[];
  demand: DemandForecast | null;
}

export interface ScoreBreakdown {
  distance: number;
  price: number;
  availability: number;
  vehicle_match: number;
  demand_risk: number;
  feedback_bonus: number;
  explanation: string;
}

export interface ScoredLot {
  rank: number;
  lot: ParkingLot;
  available_for_vehicle: number;
  score: number;
  breakdown: ScoreBreakdown;
  demand: DemandForecast;
}

export interface RecommendationRequestPayload {
  vehicle_type: VehicleType;
  area: string;
  max_distance?: number;
  max_price?: number;
  weights?: Record<string, number>;
  top_k?: number;
  active_lot_id?: number | null;
  persist?: boolean;
  simulated_hour?: number | null;
  simulated_weekend?: boolean | null;
}

export interface RecommendationResponse {
  rec_id: number | null;
  best: ScoredLot | null;
  alternatives: ScoredLot[];
  ranked: ScoredLot[];
  used_fallback_model: boolean;
  replan_notice: string;
  from_cache: boolean;
  weights: Record<string, number>;
  simulated_data_notice: string;
}

export interface PresetsResponse {
  presets: Record<string, Record<string, number>>;
  default_constraints: {
    max_distance_m: number;
    max_price_per_hour: number;
    top_k: number;
  };
}

export interface HealthResponse {
  status: string;
  model_loaded: boolean;
  using_fallback_model: boolean;
  lots_count: number;
  google_places_configured?: boolean;
  simulated_data_notice: string;
}

export interface HistoryEntry {
  rec_id: number;
  created_at: string;
  vehicle_type: string;
  destination_area: string;
  lot_name: string;
  lot_area: string;
  score: number;
  predicted_demand: DemandLevel | string;
  weights_json: string;
  rating: number | null;
  accepted: boolean | null;
  comment: string | null;
}

export interface SystemSummary {
  total_lots: number;
  open_lots: number;
  total_slots: number;
  occupied_slots: number;
  available_slots: number;
  system_occupancy_pct: number;
  recommendations_count: number;
  feedback_count: number;
  average_rating: number | null;
  acceptance_rate_pct: number | null;
}

export interface HistoryResponse {
  entries: HistoryEntry[];
  summary: SystemSummary;
}

export interface AnalyticsResponse {
  system_summary: SystemSummary;
  hourly_profile: { hour: string; occupancy_pct: number }[];
  weekday_profile: { day: string; occupancy_pct: number }[];
  recent_trend: { label: string; occupancy_pct: number }[];
  area_summary: {
    area: string;
    lots: number;
    total_slots: number;
    occupied_slots: number;
    available_slots: number;
    occupancy_pct: number;
  }[];
  model_metadata: {
    model_version?: string;
    trained_at?: string;
    train_rows?: number;
    test_rows?: number;
    best_params?: Record<string, number>;
    metrics?: {
      accuracy: number;
      macro_f1: number;
      baseline_majority_class: string;
      baseline_accuracy: number;
      baseline_macro_f1: number;
    };
    labels?: string[];
    confusion_matrix?: number[][];
    top_features?: { feature: string; importance: number }[];
  };
  simulated_data_notice: string;
}

export interface LotCreatePayload {
  name: string;
  area: string;
  latitude: number;
  longitude: number;
  total_slots: number;
  occupied_slots: number;
  price_per_hour: number;
  distance_m: number;
  vehicle_types: string[];
  dedicated_bays: string[];
  is_open: boolean;
}

export type AvailabilityStatus =
  | "VERIFIED LIVE"
  | "RECENTLY UPDATED"
  | "UNKNOWN"
  | "FULL";

export interface BengaluruLocality {
  id: string;
  name: string;
  zone: string;
  latitude: number;
  longitude: number;
  default_radius_m: number;
  landmarks: string[];
}

export interface BengaluruZoneGroup {
  zone: string;
  localities: BengaluruLocality[];
}

export interface BengaluruZonesResponse {
  city: string;
  center: { latitude: number; longitude: number };
  google_places_configured: boolean;
  zones: BengaluruZoneGroup[];
}

export interface RouteEstimate {
  distance_m: number;
  duration_seconds: number;
  eta_minutes: number;
  traffic_aware: boolean;
  source: string;
}

export interface DiscoveredFacility {
  place_id: string;
  name: string;
  address: string;
  latitude: number;
  longitude: number;
  facility_type: string;
  vehicle_types: string[];
  dedicated_bays: string[];
  price_per_hour: number | null;
  price_verified: boolean;
  available_slots: number | null;
  total_slots: number | null;
  availability_status: AvailabilityStatus | string;
  last_updated: string;
  source: string;
  is_open: boolean;
  locality: string;
  zone: string;
  straight_distance_m: number;
  rating: number | null;
  user_rating_count: number | null;
  linked_lot_id: number | null;
  noise_level?: string;
  quiet_score?: number;
  safety_note?: string;
  is_managed?: boolean;
  reserved_slots?: number;
  route: RouteEstimate | null;
  demand: DemandForecast | null;
}

export interface ViewportBounds {
  sw_lat: number;
  sw_lon: number;
  ne_lat: number;
  ne_lon: number;
}

export interface BengaluruDiscoverResponse {
  center: { latitude: number; longitude: number };
  locality: string;
  zone: string;
  radius_m: number;
  grid_cells_searched: number;
  cache_hit: boolean;
  provider: string;
  quota_used_today: number;
  quota_daily_limit: number;
  total_discovered: number;
  page: number;
  page_size: number;
  has_more: boolean;
  warnings: string[];
  facilities: DiscoveredFacility[];
}

export interface RankedDiscoveredFacility {
  rank: number;
  facility: DiscoveredFacility;
  route: RouteEstimate;
  score: number;
  breakdown: ScoreBreakdown;
  demand: DemandForecast;
}

export interface BengaluruRecommendResponse {
  best: RankedDiscoveredFacility | null;
  alternatives: RankedDiscoveredFacility[];
  ranked: RankedDiscoveredFacility[];
  replan_notice: string;
  weights: Record<string, number>;
  used_fallback_model: boolean;
  discovery_meta: {
    center: { latitude: number; longitude: number };
    locality: string;
    zone: string;
    provider: string;
    grid_cells_searched: number;
    total_discovered: number;
    warnings: string[];
  };
}

export interface DrivingRouteResponse {
  place_id: string | null;
  origin_label: string;
  origin: { latitude: number; longitude: number };
  destination: { latitude: number; longitude: number };
  distance_m: number;
  duration_seconds: number;
  eta_minutes: number;
  traffic_aware: boolean;
  source: string;
  polyline: [number, number][];
}

export type SlotStatus =
  | "AVAILABLE"
  | "RESERVED"
  | "OCCUPIED"
  | "HELD"
  | "MAINTENANCE"
  | "UNKNOWN";

export interface PendingBookingDraft {
  placeId: string;
  distanceLabel?: string;
  etaLabel?: string;
  selectedSlotId?: number | null;
  vehicleType?: VehicleType;
  vehicleNumber?: string;
  entryDate?: string;
  entryTime?: string;
  exitDate?: string;
  exitTime?: string;
  facilityMeta?: {
    name: string;
    address: string;
    area: string;
    latitude: number;
    longitude: number;
    facilityType?: string;
    pricePerHour?: number | null;
  };
}

export type BookingStatus =
  | "CONFIRMED"
  | "CHECKED_IN"
  | "COMPLETED"
  | "CANCELLED"
  | "EXPIRED";

export interface UserAccount {
  id?: number;
  user_id: number;
  username: string;
  full_name: string;
  email: string;
  phone?: string;
  role: "USER" | "ADMIN" | "driver" | "admin";
  created_at?: string;
}

export interface AuthTokenResponse {
  access_token: string;
  token_type: string;
  expires_at: string;
  user: UserAccount;
}

export interface ParkingSlotItem {
  slot_id: number;
  facility_id: number;
  slot_number: string;
  vehicle_type: VehicleType | string;
  status: SlotStatus;
  hourly_price: number;
  is_simulated: boolean;
  available_for_window: boolean;
  updated_at: string;
}

export interface ManagedFacilitySummary {
  facility_id: number;
  linked_lot_id: number | null;
  place_id: string;
  name: string;
  address: string;
  area: string;
  latitude: number;
  longitude: number;
  is_managed: boolean;
  is_simulated: boolean;
  is_open: boolean;
  slot_summary: {
    total: number;
    available: number;
    reserved: number;
    occupied: number;
    maintenance: number;
  };
  tariffs: Record<string, number>;
}

export interface ManagedFacilitySlots {
  facility_id: number;
  linked_lot_id: number | null;
  place_id: string;
  name: string;
  address: string;
  area: string;
  latitude: number;
  longitude: number;
  is_managed: boolean;
  is_simulated: boolean;
  is_open: boolean;
  tariffs: Record<string, number>;
  slots: ParkingSlotItem[];
}

export interface BookingRecord {
  booking_id: string;
  slot_id: number;
  slot_number: string;
  slot_status: SlotStatus;
  facility_id: number;
  place_id: string | null;
  facility_name: string;
  facility_address: string;
  facility_latitude: number;
  facility_longitude: number;
  is_simulated: boolean;
  user_id: number;
  user_name: string;
  vehicle_type: string;
  vehicle_number: string;
  entry_time: string;
  exit_time: string;
  estimated_fee: number;
  payment_status: string;
  booking_status: BookingStatus;
  qr_token: string;
  created_at: string;
  updated_at: string;
  confirmation_notice?: string;
}

export interface ReservationStats {
  total_bookings: number;
  confirmed: number;
  checked_in: number;
  completed: number;
  cancelled: number;
  expired: number;
  projected_fee_total: number;
  total_managed_slots: number;
  slots_available: number;
  slots_reserved: number;
  slots_occupied: number;
  slots_maintenance: number;
}

export interface AdminSession {
  token: string;
  expires_at: string;
  user: UserAccount;
}

export interface AdminActivityEvent {
  id: string;
  category: "reservation" | "recommendation" | "feedback" | "occupancy" | string;
  timestamp: string;
  title: string;
  detail: string;
  severity: "info" | "success" | "warning" | string;
}

export interface AdminLiveEvent {
  event: string;
  timestamp: string;
  payload: Record<string, unknown>;
}

export interface AdminActivityResponse {
  events: AdminActivityEvent[];
  counts: {
    reservations: number;
    recommendations: number;
    occupancy_logs: number;
  };
  live_events: AdminLiveEvent[];
  ws_clients: number;
}
