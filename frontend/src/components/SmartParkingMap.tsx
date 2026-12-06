import { useEffect, useMemo, useRef, useState } from "react";
import L from "leaflet";
import {
  Circle,
  MapContainer,
  Marker,
  Polyline,
  Popup,
  TileLayer,
  useMap,
  useMapEvents,
} from "react-leaflet";
import {
  Crosshair,
  ExternalLink,
  Loader2,
  LocateFixed,
  MapPin,
  Navigation,
  Radio,
  ShieldAlert,
  X,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import type { GeoCoords, GeoStatus } from "@/hooks/useGeolocation";
import type {
  DiscoveredFacility,
  DrivingRouteResponse,
  ManagedFacilitySlots,
  ParkingSlotItem,
  RankedDiscoveredFacility,
  ViewportBounds,
} from "@/types/parking";

interface SmartParkingMapProps {
  center: { latitude: number; longitude: number };
  radiusM: number;
  facilities: DiscoveredFacility[];
  ranked: RankedDiscoveredFacility[];
  selectedParkingId: string | null;
  userCoords: GeoCoords | null;
  geoStatus: GeoStatus;
  watchingGps: boolean;
  activeRoute: DrivingRouteResponse | null;
  routeLoading: boolean;
  refreshSignal?: number;
  onSelectFacility: (placeId: string, source: "map" | "list") => void;
  onRequestDirections: (facility: DiscoveredFacility) => void;
  onReserveFacility?: (facility: DiscoveredFacility, preselectedSlotId?: number | null) => void;
  onOpenReportAvailability?: (facility: DiscoveredFacility) => void;
  onRequestLocation: () => void;
  onToggleWatch: () => void;
  onViewportSearch: (center: { latitude: number; longitude: number }, bounds: ViewportBounds) => void;
  heightClass?: string;
}

const GOOGLE_MAPS_BROWSER_KEY = import.meta.env.VITE_GOOGLE_MAPS_API_KEY ?? "";

declare global {
  interface Window {
    google?: {
      maps: any;
    };
    gm_authFailure?: () => void;
  }
}

function loadGoogleMapsScript(apiKey: string): Promise<void> {
  if (typeof window === "undefined") return Promise.reject(new Error("No window"));
  if (window.google?.maps) return Promise.resolve();

  const existing = document.getElementById("google-maps-js");
  if (existing) {
    return new Promise((resolve, reject) => {
      existing.addEventListener("load", () => resolve());
      existing.addEventListener("error", () => reject(new Error("Google Maps failed to load")));
    });
  }

  return new Promise((resolve, reject) => {
    const script = document.createElement("script");
    script.id = "google-maps-js";
    script.src = `https://maps.googleapis.com/maps/api/js?key=${encodeURIComponent(apiKey)}&libraries=places`;
    script.async = true;
    script.defer = true;
    script.onload = () => resolve();
    script.onerror = () => reject(new Error("Google Maps script load error"));
    document.head.appendChild(script);
  });
}

/**
 * Exact status-based marker color mapping (never alters actual availability status):
 * - VERIFIED LIVE: green (#10b981)
 * - RECENTLY UPDATED: cyan (#06b6d4)
 * - UNKNOWN: grey (#64748b)
 * - FULL: red (#ef4444)
 */
function statusMarkerColor(status: string): string {
  if (status === "VERIFIED LIVE") return "#10b981";
  if (status === "RECENTLY UPDATED") return "#06b6d4";
  if (status === "FULL") return "#ef4444";
  return "#64748b";
}

function createFacilityDivIcon(opts: {
  rank?: number;
  isSelected: boolean;
  status: string;
  isQuietRoad: boolean;
}) {
  const bg = statusMarkerColor(opts.status);
  const size = opts.isSelected ? 40 : 30;
  const ring = opts.isSelected
    ? "0 0 0 6px rgba(34,211,238,0.45), 0 0 20px rgba(6,182,212,0.85)"
    : "0 4px 12px rgba(0,0,0,0.55)";
  const border = opts.isSelected ? "3px solid #22d3ee" : "2px solid #f8fafc";
  const label = opts.rank
    ? `#${opts.rank}`
    : opts.status === "FULL"
      ? "×"
      : opts.isQuietRoad
        ? "Q"
        : "P";

  return L.divIcon({
    className: "smart-parking-pin",
    html: `<div style="position:relative;width:${size}px;height:${size}px;display:flex;align-items:center;justify-content:center;">
      ${
        opts.isSelected
          ? `<span style="position:absolute;inset:-6px;border-radius:9999px;border:2px solid #22d3ee;opacity:0.75;animation:ping 1.5s cubic-bezier(0,0,0.2,1) infinite;"></span>`
          : ""
      }
      <div style="
        position:relative;
        width:${size}px;
        height:${size}px;
        border-radius:9999px;
        background:${bg};
        color:#020617;
        font-weight:800;
        font-size:${opts.isSelected ? 13 : 11}px;
        display:flex;
        align-items:center;
        justify-content:center;
        border:${border};
        box-shadow:${ring};
      ">${label}</div>
    </div>`,
    iconSize: [size, size],
    iconAnchor: [size / 2, size / 2],
    popupAnchor: [0, -(size / 2)],
  });
}

const USER_LOCATION_ICON = L.divIcon({
  className: "user-gps-pin",
  html: `<div style="
    width: 18px;
    height: 18px;
    border-radius: 9999px;
    background: #38bdf8;
    border: 3px solid #ffffff;
    box-shadow: 0 0 0 8px rgba(56,189,248,0.28);
  "></div>`,
  iconSize: [18, 18],
  iconAnchor: [9, 9],
});

const ROUTE_ORIGIN_ICON = L.divIcon({
  className: "route-origin-pin",
  html: `<div style="
    width: 24px;
    height: 24px;
    border-radius: 9999px;
    background: #f59e0b;
    color: #020617;
    font-weight: 800;
    font-size: 11px;
    display: flex;
    align-items: center;
    justify-content: center;
    border: 2px solid #ffffff;
    box-shadow: 0 0 0 6px rgba(245,158,11,0.3);
  ">A</div>`,
  iconSize: [24, 24],
  iconAnchor: [12, 12],
});

function buildInfoWindowHtml(fac: DiscoveredFacility, scored?: RankedDiscoveredFacility) {
  const priceText =
    fac.price_verified && fac.price_per_hour !== null ? `₹${fac.price_per_hour}/hr` : "Unverified";
  const slotsText =
    fac.available_slots !== null
      ? `${fac.available_slots}/${fac.total_slots ?? "?"} free`
      : "Unknown";
  const distText = fac.route
    ? `${(fac.route.distance_m / 1000).toFixed(2)} km`
    : `${fac.straight_distance_m} m`;
  const etaText = fac.route ? `${fac.route.eta_minutes} min` : "—";
  const dirsUrl = `https://www.google.com/maps/dir/?api=1&destination=${fac.latitude},${fac.longitude}`;

  return `
    <div style="font-family:Inter,sans-serif;max-width:260px;color:#0f172a;font-size:12px;line-height:1.45;">
      <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:8px;">
        <strong style="font-size:13px;">${fac.name}</strong>
        ${
          scored
            ? `<span style="background:#0891b2;color:#fff;padding:2px 6px;border-radius:6px;font-weight:700;font-size:11px;">#${scored.rank} · ${scored.score.toFixed(2)}</span>`
            : ""
        }
      </div>
      <div style="color:#475569;margin-top:3px;">${fac.address}</div>
      <div style="display:grid;grid-template-columns:1fr 1fr;gap:4px;margin-top:8px;padding:6px;background:#f1f5f9;border-radius:6px;">
        <span><strong>Status:</strong> ${fac.availability_status}</span>
        <span><strong>Slots:</strong> ${slotsText}</span>
        <span><strong>Distance:</strong> ${distText}</span>
        <span><strong>ETA:</strong> ${etaText}</span>
        <span><strong>Price:</strong> ${priceText}</span>
        <span><strong>Demand:</strong> ${fac.demand?.level ?? "—"}</span>
      </div>
      <div style="display:flex;flex-wrap:wrap;gap:6px;margin-top:8px;">
        ${
          fac.is_managed
            ? `<button id="gm-book-btn-${fac.place_id}" style="flex:1;background:#10b981;color:#020617;border:none;border-radius:6px;padding:6px 8px;font-weight:700;cursor:pointer;">Book Now</button>`
            : `<span style="background:#334155;color:#e2e8f0;border-radius:6px;padding:5px 8px;font-size:11px;font-weight:600;">Online Booking Not Available</span>`
        }
        <button id="gm-route-btn-${fac.place_id}" style="flex:1;background:#06b6d4;color:#020617;border:none;border-radius:6px;padding:6px 8px;font-weight:700;cursor:pointer;">
          Show Route
        </button>
        <a href="${dirsUrl}" target="_blank" rel="noopener noreferrer" style="background:#0f172a;color:#fff;text-decoration:none;border-radius:6px;padding:6px 8px;font-weight:600;">
          Google Maps
        </a>
      </div>
    </div>
  `;
}

function LeafletSyncController({
  center,
  facilities,
  selectedParkingId,
  activeRoute,
  markerRefs,
  onViewportChanged,
}: {
  center: { latitude: number; longitude: number };
  facilities: DiscoveredFacility[];
  selectedParkingId: string | null;
  activeRoute: DrivingRouteResponse | null;
  markerRefs: React.MutableRefObject<Record<string, L.Marker | null>>;
  onViewportChanged: (
    nextCenter: { latitude: number; longitude: number },
    bounds: ViewportBounds,
  ) => void;
}) {
  const map = useMap();
  const prevCenter = useRef<string>("");
  const prevSelected = useRef<string | null>(null);
  const debounceRef = useRef<number | null>(null);
  const programmaticMove = useRef(false);

  // Sync map when locality/GPS search center changes
  useEffect(() => {
    const key = `${center.latitude.toFixed(4)},${center.longitude.toFixed(4)}`;
    if (prevCenter.current !== key) {
      prevCenter.current = key;
      programmaticMove.current = true;
      map.flyTo([center.latitude, center.longitude], 14, { duration: 0.65 });
      window.setTimeout(() => {
        programmaticMove.current = false;
      }, 950);
    }
  }, [center.latitude, center.longitude, map]);

  // Two-way sync: pan smoothly + zoom street-level + open marker popup when selectedParkingId changes
  useEffect(() => {
    if (!selectedParkingId) {
      prevSelected.current = null;
      return;
    }
    if (prevSelected.current === selectedParkingId) return;
    prevSelected.current = selectedParkingId;

    const target = facilities.find((f) => f.place_id === selectedParkingId);
    if (!target) return;

    programmaticMove.current = true;
    const targetZoom = Math.max(map.getZoom(), 16);
    map.flyTo([target.latitude, target.longitude], targetZoom, { duration: 0.65 });
    const openTimer = window.setTimeout(() => {
      markerRefs.current[selectedParkingId]?.openPopup();
    }, 300);
    const guardTimer = window.setTimeout(() => {
      programmaticMove.current = false;
    }, 950);

    return () => {
      window.clearTimeout(openTimer);
      window.clearTimeout(guardTimer);
    };
  }, [selectedParkingId, facilities, map, markerRefs]);

  // Fit bounds when an active driving route is drawn
  useEffect(() => {
    if (!activeRoute || activeRoute.polyline.length < 2) return;
    programmaticMove.current = true;
    const bounds = L.latLngBounds(activeRoute.polyline.map(([lat, lon]) => [lat, lon]));
    map.fitBounds(bounds, { padding: [45, 45], maxZoom: 16 });
    const t = window.setTimeout(() => {
      programmaticMove.current = false;
    }, 950);
    return () => window.clearTimeout(t);
  }, [activeRoute, map]);

  useMapEvents({
    moveend: () => {
      if (programmaticMove.current) return;
      if (debounceRef.current) window.clearTimeout(debounceRef.current);
      debounceRef.current = window.setTimeout(() => {
        const c = map.getCenter();
        const b = map.getBounds();
        onViewportChanged(
          { latitude: c.lat, longitude: c.lng },
          {
            sw_lat: b.getSouthWest().lat,
            sw_lon: b.getSouthWest().lng,
            ne_lat: b.getNorthEast().lat,
            ne_lon: b.getNorthEast().lng,
          },
        );
      }, 700);
    },
  });

  return null;
}

const GOOGLE_DARK_STYLES = [
  { elementType: "geometry", stylers: [{ color: "#0b1120" }] },
  { elementType: "labels.text.stroke", stylers: [{ color: "#0b1120" }] },
  { elementType: "labels.text.fill", stylers: [{ color: "#94a3b8" }] },
  { featureType: "road", elementType: "geometry", stylers: [{ color: "#1e293b" }] },
  { featureType: "road.highway", elementType: "geometry", stylers: [{ color: "#334155" }] },
  { featureType: "water", elementType: "geometry", stylers: [{ color: "#020617" }] },
];

export function SmartParkingMap({
  center,
  radiusM,
  facilities,
  ranked,
  selectedParkingId,
  userCoords,
  geoStatus,
  watchingGps,
  activeRoute,
  routeLoading,
  refreshSignal = 0,
  onSelectFacility,
  onRequestDirections,
  onReserveFacility,
  onOpenReportAvailability,
  onRequestLocation,
  onToggleWatch,
  onViewportSearch,
  heightClass = "h-[520px]",
}: SmartParkingMapProps) {
  const [googleReady, setGoogleReady] = useState(false);
  const [googleError, setGoogleError] = useState(false);
  const [markerDetailsOpen, setMarkerDetailsOpen] = useState(false);
  const [panelSlots, setPanelSlots] = useState<ManagedFacilitySlots | null>(null);
  const [panelSlotsLoading, setPanelSlotsLoading] = useState(false);
  const googleDivRef = useRef<HTMLDivElement | null>(null);
  const googleMapRef = useRef<any>(null);
  const googleMarkersByIdRef = useRef<Record<string, any>>({});
  const googleInfoWindowRef = useRef<any>(null);
  const googlePolylineRef = useRef<any>(null);
  const googleOriginMarkerRef = useRef<any>(null);
  const userMarkerRef = useRef<any>(null);
  const googleProgrammaticRef = useRef(false);

  const leafletMarkerRefs = useRef<Record<string, L.Marker | null>>({});

  const rankMap = useMemo(() => {
    const m = new Map<string, RankedDiscoveredFacility>();
    for (const r of ranked) {
      m.set(r.facility.place_id, r);
    }
    return m;
  }, [ranked]);

  const selectedFacility = useMemo(
    () => facilities.find((f) => f.place_id === selectedParkingId) ?? null,
    [facilities, selectedParkingId],
  );

  // Load live individual slots for the selected map marker details sheet when managed
  useEffect(() => {
    if (!markerDetailsOpen || !selectedFacility || !selectedFacility.is_managed) {
      setPanelSlots(null);
      return;
    }
    let active = true;
    setPanelSlotsLoading(true);
    void api
      .getFacilitySlots({ placeId: selectedFacility.place_id })
      .then((res) => {
        if (active) setPanelSlots(res);
      })
      .catch(() => {
        if (active) setPanelSlots(null);
      })
      .finally(() => {
        if (active) setPanelSlotsLoading(false);
      });
    return () => {
      active = false;
    };
  }, [markerDetailsOpen, refreshSignal, selectedFacility]);

  useEffect(() => {
    if (!GOOGLE_MAPS_BROWSER_KEY) return;
    let mounted = true;
    window.gm_authFailure = () => {
      if (mounted) setGoogleError(true);
    };
    loadGoogleMapsScript(GOOGLE_MAPS_BROWSER_KEY)
      .then(() => {
        if (mounted) setGoogleReady(true);
      })
      .catch(() => {
        if (mounted) setGoogleError(true);
      });
    return () => {
      mounted = false;
    };
  }, []);

  // Initialize Google Map
  useEffect(() => {
    if (!googleReady || !googleDivRef.current || !window.google?.maps) return;
    const gm = window.google.maps;
    if (!googleMapRef.current) {
      googleMapRef.current = new gm.Map(googleDivRef.current, {
        center: { lat: center.latitude, lng: center.longitude },
        zoom: 14,
        styles: GOOGLE_DARK_STYLES,
        mapTypeControl: false,
        streetViewControl: false,
      });
      googleInfoWindowRef.current = new gm.InfoWindow();

      let idleTimer: number | null = null;
      googleMapRef.current.addListener("idle", () => {
        if (googleProgrammaticRef.current) return;
        if (idleTimer) window.clearTimeout(idleTimer);
        idleTimer = window.setTimeout(() => {
          const map = googleMapRef.current;
          const c = map.getCenter();
          const b = map.getBounds();
          if (!c || !b) return;
          onViewportSearch(
            { latitude: c.lat(), longitude: c.lng() },
            {
              sw_lat: b.getSouthWest().lat(),
              sw_lon: b.getSouthWest().lng(),
              ne_lat: b.getNorthEast().lat(),
              ne_lon: b.getNorthEast().lng(),
            },
          );
        }, 700);
      });
    } else {
      googleProgrammaticRef.current = true;
      googleMapRef.current.panTo({ lat: center.latitude, lng: center.longitude });
      window.setTimeout(() => {
        googleProgrammaticRef.current = false;
      }, 800);
    }
  }, [googleReady, center.latitude, center.longitude, onViewportSearch]);

  // Render Google Map markers with exact status colors & selected highlight
  useEffect(() => {
    if (!googleReady || !googleMapRef.current || !window.google?.maps) return;
    const gm = window.google.maps;

    for (const marker of Object.values(googleMarkersByIdRef.current)) {
      marker.setMap(null);
    }
    googleMarkersByIdRef.current = {};

    for (const fac of facilities) {
      const r = rankMap.get(fac.place_id);
      const isSelected = fac.place_id === selectedParkingId;
      const color = statusMarkerColor(fac.availability_status);
      const marker = new gm.Marker({
        position: { lat: fac.latitude, lng: fac.longitude },
        map: googleMapRef.current,
        title: fac.name,
        zIndex: isSelected ? 999 : r ? 200 - r.rank : 50,
        icon: {
          path: gm.SymbolPath.CIRCLE,
          scale: isSelected ? 14 : 10,
          fillColor: color,
          fillOpacity: 1,
          strokeColor: isSelected ? "#22d3ee" : "#f8fafc",
          strokeWeight: isSelected ? 4 : 2,
        },
        label: {
          text: r ? `#${r.rank}` : fac.availability_status === "FULL" ? "×" : "P",
          color: "#020617",
          fontSize: "10px",
          fontWeight: "bold",
        },
      });

      marker.addListener("click", () => {
        setMarkerDetailsOpen(true);
        onSelectFacility(fac.place_id, "map");
        if (googleInfoWindowRef.current) {
          googleInfoWindowRef.current.setContent(buildInfoWindowHtml(fac, r));
          googleInfoWindowRef.current.open(googleMapRef.current, marker);
          gm.event.addListenerOnce(googleInfoWindowRef.current, "domready", () => {
            const btn = document.getElementById(`gm-route-btn-${fac.place_id}`);
            if (btn) btn.onclick = () => onRequestDirections(fac);
            const bookBtn = document.getElementById(`gm-book-btn-${fac.place_id}`);
            if (bookBtn && onReserveFacility) {
              bookBtn.onclick = () => onReserveFacility(fac);
            }
          });
        }
      });

      googleMarkersByIdRef.current[fac.place_id] = marker;
    }

    if (userMarkerRef.current) {
      userMarkerRef.current.setMap(null);
    }
    if (userCoords) {
      userMarkerRef.current = new gm.Marker({
        position: { lat: userCoords.latitude, lng: userCoords.longitude },
        map: googleMapRef.current,
        title: "Your Current Location",
        icon: {
          path: gm.SymbolPath.CIRCLE,
          scale: 9,
          fillColor: "#38bdf8",
          fillOpacity: 1,
          strokeColor: "#ffffff",
          strokeWeight: 3,
        },
      });
    }
  }, [
    googleReady,
    facilities,
    rankMap,
    selectedParkingId,
    userCoords,
    onSelectFacility,
    onRequestDirections,
    onReserveFacility,
  ]);

  // Sync Google Map pan/zoom/InfoWindow when selectedParkingId changes
  useEffect(() => {
    if (!googleReady || !googleMapRef.current || !window.google?.maps) return;
    if (!selectedParkingId) {
      googleInfoWindowRef.current?.close();
      return;
    }
    const fac = facilities.find((f) => f.place_id === selectedParkingId);
    const marker = googleMarkersByIdRef.current[selectedParkingId];
    if (!fac || !marker) return;

    const gm = window.google.maps;
    googleProgrammaticRef.current = true;
    googleMapRef.current.panTo({ lat: fac.latitude, lng: fac.longitude });
    if ((googleMapRef.current.getZoom() || 14) < 16) {
      googleMapRef.current.setZoom(16);
    }
    const r = rankMap.get(fac.place_id);
    if (googleInfoWindowRef.current) {
      googleInfoWindowRef.current.setContent(buildInfoWindowHtml(fac, r));
      googleInfoWindowRef.current.open(googleMapRef.current, marker);
      gm.event.addListenerOnce(googleInfoWindowRef.current, "domready", () => {
        const btn = document.getElementById(`gm-route-btn-${fac.place_id}`);
        if (btn) btn.onclick = () => onRequestDirections(fac);
        const bookBtn = document.getElementById(`gm-book-btn-${fac.place_id}`);
        if (bookBtn && onReserveFacility) {
          bookBtn.onclick = () => onReserveFacility(fac);
        }
      });
    }
    const t = window.setTimeout(() => {
      googleProgrammaticRef.current = false;
    }, 850);
    return () => window.clearTimeout(t);
  }, [googleReady, selectedParkingId, facilities, rankMap, onRequestDirections, onReserveFacility]);

  // Render active route polyline on Google Maps
  useEffect(() => {
    if (!googleReady || !googleMapRef.current || !window.google?.maps) return;
    const gm = window.google.maps;
    if (googlePolylineRef.current) {
      googlePolylineRef.current.setMap(null);
      googlePolylineRef.current = null;
    }
    if (googleOriginMarkerRef.current) {
      googleOriginMarkerRef.current.setMap(null);
      googleOriginMarkerRef.current = null;
    }
    if (!activeRoute || activeRoute.polyline.length < 2) return;

    const path = activeRoute.polyline.map(([lat, lng]) => ({ lat, lng }));
    googlePolylineRef.current = new gm.Polyline({
      path,
      geodesic: true,
      strokeColor: "#22d3ee",
      strokeOpacity: 0.95,
      strokeWeight: 5,
      map: googleMapRef.current,
    });
    googleOriginMarkerRef.current = new gm.Marker({
      position: { lat: activeRoute.origin.latitude, lng: activeRoute.origin.longitude },
      map: googleMapRef.current,
      title: activeRoute.origin_label,
      label: "A",
    });

    const bounds = new gm.LatLngBounds();
    for (const pt of path) bounds.extend(pt);
    googleProgrammaticRef.current = true;
    googleMapRef.current.fitBounds(bounds, 50);
    window.setTimeout(() => {
      googleProgrammaticRef.current = false;
    }, 850);
  }, [googleReady, activeRoute]);

  const usingGoogleMaps = Boolean(GOOGLE_MAPS_BROWSER_KEY) && googleReady && !googleError;

  return (
    <div className="relative overflow-hidden rounded-2xl border border-slate-800/90 bg-slate-950 shadow-2xl">
      {/* Top Map Overlay Bar */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800/80 bg-slate-900/90 px-4 py-2.5 text-xs">
        <div className="flex flex-wrap items-center gap-2">
          <MapPin className="h-4 w-4 text-cyan-400" />
          <Badge variant={usingGoogleMaps ? "low" : "default"}>
            {usingGoogleMaps ? "Google Maps Live" : "OpenStreetMap Free Live"}
          </Badge>
          {routeLoading && (
            <span className="flex items-center gap-1 text-cyan-300">
              <Loader2 className="h-3.5 w-3.5 animate-spin" /> Calculating driving route...
            </span>
          )}
        </div>

        <div className="flex items-center gap-2">
          {geoStatus === "granted" && (
            <Button
              size="sm"
              variant={watchingGps ? "emerald" : "outline"}
              onClick={onToggleWatch}
              title="Toggle continuous GPS tracking via watchPosition"
            >
              <Radio className={`h-3.5 w-3.5 ${watchingGps ? "animate-pulse" : ""}`} />
              {watchingGps ? "Tracking GPS" : "Track Live"}
            </Button>
          )}
          <Button
            size="sm"
            variant="secondary"
            onClick={onRequestLocation}
            disabled={geoStatus === "locating"}
            title="Center map on your current GPS location"
          >
            {geoStatus === "locating" ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin text-cyan-400" />
            ) : (
              <LocateFixed className="h-3.5 w-3.5 text-cyan-400" />
            )}
            My Location
          </Button>
        </div>
      </div>

      {/* Map Canvas */}
      <div className={`relative w-full ${heightClass}`}>
        {usingGoogleMaps ? (
          <div ref={googleDivRef} className="h-full w-full" />
        ) : (
          <div className="dark-map-tiles h-full w-full">
            <MapContainer
              center={[center.latitude, center.longitude]}
              zoom={14}
              scrollWheelZoom
              className="h-full w-full"
            >
              <TileLayer
                attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'
                url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
              />
              <LeafletSyncController
                center={center}
                facilities={facilities}
                selectedParkingId={selectedParkingId}
                activeRoute={activeRoute}
                markerRefs={leafletMarkerRefs}
                onViewportChanged={onViewportSearch}
              />

              {/* Search Radius Circle */}
              <Circle
                center={[center.latitude, center.longitude]}
                radius={radiusM}
                pathOptions={{
                  color: "#06b6d4",
                  weight: 1,
                  opacity: 0.4,
                  fillColor: "#06b6d4",
                  fillOpacity: 0.05,
                }}
              />

              {/* Active Driving Route Polyline */}
              {activeRoute && activeRoute.polyline.length >= 2 && (
                <>
                  <Polyline
                    positions={activeRoute.polyline}
                    pathOptions={{
                      color: "#22d3ee",
                      weight: 5,
                      opacity: 0.92,
                    }}
                  />
                  <Marker
                    position={[activeRoute.origin.latitude, activeRoute.origin.longitude]}
                    icon={ROUTE_ORIGIN_ICON}
                  >
                    <Popup>
                      <div className="text-xs">
                        <strong className="text-amber-300">Starting Point</strong>
                        <p className="text-slate-300">{activeRoute.origin_label}</p>
                      </div>
                    </Popup>
                  </Marker>
                </>
              )}

              {/* User Current Location Marker */}
              {userCoords && (
                <Marker
                  position={[userCoords.latitude, userCoords.longitude]}
                  icon={USER_LOCATION_ICON}
                >
                  <Popup>
                    <div className="space-y-1 text-xs">
                      <strong className="text-cyan-300">Your Current Location</strong>
                      <p className="text-slate-300">
                        {userCoords.latitude.toFixed(5)}, {userCoords.longitude.toFixed(5)}
                      </p>
                      <p className="text-slate-400">Accuracy: ±{userCoords.accuracy} m</p>
                    </div>
                  </Popup>
                </Marker>
              )}

              {/* Deduplicated Discovered Parking Markers */}
              {facilities.map((fac) => {
                const scored = rankMap.get(fac.place_id);
                const isSelected = fac.place_id === selectedParkingId;
                const isQuietRoad = fac.facility_type === "Quiet Inner-Road Street Parking";
                const icon = createFacilityDivIcon({
                  rank: scored?.rank,
                  isSelected,
                  status: fac.availability_status,
                  isQuietRoad,
                });
                const dirsUrl = `https://www.google.com/maps/dir/?api=1&destination=${fac.latitude},${fac.longitude}`;

                return (
                  <Marker
                    key={fac.place_id}
                    ref={(instance) => {
                      leafletMarkerRefs.current[fac.place_id] = instance;
                    }}
                    position={[fac.latitude, fac.longitude]}
                    icon={icon}
                    zIndexOffset={isSelected ? 1000 : scored ? 200 - scored.rank : 0}
                    eventHandlers={{
                      click: () => {
                        setMarkerDetailsOpen(true);
                        onSelectFacility(fac.place_id, "map");
                      },
                    }}
                  >
                    <Popup minWidth={255}>
                      <div className="space-y-2 text-xs">
                        <div className="flex items-start justify-between gap-2">
                          <strong className="text-sm text-white">{fac.name}</strong>
                          {scored && (
                            <span className="shrink-0 rounded bg-cyan-500/20 px-1.5 py-0.5 font-mono text-cyan-300">
                              #{scored.rank} · {scored.score.toFixed(2)}
                            </span>
                          )}
                        </div>
                        <p className="text-slate-400">{fac.address}</p>
                        {fac.noise_level && (
                          <p className="text-[11px] font-medium text-teal-300">
                            {fac.noise_level}
                          </p>
                        )}
                        <div className="grid grid-cols-2 gap-1.5 rounded-lg bg-slate-950/75 p-2">
                          <span>Status: {fac.availability_status}</span>
                          <span>
                            Slots:{" "}
                            {fac.available_slots !== null
                              ? `${fac.available_slots}/${fac.total_slots ?? "?"} free${
                                  fac.reserved_slots ? ` (${fac.reserved_slots} reserved)` : ""
                                }`
                              : "Unknown"}
                          </span>
                          <span>
                            Dist:{" "}
                            {fac.route
                              ? `${(fac.route.distance_m / 1000).toFixed(2)} km`
                              : `${fac.straight_distance_m} m`}
                          </span>
                          <span>ETA: {fac.route ? `${fac.route.eta_minutes} min` : "—"}</span>
                          <span>
                            Price:{" "}
                            {fac.price_verified && fac.price_per_hour !== null
                              ? `₹${fac.price_per_hour}/hr`
                              : "Unverified"}
                          </span>
                          <span>Demand: {fac.demand?.level ?? "—"}</span>
                        </div>
                        {fac.safety_note && (
                          <p className="text-[11px] text-slate-300">{fac.safety_note}</p>
                        )}
                        <div className="flex flex-wrap gap-1.5">
                          {fac.is_managed && onReserveFacility ? (
                            <button
                              type="button"
                              onClick={() => onReserveFacility(fac)}
                              className="inline-flex flex-1 items-center justify-center gap-1 rounded-lg bg-emerald-500 px-2.5 py-1.5 font-semibold text-slate-950 hover:bg-emerald-400"
                            >
                              Book Now
                            </button>
                          ) : (
                            <span className="inline-flex items-center rounded-lg bg-slate-800 px-2 py-1 text-[10px] font-semibold text-slate-300">
                              Online Booking Not Available
                            </span>
                          )}
                          <button
                            type="button"
                            onClick={() => onRequestDirections(fac)}
                            className="inline-flex flex-1 items-center justify-center gap-1 rounded-lg bg-cyan-500 px-2.5 py-1.5 font-semibold text-slate-950 hover:bg-cyan-400"
                          >
                            <Navigation className="h-3.5 w-3.5" />
                            Directions
                          </button>
                          <a
                            href={dirsUrl}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="inline-flex items-center justify-center gap-1 rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 font-medium text-slate-200 hover:border-cyan-500/40"
                          >
                            <ExternalLink className="h-3 w-3" />
                            Maps
                          </a>
                        </div>
                      </div>
                    </Popup>
                  </Marker>
                );
              })}
            </MapContainer>
          </div>
        )}

        {/* Floating Map Marker Facility Details & Direct Slot Selector Sheet */}
        {markerDetailsOpen && selectedFacility && (
          <div className="absolute inset-x-3 bottom-12 z-[450] rounded-2xl border border-cyan-500/45 bg-slate-950/95 p-3.5 shadow-2xl backdrop-blur-xl sm:left-auto sm:right-3 sm:w-[390px]">
            <div className="flex items-start justify-between gap-2">
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-1.5">
                  <Badge
                    variant={
                      selectedFacility.availability_status === "FULL"
                        ? "high"
                        : selectedFacility.availability_status === "UNKNOWN"
                          ? "slate"
                          : "low"
                    }
                  >
                    {selectedFacility.availability_status}
                  </Badge>
                  {selectedFacility.is_managed ? (
                    <Badge variant="default">Simulated Demonstration Inventory</Badge>
                  ) : (
                    <Badge variant="slate">Online Booking Not Available</Badge>
                  )}
                </div>
                <h4 className="mt-1 truncate font-display text-sm font-bold text-white">
                  {selectedFacility.name}
                </h4>
                <p className="truncate text-[11px] text-slate-400">{selectedFacility.address}</p>
              </div>
              <button
                type="button"
                onClick={() => setMarkerDetailsOpen(false)}
                className="rounded-lg p-1 text-slate-400 hover:bg-slate-800 hover:text-white"
                aria-label="Close map facility details"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <div className="mt-2.5 grid grid-cols-3 gap-1.5 rounded-lg bg-slate-900/90 p-2 text-[11px] text-slate-300">
              <span>
                {selectedFacility.route
                  ? `${(selectedFacility.route.distance_m / 1000).toFixed(2)} km`
                  : `${selectedFacility.straight_distance_m} m`}
              </span>
              <span>
                {selectedFacility.route ? `${selectedFacility.route.eta_minutes} min ETA` : "—"}
              </span>
              <span>
                {selectedFacility.price_verified && selectedFacility.price_per_hour !== null
                  ? `₹${selectedFacility.price_per_hour}/hr`
                  : "Tariff Unverified"}
              </span>
            </div>

            {selectedFacility.is_managed ? (
              <div className="mt-2.5 space-y-2">
                <div className="flex items-center justify-between text-[11px]">
                  <span className="font-medium text-slate-300">
                    Live Slots:{" "}
                    <strong className="text-emerald-300">
                      {selectedFacility.available_slots ?? 0}
                    </strong>
                    /{selectedFacility.total_slots ?? "?"} available
                    {selectedFacility.reserved_slots
                      ? ` (${selectedFacility.reserved_slots} reserved)`
                      : ""}
                  </span>
                  <span className="text-[10px] text-slate-400">Tap green bay to book</span>
                </div>
                {panelSlotsLoading ? (
                  <p className="text-[11px] text-slate-400">Loading slot bay status...</p>
                ) : (
                  panelSlots && (
                    <div className="grid grid-cols-4 gap-1.5">
                      {panelSlots.slots.slice(0, 8).map((s: ParkingSlotItem) => {
                        const chipCls =
                          s.status === "AVAILABLE"
                            ? "border-emerald-500/60 bg-emerald-500/20 text-emerald-200 hover:border-emerald-300"
                            : s.status === "RESERVED"
                              ? "border-blue-500/60 bg-blue-500/20 text-blue-200 cursor-not-allowed"
                              : s.status === "OCCUPIED"
                                ? "border-rose-500/60 bg-rose-500/20 text-rose-200 cursor-not-allowed"
                                : s.status === "HELD"
                                  ? "border-amber-500/60 bg-amber-500/20 text-amber-200 cursor-not-allowed"
                                  : "border-slate-700 bg-slate-800 text-slate-400 cursor-not-allowed";
                        return (
                          <button
                            key={s.slot_id}
                            type="button"
                            disabled={s.status !== "AVAILABLE"}
                            onClick={() => onReserveFacility?.(selectedFacility, s.slot_id)}
                            className={`rounded-lg border px-1.5 py-1 text-center font-mono text-[10px] font-bold ${chipCls}`}
                            title={`${s.slot_number} (${s.vehicle_type.toUpperCase()}) · ${s.status}`}
                          >
                            {s.slot_number}
                          </button>
                        );
                      })}
                    </div>
                  )
                )}
              </div>
            ) : (
              <div className="mt-2.5 flex items-start gap-2 rounded-xl border border-slate-800 bg-slate-900/75 p-2.5 text-[11px] text-slate-300">
                <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-amber-400" />
                <span>
                  UNKNOWN live slot inventory (public/unmanaged spot). No fabricated slot numbers;
                  use Directions or Report Availability.
                </span>
              </div>
            )}

            <div className="mt-3 flex flex-wrap gap-1.5">
              {selectedFacility.is_managed && onReserveFacility && (
                <Button
                  size="sm"
                  variant="emerald"
                  className="flex-1"
                  onClick={() => onReserveFacility(selectedFacility)}
                >
                  Book Now
                </Button>
              )}
              <Button
                size="sm"
                className="flex-1"
                onClick={() => onRequestDirections(selectedFacility)}
              >
                <Navigation className="h-3.5 w-3.5" />
                Directions
              </Button>
              {onOpenReportAvailability && (
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() => onOpenReportAvailability(selectedFacility)}
                >
                  Report Availability
                </Button>
              )}
            </div>
          </div>
        )}

        {/* Legend Matching Exact Marker Color Spec */}
        <div className="pointer-events-none absolute bottom-3 left-3 z-[400] flex flex-wrap items-center gap-3 rounded-xl border border-slate-700/80 bg-slate-950/90 px-3 py-1.5 text-[11px] text-slate-300 backdrop-blur-md">
          <span className="flex items-center gap-1">
            <Crosshair className="h-3 w-3 text-sky-400" /> You
          </span>
          <span className="flex items-center gap-1">
            <span className="h-2.5 w-2.5 rounded-full bg-emerald-500" /> Verified Live
          </span>
          <span className="flex items-center gap-1">
            <span className="h-2.5 w-2.5 rounded-full bg-cyan-500" /> Recently Updated
          </span>
          <span className="flex items-center gap-1">
            <span className="h-2.5 w-2.5 rounded-full bg-slate-500" /> Unknown
          </span>
          <span className="flex items-center gap-1">
            <span className="h-2.5 w-2.5 rounded-full bg-rose-500" /> Full
          </span>
          <span className="flex items-center gap-1">
            <span className="h-2.5 w-2.5 rounded-full border-2 border-cyan-300 bg-transparent" />{" "}
            Selected
          </span>
        </div>
      </div>
    </div>
  );
}
