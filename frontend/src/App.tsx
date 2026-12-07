import { useCallback, useEffect, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { AlertCircle, CheckCircle2, Info } from "lucide-react";
import { AdminDashboard } from "@/components/AdminDashboard";
import { AuthPortal } from "@/components/AuthPortal";
import { BookingConfirmationModal } from "@/components/BookingConfirmationModal";
import { DriverDashboard } from "@/components/DriverDashboard";
import { ExploreBengaluru } from "@/components/ExploreBengaluru";
import { HistoryView } from "@/components/HistoryView";
import { LandingHero } from "@/components/LandingHero";
import { MyBookingsView } from "@/components/MyBookingsView";
import { Navbar, type AppView } from "@/components/Navbar";
import { ParkingMap } from "@/components/ParkingMap";
import { ProfileView } from "@/components/ProfileView";
import { ReservationModal } from "@/components/ReservationModal";
import { useGeolocation } from "@/hooks/useGeolocation";
import { api } from "@/lib/api";
import type {
  AnalyticsResponse,
  AuthTokenResponse,
  BengaluruZoneGroup,
  BookingRecord,
  DiscoveredFacility,
  HealthResponse,
  HistoryResponse,
  LotCreatePayload,
  ParkingLot,
  PendingBookingDraft,
  RecommendationResponse,
  UserAccount,
  VehicleType,
} from "@/types/parking";

interface ToastItem {
  id: number;
  kind: "success" | "error" | "info";
  text: string;
}

const DEFAULT_WEIGHTS: Record<string, number> = {
  distance: 0.3,
  price: 0.25,
  availability: 0.2,
  vehicle_match: 0.15,
  demand_risk: 0.1,
};

const AUTH_STORAGE_KEY = "parksmart_auth_session";
const VALID_VIEWS: AppView[] = [
  "landing",
  "explore",
  "dashboard",
  "map",
  "bookings",
  "admin",
  "history",
  "profile",
];

function loadStoredAuth(): AuthTokenResponse | null {
  try {
    const raw =
      window.localStorage.getItem(AUTH_STORAGE_KEY) ||
      window.sessionStorage.getItem(AUTH_STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as AuthTokenResponse;
    if (!parsed?.access_token || !parsed?.user) return null;
    return parsed;
  } catch {
    return null;
  }
}

function saveStoredAuth(session: AuthTokenResponse | null, rememberMe = true): void {
  window.localStorage.removeItem(AUTH_STORAGE_KEY);
  window.sessionStorage.removeItem(AUTH_STORAGE_KEY);
  if (!session) return;
  const serialized = JSON.stringify(session);
  if (rememberMe) {
    window.localStorage.setItem(AUTH_STORAGE_KEY, serialized);
  } else {
    window.sessionStorage.setItem(AUTH_STORAGE_KEY, serialized);
  }
}

function viewFromHash(): AppView | null {
  const hash = window.location.hash.replace(/^#\/?/, "").trim().toLowerCase();
  if (VALID_VIEWS.includes(hash as AppView)) {
    return hash as AppView;
  }
  return null;
}

export default function App() {
  const initialHashView = typeof window !== "undefined" ? viewFromHash() : null;

  const [authSession, setAuthSession] = useState<AuthTokenResponse | null>(() =>
    typeof window !== "undefined" ? loadStoredAuth() : null,
  );
  const [authVerifying, setAuthVerifying] = useState<boolean>(() =>
    typeof window !== "undefined" ? Boolean(loadStoredAuth()?.access_token) : false,
  );
  const [intendedView, setIntendedView] = useState<AppView>(initialHashView ?? "dashboard");
  const [redirectNotice, setRedirectNotice] = useState<string | null>(() =>
    initialHashView && !loadStoredAuth()
      ? `Please log in to continue to "${initialHashView}".`
      : null,
  );
  const [pendingBooking, setPendingBooking] = useState<PendingBookingDraft | null>(null);

  const [activeView, setActiveView] = useState<AppView>(initialHashView ?? "dashboard");
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [areas, setAreas] = useState<string[]>([]);
  const [zones, setZones] = useState<BengaluruZoneGroup[]>([]);
  const [myBookings, setMyBookings] = useState<BookingRecord[]>([]);
  const [bookingsLoading, setBookingsLoading] = useState(false);

  const [presets, setPresets] = useState<Record<string, Record<string, number>>>({
    Balanced: DEFAULT_WEIGHTS,
  });
  const [lots, setLots] = useState<ParkingLot[]>([]);
  const [recommendation, setRecommendation] = useState<RecommendationResponse | null>(null);
  const [analytics, setAnalytics] = useState<AnalyticsResponse | null>(null);
  const [history, setHistory] = useState<HistoryResponse | null>(null);
  const [loading, setLoading] = useState(false);

  // Real-time WebSocket & reservation modals
  const [wsConnected, setWsConnected] = useState(false);
  const [refreshSignal, setRefreshSignal] = useState(0);
  const [reserveTarget, setReserveTarget] = useState<PendingBookingDraft | null>(null);
  const [confirmedBooking, setConfirmedBooking] = useState<BookingRecord | null>(null);

  // Bengaluru Explore navigation state
  const [exploreLocalityId, setExploreLocalityId] = useState<string | null>(null);
  const [exploreQuery, setExploreQuery] = useState<string>("");
  const geo = useGeolocation();

  // Driver preferences state
  const [area, setArea] = useState("All Areas");
  const [vehicleType, setVehicleType] = useState<VehicleType>("car");
  const [presetName, setPresetName] = useState("Balanced");
  const [weights, setWeights] = useState<Record<string, number>>(DEFAULT_WEIGHTS);
  const [maxDistance, setMaxDistance] = useState(1500);
  const [maxPrice, setMaxPrice] = useState(200);
  const [simTimeEnabled, setSimTimeEnabled] = useState(false);
  const [simHour, setSimHour] = useState(18);
  const [simWeekend, setSimWeekend] = useState(false);
  const [activeLotId, setActiveLotId] = useState<number | null>(null);

  const [toasts, setToasts] = useState<ToastItem[]>([]);

  const currentUser: UserAccount | null = authSession?.user ?? null;
  const authToken: string | null = authSession?.access_token ?? null;

  const pushToast = useCallback((kind: ToastItem["kind"], text: string) => {
    const id = Date.now() + Math.random();
    setToasts((prev) => [...prev, { id, kind, text }]);
    window.setTimeout(() => {
      setToasts((prev) => prev.filter((t) => t.id !== id));
    }, 4500);
  }, []);

  const clearAuthSession = useCallback((notice?: string) => {
    saveStoredAuth(null);
    setAuthSession(null);
    setMyBookings([]);
    setReserveTarget(null);
    setConfirmedBooking(null);
    if (notice) setRedirectNotice(notice);
  }, []);

  // Verify persisted JWT token against GET /api/auth/me on startup
  useEffect(() => {
    const token = authSession?.access_token;
    if (!token) {
      setAuthVerifying(false);
      return;
    }
    let active = true;
    void api
      .getAuthMe(token)
      .then((freshUser) => {
        if (!active) return;
        setAuthSession((prev) => (prev ? { ...prev, user: freshUser } : null));
      })
      .catch(() => {
        if (!active) return;
        clearAuthSession("Your session expired. Please sign in again.");
      })
      .finally(() => {
        if (active) setAuthVerifying(false);
      });
    return () => {
      active = false;
    };
  }, [authSession?.access_token, clearAuthSession]);

  // Listen to hash navigation so unauthenticated deep-links redirect cleanly to Login
  useEffect(() => {
    const onHashChange = () => {
      const target = viewFromHash();
      if (!target) return;
      if (!authSession) {
        setIntendedView(target);
        setRedirectNotice(`Please log in to access "${target}".`);
      } else {
        setActiveView(target);
      }
    };
    window.addEventListener("hashchange", onHashChange);
    return () => window.removeEventListener("hashchange", onHashChange);
  }, [authSession]);

  const navigateProtected = useCallback(
    (nextView: AppView) => {
      if (!authSession) {
        setIntendedView(nextView);
        setRedirectNotice(`Please log in to access "${nextView}".`);
        return;
      }
      setActiveView(nextView);
      if (window.location.hash !== `#${nextView}`) {
        window.history.replaceState(null, "", `#${nextView}`);
      }
    },
    [authSession],
  );

  const refreshBookings = useCallback(async () => {
    if (!authToken) return;
    setBookingsLoading(true);
    try {
      const res = await api.getMyBookingsJwt(authToken);
      setMyBookings(res.bookings);
    } catch {
      // ignore transient errors
    } finally {
      setBookingsLoading(false);
    }
  }, [authToken]);

  const refreshStaticAndSummary = useCallback(async () => {
    try {
      const [healthRes, areasRes, presetsRes, analyticsRes, historyRes, zonesRes] =
        await Promise.all([
          api.getHealth(),
          api.getAreas(),
          api.getPresets(),
          api.getAnalytics(),
          api.getHistory(),
          api.getBengaluruZones(),
        ]);
      setHealth(healthRes);
      setAreas(areasRes.areas);
      setPresets(presetsRes.presets);
      setAnalytics(analyticsRes);
      setHistory(historyRes);
      setZones(zonesRes.zones);
    } catch (err) {
      pushToast("error", err instanceof Error ? err.message : "Failed to connect to FastAPI.");
    }
  }, [pushToast]);

  const runRecommendationCycle = useCallback(
    async (opts?: { persist?: boolean; overrideActiveLotId?: number | null }) => {
      if (!authSession) return;
      setLoading(true);
      try {
        const [lotsRes, recRes] = await Promise.all([
          api.getLots({
            simulatedHour: simTimeEnabled ? simHour : null,
            simulatedWeekend: simTimeEnabled ? simWeekend : null,
          }),
          api.recommend({
            vehicle_type: vehicleType,
            area,
            max_distance: maxDistance,
            max_price: maxPrice,
            weights,
            active_lot_id:
              opts?.overrideActiveLotId !== undefined ? opts.overrideActiveLotId : activeLotId,
            persist: opts?.persist ?? true,
            simulated_hour: simTimeEnabled ? simHour : null,
            simulated_weekend: simTimeEnabled ? simWeekend : null,
          }),
        ]);
        setLots(lotsRes);
        setRecommendation(recRes);
        if (recRes.best) {
          setActiveLotId(recRes.best.lot.lot_id);
        }
        if (recRes.replan_notice) {
          pushToast("info", recRes.replan_notice);
        }
        const [analyticsRes, historyRes] = await Promise.all([
          api.getAnalytics(),
          api.getHistory(),
        ]);
        setAnalytics(analyticsRes);
        setHistory(historyRes);
      } catch (err) {
        pushToast("error", err instanceof Error ? err.message : "Recommendation request failed.");
      } finally {
        setLoading(false);
      }
    },
    [
      activeLotId,
      area,
      authSession,
      maxDistance,
      maxPrice,
      pushToast,
      simHour,
      simTimeEnabled,
      simWeekend,
      vehicleType,
      weights,
    ],
  );

  useEffect(() => {
    if (!authSession) return;
    void refreshStaticAndSummary();
  }, [authSession, refreshStaticAndSummary]);

  useEffect(() => {
    if (!authSession) return;
    void refreshBookings();
  }, [authSession, refreshBookings]);

  useEffect(() => {
    if (!authSession) return;
    void runRecommendationCycle({ persist: recommendation?.rec_id == null });
  }, [
    authSession,
    area,
    vehicleType,
    weights,
    maxDistance,
    maxPrice,
    simTimeEnabled,
    simHour,
    simWeekend,
  ]);

  // Real-time WebSocket subscription for live slot, map, and booking updates
  useEffect(() => {
    if (!authSession) return;
    const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
    const wsUrl = `${protocol}//${window.location.host}/ws/parking`;
    let socket: WebSocket | null = null;
    let reconnectTimer: number | null = null;
    let alive = true;

    const connect = () => {
      if (!alive) return;
      try {
        socket = new WebSocket(wsUrl);
        socket.onopen = () => {
          if (alive) setWsConnected(true);
        };
        socket.onclose = () => {
          if (!alive) return;
          setWsConnected(false);
          reconnectTimer = window.setTimeout(connect, 4000);
        };
        socket.onmessage = (evt) => {
          try {
            const msg = JSON.parse(String(evt.data)) as { event?: string; payload?: any };
            setRefreshSignal((s) => s + 1);
            void refreshBookings();
            void runRecommendationCycle({ persist: false });
            if (msg.event === "reservation_confirmed") {
              pushToast("info", `Live update: Slot ${msg.payload?.slot_number ?? ""} reserved.`);
            } else if (msg.event === "reservation_cancelled") {
              pushToast("info", "Live update: A reservation was cancelled & availability refreshed.");
            }
          } catch {
            // ignore non-JSON ping
          }
        };
      } catch {
        setWsConnected(false);
      }
    };

    connect();
    return () => {
      alive = false;
      if (reconnectTimer) window.clearTimeout(reconnectTimer);
      socket?.close();
    };
  }, [authSession, pushToast, refreshBookings, runRecommendationCycle]);

  const handleAuthenticated = (session: AuthTokenResponse, rememberMe: boolean) => {
    saveStoredAuth(session, rememberMe);
    setAuthSession(session);
    setRedirectNotice(null);

    const dest: AppView = pendingBooking
      ? intendedView === "landing"
        ? "explore"
        : intendedView
      : intendedView || "dashboard";
    setActiveView(dest);
    window.history.replaceState(null, "", `#${dest}`);

    if (pendingBooking) {
      setReserveTarget(pendingBooking);
      setPendingBooking(null);
      pushToast(
        "success",
        `Welcome, ${session.user.full_name}. Continuing your parking reservation...`,
      );
    } else {
      pushToast("success", `Signed in as ${session.user.full_name}.`);
    }
  };

  const handleLogout = async () => {
    const token = authToken;
    clearAuthSession();
    setIntendedView("dashboard");
    window.history.replaceState(null, "", "#login");
    if (token) {
      try {
        await api.logoutUser(token);
      } catch {
        // ignore network error on cleanup
      }
    }
    pushToast("info", "You have logged out securely.");
  };

  const handleUseLocationFromWelcome = () => {
    geo.requestLocation((coords) => {
      pushToast(
        "success",
        `Location detected (${coords.latitude.toFixed(4)}, ${coords.longitude.toFixed(4)}). Discovering Bengaluru parking...`,
      );
      setExploreLocalityId(null);
      setExploreQuery("");
      navigateProtected("explore");
    });
  };

  const handleExploreLocality = (locId: string) => {
    setExploreQuery("");
    setExploreLocalityId(locId);
    navigateProtected("explore");
  };

  const handleManualSearchFromWelcome = (q: string) => {
    setExploreLocalityId(null);
    setExploreQuery(q);
    navigateProtected("explore");
  };

  const handlePresetChange = (name: string) => {
    setPresetName(name);
    if (name !== "Custom" && presets[name]) {
      setWeights({ ...presets[name] });
    }
  };

  const handleOccupy = async (lotId: number) => {
    try {
      const updated = await api.occupySlot(lotId, vehicleType, 1);
      pushToast("success", `Reserved 1 ${vehicleType.toUpperCase()} slot at ${updated.name}.`);
      await runRecommendationCycle({ persist: false, overrideActiveLotId: lotId });
    } catch (err) {
      pushToast("error", err instanceof Error ? err.message : "Could not reserve slot.");
    }
  };

  const handleSimulateFull = async (lotId: number) => {
    try {
      const updated = await api.simulateLotFull(lotId);
      pushToast("info", `${updated.name} reached 100% capacity — triggering AI re-plan.`);
      await runRecommendationCycle({ persist: false, overrideActiveLotId: lotId });
    } catch (err) {
      pushToast("error", err instanceof Error ? err.message : "Simulation failed.");
    }
  };

  const handleFeedback = async (payload: {
    rec_id: number;
    rating: number;
    accepted: boolean;
    comment: string;
  }) => {
    await api.submitFeedback(payload);
    pushToast("success", "Feedback saved! Utility adjustments applied for future scoring.");
    await refreshStaticAndSummary();
  };

  const handleUpdateLot = async (
    lotId: number,
    payload: { occupied_slots: number; is_open: boolean; price_per_hour: number },
  ) => {
    await api.updateLot(lotId, payload);
    pushToast("success", `Updated parking lot #${lotId} in SQLite.`);
    await runRecommendationCycle({ persist: false });
  };

  const handleCreateLot = async (payload: LotCreatePayload) => {
    const created = await api.createLot(payload);
    pushToast("success", `Registered ${created.name} (${created.area}).`);
    await refreshStaticAndSummary();
    await runRecommendationCycle({ persist: false });
  };

  const handleDeleteLot = async (lotId: number) => {
    await api.deleteLot(lotId);
    pushToast("info", `Removed parking lot #${lotId}.`);
    await runRecommendationCycle({ persist: false });
  };

  const requestReservation = (target: PendingBookingDraft, returnView: AppView) => {
    if (!authSession || !authToken) {
      setPendingBooking(target);
      setIntendedView(returnView);
      setRedirectNotice("Please log in or sign up to confirm your parking reservation.");
      return;
    }
    setReserveTarget(target);
  };

  const handleOpenReserveFacility = (
    fac: DiscoveredFacility,
    preselectedSlotId?: number | null,
  ) => {
    requestReservation(
      {
        placeId: fac.place_id,
        distanceLabel: fac.route
          ? `${(fac.route.distance_m / 1000).toFixed(2)} km`
          : `${fac.straight_distance_m} m`,
        etaLabel: fac.route ? `${fac.route.eta_minutes} min ETA` : undefined,
        selectedSlotId: preselectedSlotId ?? null,
        facilityMeta: {
          name: fac.name,
          address: fac.address,
          area: fac.locality || "Bengaluru",
          latitude: fac.latitude,
          longitude: fac.longitude,
          facilityType: fac.facility_type,
          pricePerHour: fac.price_per_hour,
        },
      },
      "explore",
    );
  };

  const handleBookingDirections = (b: BookingRecord) => {
    setConfirmedBooking(null);
    setExploreQuery("");
    setExploreLocalityId(null);
    navigateProtected("explore");
    const url = `https://www.google.com/maps/dir/?api=1&destination=${b.facility_latitude},${b.facility_longitude}`;
    window.open(url, "_blank", "noopener,noreferrer");
  };

  const handleCancelBooking = async (bookingId: string) => {
    if (!authToken) return;
    try {
      await api.cancelBookingJwt(bookingId, authToken);
      pushToast("info", `Reservation ${bookingId} cancelled and slot availability restored.`);
      setRefreshSignal((s) => s + 1);
      await refreshBookings();
      await runRecommendationCycle({ persist: false });
    } catch (err) {
      pushToast("error", err instanceof Error ? err.message : "Could not cancel reservation.");
    }
  };

  if (authVerifying) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#04070f] text-slate-300">
        <div className="space-y-2 text-center">
          <div className="mx-auto h-8 w-8 animate-spin rounded-full border-2 border-cyan-400 border-t-transparent" />
          <p className="text-xs tracking-wide text-slate-400">Verifying ParkSmart AI session...</p>
        </div>
      </div>
    );
  }

  if (!authSession || !currentUser || !authToken) {
    return (
      <AuthPortal
        redirectNotice={redirectNotice}
        onAuthenticated={handleAuthenticated}
      />
    );
  }

  return (
    <div className="asphalt-grid min-h-screen text-slate-100">
      <Navbar
        activeView={activeView}
        onNavigate={navigateProtected}
        health={health}
        currentUser={currentUser}
        onLogout={() => void handleLogout()}
        wsConnected={wsConnected}
      />

      <main className="mx-auto max-w-7xl px-4 pt-6 sm:px-6">
        <AnimatePresence mode="wait">
          <motion.div
            key={activeView}
            initial={{ opacity: 0, y: 8 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -8 }}
            transition={{ duration: 0.2 }}
          >
            {activeView === "landing" && (
              <LandingHero
                onNavigate={navigateProtected}
                health={health}
                analytics={analytics}
                zones={zones}
                geoStatus={geo.status}
                geoCoords={geo.coords}
                geoError={geo.errorMessage}
                onUseCurrentLocation={handleUseLocationFromWelcome}
                onExploreLocality={handleExploreLocality}
                onManualSearch={handleManualSearchFromWelcome}
              />
            )}

            {activeView === "explore" && (
              <ExploreBengaluru
                zones={zones}
                initialLocalityId={exploreLocalityId}
                initialQuery={exploreQuery}
                userCoords={geo.coords}
                geoStatus={geo.status}
                geoError={geo.errorMessage}
                watchingGps={geo.watching}
                refreshSignal={refreshSignal}
                onRequestLocation={geo.requestLocation}
                onToggleWatch={() => geo.toggleWatch()}
                onReserveFacility={handleOpenReserveFacility}
                onNotify={pushToast}
              />
            )}

            {activeView === "dashboard" && (
              <DriverDashboard
                lots={lots}
                areas={areas}
                presets={presets}
                recommendation={recommendation}
                loading={loading}
                area={area}
                vehicleType={vehicleType}
                presetName={presetName}
                weights={weights}
                maxDistance={maxDistance}
                maxPrice={maxPrice}
                simTimeEnabled={simTimeEnabled}
                simHour={simHour}
                simWeekend={simWeekend}
                onAreaChange={setArea}
                onVehicleChange={setVehicleType}
                onPresetChange={handlePresetChange}
                onWeightsChange={setWeights}
                onMaxDistanceChange={setMaxDistance}
                onMaxPriceChange={setMaxPrice}
                onSimTimeToggle={setSimTimeEnabled}
                onSimHourChange={setSimHour}
                onSimWeekendChange={setSimWeekend}
                onRunAgent={() => void runRecommendationCycle({ persist: true })}
                onOccupy={(id) => void handleOccupy(id)}
                onSimulateFull={(id) => void handleSimulateFull(id)}
                onSubmitFeedback={handleFeedback}
                onOpenFullMap={() => navigateProtected("explore")}
                onReserveLot={(lotId, _name, distM) =>
                  requestReservation(
                    {
                      placeId: `sqlite_lot:${lotId}`,
                      distanceLabel: `${distM} m`,
                    },
                    "dashboard",
                  )
                }
              />
            )}

            {activeView === "bookings" && (
              <MyBookingsView
                bookings={myBookings}
                currentUser={currentUser}
                loading={bookingsLoading}
                onRefresh={() => void refreshBookings()}
                onViewQr={(b) => setConfirmedBooking(b)}
                onGetDirections={handleBookingDirections}
                onCancelBooking={handleCancelBooking}
                onGoExplore={() => navigateProtected("explore")}
              />
            )}

            {activeView === "map" && (
              <ParkingMap
                lots={lots}
                ranked={recommendation?.ranked ?? []}
                bestLotId={recommendation?.best?.lot.lot_id ?? null}
                areas={areas}
                selectedArea={area}
                onAreaChange={setArea}
                onOccupy={(id) => void handleOccupy(id)}
                onSimulateFull={(id) => void handleSimulateFull(id)}
                onReserveLot={(lotId, _name, distM) =>
                  requestReservation(
                    {
                      placeId: `sqlite_lot:${lotId}`,
                      distanceLabel: `${distM} m`,
                    },
                    "map",
                  )
                }
              />
            )}

            {activeView === "admin" && (
              <AdminDashboard
                lots={lots}
                analytics={analytics}
                loading={loading}
                currentUser={currentUser}
                authToken={authToken}
                wsConnected={wsConnected}
                refreshSignal={refreshSignal}
                onAuthExpired={() =>
                  clearAuthSession("Your administrator session expired. Please sign in again.")
                }
                onNotify={pushToast}
                onReservationChanged={() => {
                  setRefreshSignal((s) => s + 1);
                  void refreshBookings();
                  void runRecommendationCycle({ persist: false });
                }}
                onUpdateLot={handleUpdateLot}
                onCreateLot={handleCreateLot}
                onDeleteLot={handleDeleteLot}
              />
            )}

            {activeView === "history" && <HistoryView history={history} />}

            {activeView === "profile" && (
              <ProfileView
                user={currentUser}
                authToken={authToken}
                onUserUpdated={(updatedUser) => {
                  const nextSession = { ...authSession, user: updatedUser };
                  const useLocal = Boolean(window.localStorage.getItem(AUTH_STORAGE_KEY));
                  saveStoredAuth(nextSession, useLocal);
                  setAuthSession(nextSession);
                }}
                onGoBookings={() => navigateProtected("bookings")}
                onLogout={() => void handleLogout()}
                onNotify={pushToast}
              />
            )}
          </motion.div>
        </AnimatePresence>
      </main>

      {/* Interactive Slot Selection & Quick Booking Modal */}
      {reserveTarget && (
        <ReservationModal
          placeId={reserveTarget.placeId}
          distanceLabel={reserveTarget.distanceLabel}
          etaLabel={reserveTarget.etaLabel}
          initialDraft={reserveTarget}
          currentUser={currentUser}
          authToken={authToken}
          initialVehicleType={vehicleType}
          refreshSignal={refreshSignal}
          onClose={() => setReserveTarget(null)}
          onRequireAuth={(draft) => {
            setPendingBooking(draft);
            setReserveTarget(null);
            clearAuthSession("Please sign in to confirm your reservation.");
          }}
          onBooked={(booking) => {
            setReserveTarget(null);
            setConfirmedBooking(booking);
            setMyBookings((prev) => [
              booking,
              ...prev.filter((b) => b.booking_id !== booking.booking_id),
            ]);
            setRefreshSignal((s) => s + 1);
            pushToast(
              "success",
              `Reservation ${booking.booking_id} confirmed for Slot ${booking.slot_number}.`,
            );
            void refreshBookings();
            void runRecommendationCycle({ persist: false });
          }}
        />
      )}

      {/* QR Booking Confirmation Modal */}
      {confirmedBooking && (
        <BookingConfirmationModal
          booking={confirmedBooking}
          onClose={() => setConfirmedBooking(null)}
          onGetDirections={handleBookingDirections}
          onGoToMyBookings={() => {
            setConfirmedBooking(null);
            navigateProtected("bookings");
          }}
        />
      )}

      {/* Toast Stack */}
      <div className="fixed bottom-4 right-4 z-50 flex max-w-sm flex-col gap-2">
        <AnimatePresence>
          {toasts.map((toast) => (
            <motion.div
              key={toast.id}
              initial={{ opacity: 0, x: 24 }}
              animate={{ opacity: 1, x: 0 }}
              exit={{ opacity: 0, x: 24 }}
              className={`flex items-start gap-2.5 rounded-xl border px-4 py-3 text-xs shadow-2xl backdrop-blur-lg ${
                toast.kind === "success"
                  ? "border-emerald-500/40 bg-emerald-950/90 text-emerald-100"
                  : toast.kind === "error"
                    ? "border-rose-500/40 bg-rose-950/90 text-rose-100"
                    : "border-cyan-500/40 bg-slate-900/95 text-cyan-100"
              }`}
            >
              {toast.kind === "success" ? (
                <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-400" />
              ) : toast.kind === "error" ? (
                <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-400" />
              ) : (
                <Info className="mt-0.5 h-4 w-4 shrink-0 text-cyan-400" />
              )}
              <span>{toast.text}</span>
            </motion.div>
          ))}
        </AnimatePresence>
      </div>
    </div>
  );
}
