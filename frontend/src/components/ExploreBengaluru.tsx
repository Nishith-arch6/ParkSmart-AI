import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { motion, AnimatePresence } from "framer-motion";
import {
  AlertTriangle,
  Brain,
  Clock,
  ExternalLink,
  Filter,
  Loader2,
  LocateFixed,
  MapPin,
  Navigation,
  RefreshCw,
  Route,
  Search,
  ShieldCheck,
  Sparkles,
  VolumeX,
  X,
} from "lucide-react";
import { SmartParkingMap } from "@/components/SmartParkingMap";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Select, Skeleton } from "@/components/ui/input";
import { api } from "@/lib/api";
import type { GeoCoords, GeoStatus } from "@/hooks/useGeolocation";
import type {
  AvailabilityStatus,
  BengaluruDiscoverResponse,
  BengaluruRecommendResponse,
  BengaluruZoneGroup,
  DiscoveredFacility,
  DrivingRouteResponse,
  VehicleType,
  ViewportBounds,
} from "@/types/parking";

interface ExploreBengaluruProps {
  zones: BengaluruZoneGroup[];
  initialLocalityId: string | null;
  initialQuery: string;
  userCoords: GeoCoords | null;
  geoStatus: GeoStatus;
  geoError: string | null;
  watchingGps: boolean;
  refreshSignal?: number;
  onRequestLocation: (onLocated?: (c: GeoCoords) => void) => void;
  onToggleWatch: () => void;
  onReserveFacility: (fac: DiscoveredFacility, preselectedSlotId?: number | null) => void;
  onNotify: (kind: "success" | "error" | "info", text: string) => void;
}

const FACILITY_TYPE_FILTERS = [
  "All Types",
  "Quiet Inner-Road Street Parking",
  "Commercial / Mall Garage",
  "Multi-Level Parking Structure",
  "Transit / Metro Parking",
  "EV Charging & Parking",
  "Hospital Parking",
  "Public Parking Facility",
  "Managed Smart Facility (Simulated / Manual)",
];

function availabilityBadgeVariant(
  status: string,
): "low" | "default" | "medium" | "high" | "slate" {
  if (status === "VERIFIED LIVE") return "low";
  if (status === "RECENTLY UPDATED") return "default";
  if (status === "FULL") return "high";
  return "slate";
}

function demandBadgeVariant(level?: string): "low" | "medium" | "high" | "slate" {
  if (level === "Low") return "low";
  if (level === "Medium") return "medium";
  if (level === "High") return "high";
  return "slate";
}

