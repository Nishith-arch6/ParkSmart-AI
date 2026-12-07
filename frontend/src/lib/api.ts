import type {
  AdminActivityResponse,
  AdminSession,
  AnalyticsResponse,
  AuthTokenResponse,
  AvailabilityStatus,
  BengaluruDiscoverResponse,
  BengaluruRecommendResponse,
  BengaluruZonesResponse,
  BookingRecord,
  DrivingRouteResponse,
  HealthResponse,
  HistoryResponse,
  LotCreatePayload,
  ManagedFacilitySlots,
  ManagedFacilitySummary,
  ParkingLot,
  ParkingSlotItem,
  PresetsResponse,
  RecommendationRequestPayload,
  RecommendationResponse,
  ReservationStats,
  UserAccount,
  ViewportBounds,
} from "@/types/parking";

const API_BASE = import.meta.env.VITE_API_URL ?? "";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}`, {
      ...init,
      headers: {
        "Content-Type": "application/json",
        ...(init?.headers ?? {}),
      },
    });
  } catch {
    throw new Error(
      "Unable to connect to the ParkSmart AI backend server. Ensure FastAPI is running.",
    );
  }

  if (!response.ok) {
    let message = `Request failed (${response.status})`;
    try {
      const errBody = (await response.json()) as {
        detail?: string | Array<{ msg?: string; loc?: unknown[] }>;
      };
      if (typeof errBody.detail === "string" && errBody.detail.trim()) {
        message = errBody.detail;
      } else if (Array.isArray(errBody.detail) && errBody.detail.length > 0) {
        message = errBody.detail
          .map((item) => item.msg ?? "Invalid request input.")
          .join("; ");
      }
    } catch {
      // keep default error text
    }
    throw new Error(message);
  }
  return (await response.json()) as T;
}

type UserHeaderInput = {
  userId: number;
  role: string;
  adminToken?: string;
  bearerToken?: string;
};

function adminHeaders(user: UserHeaderInput): Record<string, string> {
  const headers: Record<string, string> = {
    "X-User-Id": String(user.userId),
    "X-User-Role": user.role,
  };
  if (user.bearerToken) {
    headers.Authorization = `Bearer ${user.bearerToken}`;
  } else if (user.adminToken) {
    headers["X-Admin-Token"] = user.adminToken;
  }
  return headers;
}

export const api = {
  getHealth: () => request<HealthResponse>("/api/health"),
  getAreas: () => request<{ areas: string[] }>("/api/areas"),
  getPresets: () => request<PresetsResponse>("/api/presets"),
  getLots: (params?: {
    area?: string;
    onlyOpen?: boolean;
    simulatedHour?: number | null;
    simulatedWeekend?: boolean | null;
  }) => {
    const qs = new URLSearchParams();
    if (params?.area && params.area !== "All Areas") qs.set("area", params.area);
    if (params?.onlyOpen) qs.set("only_open", "true");
    if (params?.simulatedHour !== undefined && params?.simulatedHour !== null) {
      qs.set("simulated_hour", String(params.simulatedHour));
    }
    if (params?.simulatedWeekend !== undefined && params?.simulatedWeekend !== null) {
      qs.set("simulated_weekend", String(params.simulatedWeekend));
    }
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return request<ParkingLot[]>(`/api/lots${suffix}`);
  },
  recommend: (payload: RecommendationRequestPayload) =>
    request<RecommendationResponse>("/api/recommendations", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  occupySlot: (lotId: number, vehicleType: string, count = 1) =>
    request<ParkingLot>(`/api/lots/${lotId}/occupy`, {
      method: "POST",
      body: JSON.stringify({ vehicle_type: vehicleType, count }),
    }),
  releaseSlot: (lotId: number, vehicleType: string, count = 1) =>
    request<ParkingLot>(`/api/lots/${lotId}/release`, {
      method: "POST",
      body: JSON.stringify({ vehicle_type: vehicleType, count }),
    }),
  simulateLotFull: (lotId: number) =>
    request<ParkingLot>(`/api/lots/${lotId}/simulate-full`, { method: "POST" }),
  createLot: (payload: LotCreatePayload) =>
    request<ParkingLot>("/api/lots", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateLot: (
    lotId: number,
    payload: Partial<{
      occupied_slots: number;
      is_open: boolean;
      price_per_hour: number;
      distance_m: number;
    }>,
  ) =>
    request<ParkingLot>(`/api/lots/${lotId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  deleteLot: (lotId: number) =>
    request<{ deleted: boolean; lot_id: number }>(`/api/lots/${lotId}`, {
      method: "DELETE",
    }),
  submitFeedback: (payload: {
    rec_id: number;
    rating: number;
    accepted: boolean;
    comment?: string;
  }) =>
    request<{ feedback_id: number; rec_id: number; message: string }>("/api/feedback", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  getHistory: (limit = 200) => request<HistoryResponse>(`/api/history?limit=${limit}`),
  getAnalytics: (area?: string) => {
    const suffix = area && area !== "All Areas" ? `?area=${encodeURIComponent(area)}` : "";
    return request<AnalyticsResponse>(`/api/analytics${suffix}`);
  },
  getBengaluruZones: () => request<BengaluruZonesResponse>("/api/bengaluru/zones"),
  discoverBengaluru: (payload: {
    latitude?: number | null;
    longitude?: number | null;
    user_latitude?: number | null;
    user_longitude?: number | null;
    locality_id?: string | null;
    query?: string | null;
    radius_m?: number;
    bounds?: ViewportBounds | null;
    vehicle_type?: string | null;
    facility_type?: string | null;
    prefer_quiet_roads?: boolean;
    page?: number;
    page_size?: number;
    simulated_hour?: number | null;
    simulated_weekend?: boolean | null;
  }) =>
    request<BengaluruDiscoverResponse>("/api/bengaluru/discover", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  recommendBengaluru: (payload: {
    latitude?: number | null;
    longitude?: number | null;
    user_latitude?: number | null;
    user_longitude?: number | null;
    locality_id?: string | null;
    query?: string | null;
    radius_m?: number;
    vehicle_type: string;
    facility_type?: string | null;
    prefer_quiet_roads?: boolean;
    max_distance?: number;
    max_price?: number;
    weights?: Record<string, number>;
    top_k?: number;
    active_place_id?: string | null;
    simulated_hour?: number | null;
    simulated_weekend?: boolean | null;
  }) =>
    request<BengaluruRecommendResponse>("/api/bengaluru/recommend", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateFacilityAvailability: (payload: {
    place_id: string;
    availability_status: AvailabilityStatus;
    available_slots?: number | null;
    total_slots?: number | null;
    price_per_hour?: number | null;
  }) =>
    request<{
      updated: boolean;
      place_id: string;
      availability_status: string;
      updated_at: string;
    }>("/api/bengaluru/availability", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  getDrivingRoute: (payload: {
    origin_lat: number;
    origin_lon: number;
    dest_lat: number;
    dest_lon: number;
    place_id?: string | null;
    origin_label?: string | null;
  }) =>
    request<DrivingRouteResponse>("/api/bengaluru/route", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  registerUser: (payload: {
    full_name: string;
    email: string;
    phone: string;
    password: string;
    confirm_password: string;
  }) =>
    request<AuthTokenResponse>("/api/auth/register", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  loginUser: (payload: { email: string; password: string; remember_me: boolean }) =>
    request<AuthTokenResponse>("/api/auth/login", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  logoutUser: (token: string) =>
    request<{ logged_out: boolean }>("/api/auth/logout", {
      method: "POST",
      headers: { Authorization: `Bearer ${token}` },
    }),
  forgotPassword: (email: string) =>
    request<{ message: string }>("/api/auth/forgot-password", {
      method: "POST",
      body: JSON.stringify({ email }),
    }),
  getAuthMe: (token: string) =>
    request<UserAccount>("/api/auth/me", {
      headers: { Authorization: `Bearer ${token}` },
    }),
  getUserProfile: (token: string) =>
    request<UserAccount>("/api/users/profile", {
      headers: { Authorization: `Bearer ${token}` },
    }),
  updateUserProfile: (
    payload: {
      full_name: string;
      phone: string;
      current_password?: string;
      new_password?: string;
    },
    token: string,
  ) =>
    request<UserAccount>("/api/users/profile", {
      method: "PUT",
      headers: { Authorization: `Bearer ${token}` },
      body: JSON.stringify(payload),
    }),
  getMyBookingsJwt: (token: string) =>
    request<{ bookings: BookingRecord[] }>("/api/bookings/my-bookings", {
      headers: { Authorization: `Bearer ${token}` },
    }),
  createBookingJwt: (
    payload: {
      slot_id: number;
      vehicle_type: string;
      vehicle_number: string;
      entry_time: string;
      exit_time: string;
    },
    token: string,
  ) =>
    request<BookingRecord>("/api/bookings", {
      method: "POST",
      headers: { Authorization: `Bearer ${token}` },
      body: JSON.stringify(payload),
    }),
  getBookingJwt: (bookingId: string, token: string) =>
    request<BookingRecord>(`/api/bookings/${encodeURIComponent(bookingId)}`, {
      headers: { Authorization: `Bearer ${token}` },
    }),
  cancelBookingJwt: (bookingId: string, token: string) =>
    request<BookingRecord>(`/api/bookings/${encodeURIComponent(bookingId)}/cancel`, {
      method: "POST",
      headers: { Authorization: `Bearer ${token}` },
    }),
  adminListUsers: (user: UserHeaderInput) =>
    request<{ users: UserAccount[] }>("/api/admin/users", {
      headers: adminHeaders(user),
    }),
  adminUpdateUserRole: (userId: number, role: "USER" | "ADMIN", user: UserHeaderInput) =>
    request<UserAccount>(`/api/admin/users/${userId}/role`, {
      method: "PATCH",
      headers: adminHeaders(user),
      body: JSON.stringify({ role }),
    }),
  getUsers: () => request<{ users: UserAccount[] }>("/api/users"),
  getManagedFacilities: () =>
    request<{ facilities: ManagedFacilitySummary[] }>("/api/facilities/managed"),
  getFacilitySlots: (params: {
    placeId?: string | null;
    facilityId?: number | null;
    entryTime?: string;
    exitTime?: string;
  }) => {
    const qs = new URLSearchParams();
    if (params.placeId) qs.set("place_id", params.placeId);
    if (params.facilityId !== undefined && params.facilityId !== null) {
      qs.set("facility_id", String(params.facilityId));
    }
    if (params.entryTime) qs.set("entry_time", params.entryTime);
    if (params.exitTime) qs.set("exit_time", params.exitTime);
    return request<ManagedFacilitySlots>(`/api/facilities/slots?${qs.toString()}`);
  },
  onboardFacility: (payload: {
    place_id: string;
    name: string;
    address: string;
    area: string;
    latitude: number;
    longitude: number;
    facility_type?: string;
    price_per_hour?: number | null;
    entry_time?: string;
    exit_time?: string;
  }) =>
    request<ManagedFacilitySlots>("/api/facilities/onboard", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  createReservation: (
    payload: {
      slot_id: number;
      vehicle_type: string;
      vehicle_number: string;
      entry_time: string;
      exit_time: string;
    },
    user: { userId: number; role: string },
  ) =>
    request<BookingRecord>("/api/reservations", {
      method: "POST",
      headers: {
        "X-User-Id": String(user.userId),
        "X-User-Role": user.role,
      },
      body: JSON.stringify(payload),
    }),
  getMyBookings: (user: { userId: number; role: string }) =>
    request<{ bookings: BookingRecord[] }>("/api/reservations/my", {
      headers: {
        "X-User-Id": String(user.userId),
        "X-User-Role": user.role,
      },
    }),
  cancelMyReservation: (bookingId: string, user: { userId: number; role: string }) =>
    request<BookingRecord>(`/api/reservations/${encodeURIComponent(bookingId)}/cancel`, {
      method: "POST",
      headers: {
        "X-User-Id": String(user.userId),
        "X-User-Role": user.role,
      },
    }),
  adminLogin: (username: string, password: string) =>
    request<AdminSession>("/api/auth/admin/login", {
      method: "POST",
      body: JSON.stringify({ username, password }),
    }),
  verifyAdminSession: (adminToken: string) =>
    request<{ authenticated: boolean; user: UserAccount }>("/api/auth/admin/session", {
      headers: { "X-Admin-Token": adminToken },
    }),
  getAdminActivity: (user: UserHeaderInput, limit = 40) =>
    request<AdminActivityResponse>(`/api/admin/activity?limit=${limit}`, {
      headers: adminHeaders(user),
    }),
  adminListReservations: (user: UserHeaderInput, bookingIdFilter?: string) => {
    const suffix = bookingIdFilter?.trim()
      ? `?booking_id=${encodeURIComponent(bookingIdFilter.trim())}`
      : "";
    return request<{ bookings: BookingRecord[] }>(`/api/admin/reservations${suffix}`, {
      headers: adminHeaders(user),
    });
  },
  adminReservationStats: (user: UserHeaderInput) =>
    request<ReservationStats>("/api/admin/reservations/stats", {
      headers: adminHeaders(user),
    }),
  adminCheckin: (bookingId: string, user: UserHeaderInput) =>
    request<BookingRecord>(`/api/admin/reservations/${encodeURIComponent(bookingId)}/checkin`, {
      method: "POST",
      headers: adminHeaders(user),
    }),
  adminCheckout: (bookingId: string, user: UserHeaderInput) =>
    request<BookingRecord>(`/api/admin/reservations/${encodeURIComponent(bookingId)}/checkout`, {
      method: "POST",
      headers: adminHeaders(user),
    }),
  adminCancelReservation: (bookingId: string, user: UserHeaderInput) =>
    request<BookingRecord>(`/api/admin/reservations/${encodeURIComponent(bookingId)}/cancel`, {
      method: "POST",
      headers: adminHeaders(user),
    }),
  adminExpireBookings: (user: UserHeaderInput) =>
    request<{ expired_count: number; expired_booking_ids: string[] }>(
      "/api/admin/reservations/expire",
      {
        method: "POST",
        headers: adminHeaders(user),
      },
    ),
  adminCreateSlot: (
    payload: {
      facility_id: number;
      slot_number: string;
      vehicle_type: string;
      hourly_price: number;
      status: string;
    },
    user: UserHeaderInput,
  ) =>
    request<ParkingSlotItem>("/api/admin/slots", {
      method: "POST",
      headers: adminHeaders(user),
      body: JSON.stringify(payload),
    }),
  adminUpdateSlot: (
    slotId: number,
    payload: { status?: string; hourly_price?: number; vehicle_type?: string },
    user: UserHeaderInput,
  ) =>
    request<ParkingSlotItem>(`/api/admin/slots/${slotId}`, {
      method: "PATCH",
      headers: adminHeaders(user),
      body: JSON.stringify(payload),
    }),
  adminUpdateTariff: (
    payload: { facility_id: number; vehicle_type: string; hourly_rate: number },
    user: UserHeaderInput,
  ) =>
    request<{ facility_id: number; vehicle_type: string; hourly_rate: number }>(
      "/api/admin/tariffs",
      {
        method: "PUT",
        headers: adminHeaders(user),
        body: JSON.stringify(payload),
      },
    ),
};