export function ExploreBengaluru({
  zones,
  initialLocalityId,
  initialQuery,
  userCoords,
  geoStatus,
  geoError,
  watchingGps,
  refreshSignal = 0,
  onRequestLocation,
  onToggleWatch,
  onReserveFacility,
  onNotify,
}: ExploreBengaluruProps) {
  const [selectedZone, setSelectedZone] = useState<string>("ALL");
  const [selectedLocalityId, setSelectedLocalityId] = useState<string | null>(initialLocalityId);
  const [searchQuery, setSearchQuery] = useState(initialQuery);
  const [radiusM, setRadiusM] = useState(1800);
  const [vehicleType, setVehicleType] = useState<VehicleType>("car");
  const [facilityTypeFilter, setFacilityTypeFilter] = useState("All Types");
  const [preferQuietRoads, setPreferQuietRoads] = useState(true);
  const [page, setPage] = useState(1);

  const [center, setCenter] = useState<{ latitude: number; longitude: number }>({
    latitude: 12.9756,
    longitude: 77.6066,
  });
  const [discovery, setDiscovery] = useState<BengaluruDiscoverResponse | null>(null);
  const [facilities, setFacilities] = useState<DiscoveredFacility[]>([]);
  const [aiResult, setAiResult] = useState<BengaluruRecommendResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [selectedParkingId, setSelectedParkingId] = useState<string | null>(null);
  const [activeAiPlaceId, setActiveAiPlaceId] = useState<string | null>(null);
  const [activeRoute, setActiveRoute] = useState<DrivingRouteResponse | null>(null);
  const [routeLoading, setRouteLoading] = useState(false);
  const [startLocalityId, setStartLocalityId] = useState<string>("gps");

  const cardRefs = useRef<Record<string, HTMLDivElement | null>>({});
  const selectionSourceRef = useRef<"map" | "list" | null>(null);

  // Manual availability report modal/inline drawer state
  const [editingPlaceId, setEditingPlaceId] = useState<string | null>(null);
  const [reportStatus, setReportStatus] = useState<AvailabilityStatus>("RECENTLY UPDATED");
  const [reportAvail, setReportAvail] = useState<string>("12");
  const [reportTotal, setReportTotal] = useState<string>("60");
  const [reportPrice, setReportPrice] = useState<string>("");

  const allLocalities = useMemo(() => zones.flatMap((z) => z.localities), [zones]);
  const visibleLocalities = useMemo(() => {
    if (selectedZone === "ALL") return allLocalities;
    return allLocalities.filter((l) => l.zone === selectedZone);
  }, [allLocalities, selectedZone]);

  // Preserve selection if selected facility stays in filtered results; clear safely otherwise
  useEffect(() => {
    if (!selectedParkingId) return;
    const stillPresent = facilities.some((f) => f.place_id === selectedParkingId);
    if (!stillPresent) {
      setSelectedParkingId(null);
      setActiveRoute(null);
    }
  }, [facilities, selectedParkingId]);

  const handleSelectParking = useCallback((placeId: string, source: "map" | "list") => {
    selectionSourceRef.current = source;
    setSelectedParkingId(placeId);
    const el = cardRefs.current[placeId];
    if (el) {
      el.scrollIntoView({ behavior: "smooth", block: "nearest" });
    }
  }, []);

  const resolveOrigin = useCallback((): {
    lat: number;
    lon: number;
    label: string;
  } => {
    if (startLocalityId === "gps" && userCoords) {
      return {
        lat: userCoords.latitude,
        lon: userCoords.longitude,
        label: "Your Current GPS Location",
      };
    }
    const picked = allLocalities.find((l) => l.id === startLocalityId);
    if (picked) {
      return {
        lat: picked.latitude,
        lon: picked.longitude,
        label: `${picked.name}, Bengaluru`,
      };
    }
    if (userCoords) {
      return {
        lat: userCoords.latitude,
        lon: userCoords.longitude,
        label: "Your Current GPS Location",
      };
    }
    return {
      lat: center.latitude,
      lon: center.longitude,
      label: `${discovery?.locality ?? "Bengaluru"} Search Center`,
    };
  }, [allLocalities, center.latitude, center.longitude, discovery?.locality, startLocalityId, userCoords]);

  const handleRequestDirections = useCallback(
    async (fac: DiscoveredFacility) => {
      handleSelectParking(fac.place_id, "list");
      const origin = resolveOrigin();
      setRouteLoading(true);
      try {
        const routeRes = await api.getDrivingRoute({
          origin_lat: origin.lat,
          origin_lon: origin.lon,
          dest_lat: fac.latitude,
          dest_lon: fac.longitude,
          place_id: fac.place_id,
          origin_label: origin.label,
        });
        setActiveRoute(routeRes);
        onNotify(
          "success",
          `Route to ${fac.name}: ${(routeRes.distance_m / 1000).toFixed(2)} km (${routeRes.eta_minutes} min).`,
        );
      } catch (err) {
        onNotify("error", err instanceof Error ? err.message : "Could not calculate driving route.");
      } finally {
        setRouteLoading(false);
      }
    },
    [handleSelectParking, onNotify, resolveOrigin],
  );

  const runDiscoveryAndAi = useCallback(
    async (opts?: {
      lat?: number | null;
      lon?: number | null;
      localityId?: string | null;
      query?: string | null;
      bounds?: ViewportBounds | null;
      nextPage?: number;
      append?: boolean;
      overrideActivePlaceId?: string | null;
    }) => {
      setLoading(true);
      const targetPage = opts?.nextPage ?? 1;
      try {
        const discRes = await api.discoverBengaluru({
          latitude: opts?.lat,
          longitude: opts?.lon,
          user_latitude: userCoords?.latitude ?? null,
          user_longitude: userCoords?.longitude ?? null,
          locality_id: opts?.localityId !== undefined ? opts.localityId : selectedLocalityId,
          query: opts?.query !== undefined ? opts.query : searchQuery || null,
          radius_m: radiusM,
          bounds: opts?.bounds ?? null,
          vehicle_type: vehicleType,
          facility_type: facilityTypeFilter,
          prefer_quiet_roads: preferQuietRoads,
          page: targetPage,
          page_size: 16,
        });

        setDiscovery(discRes);
        setCenter(discRes.center);
        setPage(targetPage);
        setFacilities((prev) =>
          opts?.append ? [...prev, ...discRes.facilities] : discRes.facilities,
        );

        const recRes = await api.recommendBengaluru({
          latitude: discRes.center.latitude,
          longitude: discRes.center.longitude,
          user_latitude: userCoords?.latitude ?? discRes.center.latitude,
          user_longitude: userCoords?.longitude ?? discRes.center.longitude,
          locality_id: opts?.localityId !== undefined ? opts.localityId : selectedLocalityId,
          query: opts?.query !== undefined ? opts.query : searchQuery || null,
          radius_m: Math.max(radiusM, 2200),
          vehicle_type: vehicleType,
          facility_type: facilityTypeFilter,
          prefer_quiet_roads: preferQuietRoads,
          max_distance: Math.max(radiusM * 1.8, 3500),
          top_k: 6,
          active_place_id:
            opts?.overrideActivePlaceId !== undefined
              ? opts.overrideActivePlaceId
              : activeAiPlaceId,
        });
        setAiResult(recRes);
        if (recRes.best) {
          setActiveAiPlaceId(recRes.best.facility.place_id);
        }
        if (recRes.replan_notice) {
          onNotify("info", recRes.replan_notice);
        }
      } catch (err) {
        onNotify("error", err instanceof Error ? err.message : "Bengaluru discovery failed.");
      } finally {
        setLoading(false);
      }
    },
    [
      activeAiPlaceId,
      facilityTypeFilter,
      onNotify,
      preferQuietRoads,
      radiusM,
      searchQuery,
      selectedLocalityId,
      userCoords?.latitude,
      userCoords?.longitude,
      vehicleType,
    ],
  );

  useEffect(() => {
    if (refreshSignal > 0) {
      void runDiscoveryAndAi({
        lat: center.latitude,
        lon: center.longitude,
      });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [refreshSignal]);
  useEffect(() => {
    if (initialLocalityId) {
      setSelectedLocalityId(initialLocalityId);
      const loc = allLocalities.find((l) => l.id === initialLocalityId);
      if (loc) {
        setSelectedZone(loc.zone);
        setRadiusM(loc.default_radius_m);
      }
      void runDiscoveryAndAi({ localityId: initialLocalityId, query: null });
    } else if (initialQuery) {
      setSearchQuery(initialQuery);
      void runDiscoveryAndAi({ localityId: null, query: initialQuery });
    } else if (userCoords) {
      void runDiscoveryAndAi({
        lat: userCoords.latitude,
        lon: userCoords.longitude,
        localityId: null,
        query: null,
      });
    } else {
      void runDiscoveryAndAi({ localityId: "mg-road", query: null });
    }
    // Run only when explicit navigation props change
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [initialLocalityId, initialQuery]);

  const handleSelectLocality = (locId: string) => {
    const loc = allLocalities.find((l) => l.id === locId);
    setSelectedLocalityId(locId);
    setSearchQuery("");
    const nextRad = loc ? loc.default_radius_m : radiusM;
    if (loc) setRadiusM(nextRad);
    void runDiscoveryAndAi({
      lat: loc?.latitude ?? null,
      lon: loc?.longitude ?? null,
      localityId: locId,
      query: null,
      nextPage: 1,
    });
  };

  const handleUseMyLocation = () => {
    onRequestLocation((c) => {
      setSelectedLocalityId(null);
      setSearchQuery("");
      void runDiscoveryAndAi({
        lat: c.latitude,
        lon: c.longitude,
        localityId: null,
        query: null,
        nextPage: 1,
      });
    });
  };

  const handleSearchSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    setSelectedLocalityId(null);
    void runDiscoveryAndAi({
      lat: null,
      lon: null,
      localityId: null,
      query: searchQuery.trim() || null,
      nextPage: 1,
    });
  };

  const handleViewportSearch = useCallback(
    (nextCenter: { latitude: number; longitude: number }, bounds: ViewportBounds) => {
      setSelectedLocalityId(null);
      void runDiscoveryAndAi({
        lat: nextCenter.latitude,
        lon: nextCenter.longitude,
        localityId: null,
        bounds,
        nextPage: 1,
      });
    },
    [runDiscoveryAndAi],
  );

  const handleSubmitAvailability = async (placeId: string) => {
    const availNum =
      reportStatus === "FULL"
        ? 0
        : reportStatus === "UNKNOWN"
          ? null
          : reportAvail.trim()
            ? Number(reportAvail)
            : null;
    const totalNum =
      reportStatus === "UNKNOWN"
        ? null
        : reportTotal.trim()
          ? Number(reportTotal)
          : null;
    const priceNum = reportPrice.trim() ? Number(reportPrice) : null;

    try {
      await api.updateFacilityAvailability({
        place_id: placeId,
        availability_status: reportStatus,
        available_slots: availNum,
        total_slots: totalNum,
        price_per_hour: priceNum,
      });
      setEditingPlaceId(null);
      onNotify("success", `Updated availability status to ${reportStatus}.`);
      await runDiscoveryAndAi({
        lat: center.latitude,
        lon: center.longitude,
        overrideActivePlaceId: activeAiPlaceId,
      });
    } catch (err) {
      onNotify("error", err instanceof Error ? err.message : "Could not update availability.");
    }
  };

  return (
    <div className="space-y-6 pb-14">
      {/* Header + GPS Trigger */}
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <Badge variant="default">Bengaluru Discovery Engine</Badge>
            {discovery && (
              <Badge variant="slate">
                {discovery.grid_cells_searched} Grid Cells ·{" "}
                {discovery.provider === "google_places_new"
                  ? "Google Places (New)"
                  : discovery.provider === "osm_overpass"
                    ? "OSM Overpass"
                    : "Cached"}{" "}
                {discovery.cache_hit ? "(Cached)" : ""}
              </Badge>
            )}
          </div>
          <h1 className="mt-2 font-display text-2xl font-bold text-white sm:text-3xl">
            Explore Bengaluru Parking
          </h1>
          <p className="text-sm text-slate-400">
            Grid-based parking discovery across 7 zones &amp; 28 localities with transparent live vs.
            unknown availability.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Button onClick={handleUseMyLocation} disabled={geoStatus === "locating"}>
            {geoStatus === "locating" ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              <LocateFixed className="h-4 w-4" />
            )}
            Use My Current Location
          </Button>
          <Button
            variant="outline"
            onClick={() =>
              void runDiscoveryAndAi({
                lat: center.latitude,
                lon: center.longitude,
              })
            }
            disabled={loading}
          >
            <RefreshCw className={`h-4 w-4 ${loading ? "animate-spin" : ""}`} />
            Refresh Area
          </Button>
        </div>
      </div>

      {/* Geolocation Error / Fallback Banner */}
      {geoError && (
        <div className="flex items-start gap-3 rounded-2xl border border-amber-500/40 bg-amber-500/10 p-3.5 text-xs text-amber-200">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-400" />
          <div>
            <p className="font-semibold text-amber-300">Location Access Notice</p>
            <p className="mt-0.5">{geoError}</p>
          </div>
        </div>
      )}

      {/* Search, Locality, Radius, Vehicle & Facility Filters */}
      <Card>
        <CardContent className="space-y-4 p-5">
          <div className="grid gap-3 lg:grid-cols-12">
            <form onSubmit={handleSearchSubmit} className="flex gap-2 lg:col-span-5">
              <div className="relative flex-1">
                <Search className="absolute left-3 top-3 h-4 w-4 text-slate-500" />
                <Input
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  placeholder="Search landmark, street, mall or metro..."
                  className="pl-9"
                />
              </div>
              <Button type="submit" variant="secondary">
                Search
              </Button>
            </form>

            <div className="lg:col-span-2">
              <Select
                value={vehicleType}
                onChange={(e) => setVehicleType(e.target.value as VehicleType)}
              >
                <option value="car">Car</option>
                <option value="bike">2-Wheeler</option>
                <option value="ev">EV</option>
                <option value="suv">SUV</option>
              </Select>
            </div>

            <div className="lg:col-span-3">
              <Select
                value={facilityTypeFilter}
                onChange={(e) => setFacilityTypeFilter(e.target.value)}
              >
                {FACILITY_TYPE_FILTERS.map((ft) => (
                  <option key={ft} value={ft}>
                    {ft}
                  </option>
                ))}
              </Select>
            </div>

            <div className="flex flex-col justify-center lg:col-span-2">
              <div className="flex justify-between text-[11px] text-slate-400">
                <span>Radius</span>
                <span className="font-mono text-cyan-300">{(radiusM / 1000).toFixed(1)} km</span>
              </div>
              <input
                type="range"
                min={500}
                max={4500}
                step={250}
                value={radiusM}
                onChange={(e) => setRadiusM(Number(e.target.value))}
                className="parksmart-slider w-full"
              />
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-teal-500/25 bg-teal-500/5 px-3.5 py-2.5 text-xs">
            <div className="flex items-center gap-2 text-teal-200">
              <VolumeX className="h-4 w-4 shrink-0 text-teal-400" />
              <span>
                <strong>Quiet &amp; Safe Inner-Road Priority:</strong> Prefers calm residential cross
                roads &amp; sheltered off-street bays away from noisy main arterial roads.
              </span>
            </div>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => {
                  const next = !preferQuietRoads;
                  setPreferQuietRoads(next);
                  void runDiscoveryAndAi({
                    lat: center.latitude,
                    lon: center.longitude,
                  });
                }}
                className={`rounded-lg border px-3 py-1 font-semibold transition-colors ${
                  preferQuietRoads
                    ? "border-teal-400 bg-teal-500/25 text-teal-200"
                    : "border-slate-700 bg-slate-900 text-slate-400"
                }`}
              >
                {preferQuietRoads ? "Quiet Roads: ON" : "Quiet Roads: OFF"}
              </button>
              <button
                type="button"
                onClick={() =>
                  setFacilityTypeFilter(
                    facilityTypeFilter === "Quiet Inner-Road Street Parking"
                      ? "All Types"
                      : "Quiet Inner-Road Street Parking",
                  )
                }
                className={`rounded-lg border px-3 py-1 font-medium transition-colors ${
                  facilityTypeFilter === "Quiet Inner-Road Street Parking"
                    ? "border-cyan-400 bg-cyan-500/20 text-cyan-200"
                    : "border-slate-700 bg-slate-900 text-slate-300 hover:border-teal-500/40"
                }`}
              >
                {facilityTypeFilter === "Quiet Inner-Road Street Parking"
                  ? "Showing Quiet Roads Only"
                  : "Quiet Side Roads Only"}
              </button>
            </div>
          </div>

          {/* Zone Tabs + Localities */}
          <div className="space-y-2.5 border-t border-slate-800/80 pt-3">
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="mr-1 flex items-center gap-1 text-xs font-semibold text-slate-400">
                <Filter className="h-3.5 w-3.5 text-cyan-400" /> Zones:
              </span>
              <button
                type="button"
                onClick={() => setSelectedZone("ALL")}
                className={`rounded-lg px-2.5 py-1 text-xs font-medium ${
                  selectedZone === "ALL"
                    ? "bg-cyan-500/20 text-cyan-300 ring-1 ring-cyan-500/40"
                    : "bg-slate-950/70 text-slate-400 hover:text-white"
                }`}
              >
                All (28)
              </button>
              {zones.map((z) => (
                <button
                  key={z.zone}
                  type="button"
                  onClick={() => setSelectedZone(z.zone)}
                  className={`rounded-lg px-2.5 py-1 text-xs font-medium ${
                    selectedZone === z.zone
                      ? "bg-cyan-500/20 text-cyan-300 ring-1 ring-cyan-500/40"
                      : "bg-slate-950/70 text-slate-400 hover:text-white"
                  }`}
                >
                  {z.zone}
                </button>
              ))}
            </div>

            <div className="flex flex-wrap gap-1.5">
              {visibleLocalities.map((loc) => (
                <button
                  key={loc.id}
                  type="button"
                  onClick={() => handleSelectLocality(loc.id)}
                  className={`rounded-lg border px-2.5 py-1 text-xs transition-all ${
                    selectedLocalityId === loc.id
                      ? "border-cyan-400 bg-cyan-500/20 font-semibold text-cyan-200"
                      : "border-slate-800 bg-slate-950/70 text-slate-300 hover:border-slate-700"
                  }`}
                >
                  {loc.name}
                </button>
              ))}
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-800/90 bg-slate-950/75 px-3.5 py-2.5 text-xs">
            <div className="flex items-center gap-2 text-slate-300">
              <Route className="h-4 w-4 shrink-0 text-cyan-400" />
              <span>
                <strong>Directions Starting Point:</strong>{" "}
                {userCoords && startLocalityId === "gps"
                  ? `GPS (${userCoords.latitude.toFixed(4)}, ${userCoords.longitude.toFixed(4)})`
                  : "Pick a starting point if GPS is unavailable"}
              </span>
            </div>
            <div className="w-full sm:w-64">
              <Select
                value={startLocalityId}
                onChange={(e) => setStartLocalityId(e.target.value)}
              >
                <option value="gps">
                  {userCoords ? "My Current GPS Location" : "Current Search Area Center"}
                </option>
                {allLocalities.map((loc) => (
                  <option key={loc.id} value={loc.id}>
                    Start: {loc.name} ({loc.zone})
                  </option>
                ))}
              </Select>
            </div>
          </div>

          {discovery && discovery.warnings.length > 0 && (
            <div className="rounded-xl border border-slate-800 bg-slate-950/70 px-3 py-2 text-[11px] text-slate-300">
              {discovery.warnings.join(" ")}
            </div>
          )}
        </CardContent>
      </Card>

      {/* Re-plan Notice */}
      <AnimatePresence>
        {aiResult?.replan_notice && (
          <motion.div
            initial={{ opacity: 0, y: -8 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -8 }}
            className="flex items-start gap-3 rounded-2xl border border-amber-500/40 bg-amber-500/10 p-4 text-sm text-amber-200"
          >
            <RefreshCw className="mt-0.5 h-5 w-5 shrink-0 text-amber-400" />
            <div>
              <p className="font-semibold text-amber-300">AI Alternative Promoted</p>
              <p>{aiResult.replan_notice}</p>
            </div>
          </motion.div>
        )}
      </AnimatePresence>

      {/* AI Top Pick + Alternatives Strip */}
      {aiResult?.best && (
        <Card className="border-cyan-500/40 bg-gradient-to-r from-slate-900/95 via-slate-900/90 to-cyan-950/35">
          <CardHeader className="pb-3">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="space-y-1">
                <div className="flex flex-wrap items-center gap-2">
                  <Badge variant="default">
                    <Sparkles className="h-3 w-3" />
                    AI Recommended Pick (#1)
                  </Badge>
                  <Badge variant={availabilityBadgeVariant(aiResult.best.facility.availability_status)}>
                    {aiResult.best.facility.availability_status}
                  </Badge>
                  <Badge variant={demandBadgeVariant(aiResult.best.demand.level)}>
                    <Brain className="h-3 w-3" />
                    {aiResult.best.demand.level} Demand
                  </Badge>
                </div>
                <CardTitle className="text-xl text-white">
                  {aiResult.best.facility.name}
                </CardTitle>
                <CardDescription>
                  {aiResult.best.facility.address}
                  {aiResult.best.facility.noise_level && (
                    <span className="ml-2 inline-block rounded bg-teal-500/15 px-2 py-0.5 text-[11px] font-medium text-teal-300">
                      {aiResult.best.facility.noise_level}
                    </span>
                  )}
                </CardDescription>
                {aiResult.best.facility.safety_note && (
                  <p className="text-xs text-teal-200/80">
                    Safe Parking Note: {aiResult.best.facility.safety_note}
                  </p>
                )}
              </div>

              <div className="flex items-center gap-4">
                <div className="text-right">
                  <p className="text-[11px] uppercase tracking-wider text-slate-400">
                    Road Distance &amp; ETA
                  </p>
                  <p className="font-display text-lg font-bold text-emerald-300">
                    {(aiResult.best.route.distance_m / 1000).toFixed(2)} km ·{" "}
                    {aiResult.best.route.eta_minutes} min
                  </p>
                  <p className="text-[11px] text-slate-500">
                    {aiResult.best.route.traffic_aware ? "Traffic-aware" : "Estimated road ETA"}
                  </p>
                </div>
                <div className="rounded-xl border border-cyan-500/35 bg-slate-950/80 px-4 py-2 text-right">
                  <p className="text-[11px] text-slate-400">Utility Score</p>
                  <p className="font-display text-2xl font-bold text-cyan-300">
                    {aiResult.best.score.toFixed(2)}
                  </p>
                </div>
              </div>
            </div>
          </CardHeader>
          <CardContent className="space-y-3">
            <div className="rounded-xl border border-slate-800/80 bg-slate-950/70 px-3.5 py-2.5 font-mono text-xs text-slate-300">
              {aiResult.best.breakdown.explanation}
            </div>
            {aiResult.alternatives.length > 0 && (
              <div className="flex flex-wrap items-center gap-2 text-xs text-slate-300">
                <span className="font-semibold text-slate-400">Alternatives:</span>
                {aiResult.alternatives.slice(0, 3).map((alt) => (
                  <button
                    key={alt.facility.place_id}
                    type="button"
                    onClick={() => handleSelectParking(alt.facility.place_id, "list")}
                    className="rounded-lg border border-slate-800 bg-slate-950/80 px-2.5 py-1 hover:border-cyan-500/40"
                  >
                    #{alt.rank} {alt.facility.name} ({alt.score.toFixed(2)} ·{" "}
                    {alt.route.eta_minutes} min)
                  </button>
                ))}
              </div>
            )}
          </CardContent>
        </Card>
      )}

      {/* Active Driving Route Telemetry Card */}
      <AnimatePresence>
        {activeRoute && (
          <motion.div
            initial={{ opacity: 0, y: -6 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -6 }}
            className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-cyan-500/45 bg-cyan-950/35 px-4 py-3 text-xs shadow-lg"
          >
            <div className="flex items-center gap-3">
              <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-cyan-500/20 text-cyan-300">
                <Route className="h-5 w-5" />
              </div>
              <div>
                <p className="font-semibold text-white">
                  Active Driving Route from {activeRoute.origin_label}
                </p>
                <p className="text-slate-300">
                  Distance:{" "}
                  <strong className="text-cyan-300">
                    {(activeRoute.distance_m / 1000).toFixed(2)} km
                  </strong>{" "}
                  · Est. Travel Time:{" "}
                  <strong className="text-emerald-300">{activeRoute.eta_minutes} min</strong> ·{" "}
                  <span className="text-slate-400">
                    {activeRoute.traffic_aware
                      ? "Google Routes Traffic-Aware"
                      : activeRoute.source === "osrm_free_road_network"
                        ? "OSRM Road Network"
                        : "Estimated Road Route"}
                  </span>
                </p>
              </div>
            </div>
            <div className="flex items-center gap-2">
              <a
                href={`https://www.google.com/maps/dir/?api=1&origin=${activeRoute.origin.latitude},${activeRoute.origin.longitude}&destination=${activeRoute.destination.latitude},${activeRoute.destination.longitude}&travelmode=driving`}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1 rounded-lg bg-cyan-500 px-3 py-1.5 font-semibold text-slate-950 hover:bg-cyan-400"
              >
                <ExternalLink className="h-3.5 w-3.5" />
                Open Turn-by-Turn
              </a>
              <Button size="sm" variant="ghost" onClick={() => setActiveRoute(null)}>
                <X className="h-3.5 w-3.5" />
                Clear
              </Button>
            </div>
          </motion.div>
        )}
      </AnimatePresence>

      {/* Synchronized Map + Facility Cards */}
      <div className="grid gap-5 lg:grid-cols-12">
        <div className="lg:col-span-7">
          <SmartParkingMap
            center={center}
            radiusM={radiusM}
            facilities={facilities}
            ranked={aiResult?.ranked ?? []}
            selectedParkingId={selectedParkingId}
            userCoords={userCoords}
            geoStatus={geoStatus}
            watchingGps={watchingGps}
            activeRoute={activeRoute}
            routeLoading={routeLoading}
            refreshSignal={refreshSignal}
            onSelectFacility={handleSelectParking}
            onRequestDirections={(fac) => void handleRequestDirections(fac)}
            onReserveFacility={onReserveFacility}
            onOpenReportAvailability={(fac) => {
              handleSelectParking(fac.place_id, "list");
              setEditingPlaceId(fac.place_id);
            }}
            onRequestLocation={handleUseMyLocation}
            onToggleWatch={() => onToggleWatch()}
            onViewportSearch={handleViewportSearch}
            heightClass="h-[560px]"
          />
        </div>

        <Card className="flex max-h-[615px] flex-col lg:col-span-5">
          <CardHeader className="border-b border-slate-800/80 py-3.5">
            <div className="flex items-center justify-between">
              <CardTitle className="flex items-center gap-2 text-base">
                <MapPin className="h-4 w-4 text-cyan-400" />
                Discovered Facilities ({discovery?.total_discovered ?? facilities.length})
              </CardTitle>
              <span className="font-mono text-[11px] text-slate-400">
                Quota {discovery ? `${discovery.quota_used_today}/${discovery.quota_daily_limit}` : "—"}
              </span>
            </div>
          </CardHeader>

          <CardContent className="flex-1 space-y-3 overflow-y-auto p-4">
            {loading && facilities.length === 0 ? (
              <div className="space-y-3">
                <Skeleton className="h-32 w-full" />
                <Skeleton className="h-32 w-full" />
                <Skeleton className="h-32 w-full" />
              </div>
            ) : facilities.length === 0 ? (
              <div className="py-12 text-center text-sm text-slate-400">
                No parking facilities matched in this cell. Try increasing the radius or selecting
                another Bengaluru locality.
              </div>
            ) : (
              facilities.map((fac) => {
                const rankedMatch = aiResult?.ranked.find(
                  (r) => r.facility.place_id === fac.place_id,
                );
                const isSelected = selectedParkingId === fac.place_id;
                const dirsUrl = `https://www.google.com/maps/dir/?api=1&destination=${fac.latitude},${fac.longitude}`;

                return (
                  <div
                    key={fac.place_id}
                    ref={(el) => {
                      cardRefs.current[fac.place_id] = el;
                    }}
                    onClick={() => handleSelectParking(fac.place_id, "list")}
                    className={`cursor-pointer space-y-2.5 rounded-xl border p-3.5 transition-all ${
                      isSelected
                        ? "border-cyan-400 bg-cyan-500/15 ring-2 ring-cyan-400/40 shadow-lg shadow-cyan-500/15"
                        : "border-slate-800 bg-slate-950/70 hover:border-slate-700"
                    }`}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        <div className="flex flex-wrap items-center gap-1.5">
                          {rankedMatch && (
                            <Badge variant="default">AI #{rankedMatch.rank}</Badge>
                          )}
                          <Badge variant={availabilityBadgeVariant(fac.availability_status)}>
                            {fac.availability_status}
                          </Badge>
                          <Badge variant={demandBadgeVariant(fac.demand?.level)}>
                            {fac.demand?.level ?? "—"} Demand
                          </Badge>
                        </div>
                        <h4 className="mt-1.5 font-display text-sm font-semibold text-white">
                          {fac.name}
                        </h4>
                        <p className="text-xs text-slate-400">{fac.address}</p>
                        {fac.noise_level && (
                          <p className="mt-1 text-[11px] font-medium text-teal-300">
                            {fac.noise_level}
                            {fac.safety_note ? ` · ${fac.safety_note}` : ""}
                          </p>
                        )}
                      </div>
                      {rankedMatch && (
                        <span className="font-mono text-base font-bold text-cyan-300">
                          {rankedMatch.score.toFixed(2)}
                        </span>
                      )}
                    </div>

                    <div className="grid grid-cols-2 gap-2 rounded-lg bg-slate-900/80 p-2 text-xs text-slate-300">
                      <span className="flex items-center gap-1">
                        <Navigation className="h-3 w-3 text-cyan-400" />
                        {fac.route
                          ? `${(fac.route.distance_m / 1000).toFixed(2)} km`
                          : `${fac.straight_distance_m} m`}
                      </span>
                      <span className="flex items-center gap-1">
                        <Clock className="h-3 w-3 text-blue-400" />
                        {fac.route ? `${fac.route.eta_minutes} min ETA` : "—"}
                      </span>
                      <span>Type: {fac.facility_type}</span>
                      <span>
                        Tariff:{" "}
                        {fac.price_verified && fac.price_per_hour !== null
                          ? `₹${fac.price_per_hour}/hr`
                          : "Unverified"}
                      </span>
                      <span>
                        Slots:{" "}
                        {fac.available_slots !== null
                          ? `${fac.available_slots}/${fac.total_slots ?? "?"} free${
                              fac.reserved_slots ? ` (${fac.reserved_slots} reserved)` : ""
                            }`
                          : "Unknown (not fabricated)"}
                      </span>
                      <span className="truncate text-slate-400">
                        Updated: {fac.last_updated.slice(11, 19)} UTC
                      </span>
                    </div>

                    <div className="flex flex-wrap items-center gap-2 pt-0.5">
                      {fac.is_managed ? (
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            handleSelectParking(fac.place_id, "list");
                            onReserveFacility(fac);
                          }}
                          className="inline-flex items-center gap-1 rounded-lg bg-emerald-500 px-3 py-1.5 text-xs font-bold tracking-wide text-slate-950 shadow-sm hover:bg-emerald-400"
                        >
                          BOOK NOW
                        </button>
                      ) : (
                        <span className="inline-flex items-center rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1 text-[11px] font-medium text-slate-300">
                          Online Booking Not Available
                        </span>
                      )}
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          void handleRequestDirections(fac);
                        }}
                        className="inline-flex items-center gap-1 rounded-lg bg-cyan-500 px-2.5 py-1 text-xs font-semibold text-slate-950 hover:bg-cyan-400"
                      >
                        <Navigation className="h-3 w-3" />
                        Directions
                      </button>
                      <a
                        href={dirsUrl}
                        target="_blank"
                        rel="noopener noreferrer"
                        onClick={(e) => e.stopPropagation()}
                        className="inline-flex items-center gap-1 rounded-lg bg-cyan-500/15 px-2.5 py-1 text-xs font-medium text-cyan-300 hover:bg-cyan-500/25"
                      >
                        <ExternalLink className="h-3 w-3" />
                        Google Maps
                      </a>
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          setEditingPlaceId(editingPlaceId === fac.place_id ? null : fac.place_id);
                        }}
                        className="inline-flex items-center gap-1 rounded-lg border border-slate-700 px-2.5 py-1 text-xs text-slate-300 hover:border-cyan-500/40"
                      >
                        <ShieldCheck className="h-3 w-3 text-emerald-400" />
                        Report Availability
                      </button>
                    </div>

                    {editingPlaceId === fac.place_id && (
                      <div
                        onClick={(e) => e.stopPropagation()}
                        className="space-y-2 rounded-xl border border-slate-700 bg-slate-900 p-3 text-xs"
                      >
                        <p className="font-semibold text-white">
                          Update Manual / Verified Availability
                        </p>
                        <div className="grid grid-cols-2 gap-2">
                          <Select
                            value={reportStatus}
                            onChange={(e) => setReportStatus(e.target.value as AvailabilityStatus)}
                          >
                            <option value="RECENTLY UPDATED">RECENTLY UPDATED</option>
                            <option value="VERIFIED LIVE">VERIFIED LIVE</option>
                            <option value="FULL">FULL</option>
                            <option value="UNKNOWN">UNKNOWN</option>
                          </Select>
                          <Input
                            placeholder="Price ₹/hr (optional)"
                            value={reportPrice}
                            onChange={(e) => setReportPrice(e.target.value)}
                          />
                          {reportStatus !== "FULL" && reportStatus !== "UNKNOWN" && (
                            <>
                              <Input
                                type="number"
                                min={0}
                                placeholder="Available slots"
                                value={reportAvail}
                                onChange={(e) => setReportAvail(e.target.value)}
                              />
                              <Input
                                type="number"
                                min={1}
                                placeholder="Total slots"
                                value={reportTotal}
                                onChange={(e) => setReportTotal(e.target.value)}
                              />
                            </>
                          )}
                        </div>
                        <div className="flex gap-2">
                          <Button
                            size="sm"
                            variant="emerald"
                            onClick={() => void handleSubmitAvailability(fac.place_id)}
                          >
                            Save &amp; Re-Plan
                          </Button>
                          <Button
                            size="sm"
                            variant="ghost"
                            onClick={() => setEditingPlaceId(null)}
                          >
                            Cancel
                          </Button>
                        </div>
                      </div>
                    )}
                  </div>
                );
              })
            )}

            {discovery?.has_more && (
              <Button
                variant="outline"
                className="w-full"
                disabled={loading}
                onClick={() =>
                  void runDiscoveryAndAi({
                    lat: center.latitude,
                    lon: center.longitude,
                    nextPage: page + 1,
                    append: true,
                  })
                }
              >
                Load More Facilities
              </Button>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
