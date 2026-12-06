import { useEffect, useMemo, useState } from "react";
import L from "leaflet";
import { MapContainer, Marker, Popup, TileLayer, useMap } from "react-leaflet";
import { motion } from "framer-motion";
import { CarFront, Layers, MapPin, Navigation, Zap } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import type { ParkingLot, ScoredLot } from "@/types/parking";

interface ParkingMapProps {
  lots: ParkingLot[];
  ranked: ScoredLot[];
  bestLotId: number | null;
  areas: string[];
  selectedArea: string;
  onAreaChange: (area: string) => void;
  onOccupy: (lotId: number) => void;
  onSimulateFull: (lotId: number) => void;
  onReserveLot?: (lotId: number, lotName: string, distanceM: number) => void;
  compact?: boolean;
}

function FlyToLot({ target }: { target: [number, number] | null }) {
  const map = useMap();
  useEffect(() => {
    if (target) {
      map.flyTo(target, 15, { duration: 0.7 });
    }
  }, [map, target]);
  return null;
}

function createPinIcon(opts: {
  rank?: number;
  isBest: boolean;
  isAvailable: boolean;
}) {
  const bg = !opts.isAvailable
    ? "#e11d48"
    : opts.isBest
      ? "#06b6d4"
      : opts.rank
        ? "#3b82f6"
        : "#10b981";
  const ring = opts.isBest ? "0 0 0 6px rgba(6,182,212,0.28)" : "0 4px 14px rgba(0,0,0,0.5)";
  const label = opts.rank ? `#${opts.rank}` : opts.isAvailable ? "P" : "×";

  return L.divIcon({
    className: "custom-parking-pin",
    html: `<div style="
      width: 32px;
      height: 32px;
      border-radius: 9999px;
      background: ${bg};
      color: #020617;
      font-weight: 800;
      font-size: 12px;
      display: flex;
      align-items: center;
      justify-content: center;
      border: 2px solid #f8fafc;
      box-shadow: ${ring};
    ">${label}</div>`,
    iconSize: [32, 32],
    iconAnchor: [16, 16],
    popupAnchor: [0, -14],
  });
}

function demandBadgeVariant(level?: string): "low" | "medium" | "high" | "slate" {
  if (level === "Low") return "low";
  if (level === "Medium") return "medium";
  if (level === "High") return "high";
  return "slate";
}

export function ParkingMap({
  lots,
  ranked,
  bestLotId,
  areas,
  selectedArea,
  onAreaChange,
  onOccupy,
  onSimulateFull,
  onReserveLot,
  compact = false,
}: ParkingMapProps) {
  const [focusCoords, setFocusCoords] = useState<[number, number] | null>(null);

  const rankByLotId = useMemo(() => {
    const map = new Map<number, ScoredLot>();
    for (const item of ranked) {
      map.set(item.lot.lot_id, item);
    }
    return map;
  }, [ranked]);

  const visibleLots = useMemo(() => {
    if (!selectedArea || selectedArea === "All Areas") return lots;
    return lots.filter((l) => l.area === selectedArea);
  }, [lots, selectedArea]);

  const center = useMemo<[number, number]>(() => {
    if (bestLotId) {
      const best = visibleLots.find((l) => l.lot_id === bestLotId);
      if (best) return [best.latitude, best.longitude];
    }
    if (visibleLots.length > 0) {
      const avgLat = visibleLots.reduce((acc, l) => acc + l.latitude, 0) / visibleLots.length;
      const avgLon = visibleLots.reduce((acc, l) => acc + l.longitude, 0) / visibleLots.length;
      return [avgLat, avgLon];
    }
    return [12.9718, 77.5946];
  }, [visibleLots, bestLotId]);

  return (
    <motion.div
      initial={{ opacity: 0, y: 12 }}
      animate={{ opacity: 1, y: 0 }}
      className="space-y-4"
    >
      {!compact && (
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="font-display text-2xl font-bold text-white">
              Interactive Smart Parking Map
            </h2>
            <p className="text-sm text-slate-400">
              OpenStreetMap geospatial view of simulated facilities, live slot counts, and AI ranks.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-1.5">
            {["All Areas", ...areas].map((area) => (
              <Button
                key={area}
                size="sm"
                variant={selectedArea === area ? "default" : "outline"}
                onClick={() => {
                  onAreaChange(area);
                  setFocusCoords(null);
                }}
              >
                {area}
              </Button>
            ))}
          </div>
        </div>
      )}

      <div className={compact ? "grid gap-4" : "grid gap-5 lg:grid-cols-12"}>
        <Card className={compact ? "overflow-hidden" : "overflow-hidden lg:col-span-8"}>
          <CardHeader className="flex flex-row items-center justify-between border-b border-slate-800/80 py-3.5">
            <CardTitle className="flex items-center gap-2 text-base">
              <MapPin className="h-4 w-4 text-cyan-400" />
              Geospatial Facility Overlay
            </CardTitle>
            <div className="flex flex-wrap items-center gap-2 text-xs text-slate-400">
              <span className="flex items-center gap-1">
                <span className="h-2.5 w-2.5 rounded-full bg-cyan-400" /> Best Pick
              </span>
              <span className="flex items-center gap-1">
                <span className="h-2.5 w-2.5 rounded-full bg-blue-500" /> Fallback
              </span>
              <span className="flex items-center gap-1">
                <span className="h-2.5 w-2.5 rounded-full bg-emerald-500" /> Open
              </span>
              <span className="flex items-center gap-1">
                <span className="h-2.5 w-2.5 rounded-full bg-rose-600" /> Full/Closed
              </span>
            </div>
          </CardHeader>
          <div className={compact ? "dark-map-tiles h-[320px] w-full" : "dark-map-tiles h-[520px] w-full"}>
            <MapContainer
              center={center}
              zoom={13}
              scrollWheelZoom
              className="h-full w-full"
            >
              <TileLayer
                attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'
                url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
              />
              <FlyToLot target={focusCoords} />

              {visibleLots.map((lot) => {
                const scored = rankByLotId.get(lot.lot_id);
                const isBest = lot.lot_id === bestLotId;
                const isAvailable = lot.is_open && lot.available_slots > 0;
                const icon = createPinIcon({
                  rank: scored?.rank,
                  isBest,
                  isAvailable,
                });

                return (
                  <Marker
                    key={lot.lot_id}
                    position={[lot.latitude, lot.longitude]}
                    icon={icon}
                  >
                    <Popup minWidth={230}>
                      <div className="space-y-2 text-xs">
                        <div className="flex items-center justify-between gap-2">
                          <strong className="text-sm text-white">{lot.name}</strong>
                          {scored && (
                            <span className="rounded bg-cyan-500/20 px-1.5 py-0.5 font-mono text-cyan-300">
                              #{scored.rank} · {scored.score.toFixed(2)}
                            </span>
                          )}
                        </div>
                        <p className="text-slate-400">{lot.area}</p>
                        <div className="grid grid-cols-2 gap-1.5 rounded-lg bg-slate-950/70 p-2">
                          <span>Free: {lot.available_slots}/{lot.total_slots}</span>
                          <span>Price: ₹{lot.price_per_hour}/hr</span>
                          <span>Dist: {lot.distance_m} m</span>
                          <span>Demand: {lot.demand?.level ?? "N/A"}</span>
                        </div>
                        <div className="flex flex-wrap gap-1.5 pt-1">
                          {isAvailable && onReserveLot && (
                            <button
                              type="button"
                              onClick={() => onReserveLot(lot.lot_id, lot.name, lot.distance_m)}
                              className="flex-1 rounded bg-emerald-500 px-2 py-1 font-semibold text-slate-950 hover:bg-emerald-400"
                            >
                              Reserve Slot
                            </button>
                          )}
                          {isAvailable && (
                            <button
                              type="button"
                              onClick={() => onOccupy(lot.lot_id)}
                              className="rounded bg-cyan-500 px-2 py-1 font-semibold text-slate-950 hover:bg-cyan-400"
                            >
                              Park (-1)
                            </button>
                          )}
                          {isAvailable && (
                            <button
                              type="button"
                              onClick={() => onSimulateFull(lot.lot_id)}
                              className="rounded border border-rose-500/50 px-2 py-1 text-rose-300 hover:bg-rose-500/15"
                            >
                              Mark Full
                            </button>
                          )}
                        </div>
                      </div>
                    </Popup>
                  </Marker>
                );
              })}
            </MapContainer>
          </div>
        </Card>

        {!compact && (
          <Card className="flex max-h-[580px] flex-col lg:col-span-4">
            <CardHeader className="border-b border-slate-800/80 py-3.5">
              <CardTitle className="flex items-center gap-2 text-base">
                <Layers className="h-4 w-4 text-blue-400" />
                Facility Directory ({visibleLots.length})
              </CardTitle>
            </CardHeader>
            <CardContent className="flex-1 space-y-2.5 overflow-y-auto p-4">
              {visibleLots.map((lot) => {
                const scored = rankByLotId.get(lot.lot_id);
                const isBest = lot.lot_id === bestLotId;
                const isAvailable = lot.is_open && lot.available_slots > 0;
                return (
                  <div
                    key={lot.lot_id}
                    onClick={() => setFocusCoords([lot.latitude, lot.longitude])}
                    className={`cursor-pointer rounded-xl border p-3 transition-all ${
                      isBest
                        ? "border-cyan-500/60 bg-cyan-500/10"
                        : "border-slate-800 bg-slate-950/60 hover:border-slate-700"
                    }`}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        <p className="font-medium text-white">{lot.name}</p>
                        <p className="text-xs text-slate-400">{lot.area}</p>
                      </div>
                      <Badge variant={demandBadgeVariant(lot.demand?.level)}>
                        {lot.demand?.level ?? "—"}
                      </Badge>
                    </div>
                    <div className="mt-2.5 flex items-center justify-between text-xs text-slate-300">
                      <span className="flex items-center gap-1">
                        <CarFront className="h-3.5 w-3.5 text-emerald-400" />
                        {isAvailable ? `${lot.available_slots} free` : lot.is_open ? "FULL" : "CLOSED"}
                      </span>
                      <span>{lot.distance_m} m</span>
                      <span>₹{lot.price_per_hour}/hr</span>
                      {scored && (
                        <span className="font-mono font-semibold text-cyan-300">
                          {scored.score.toFixed(2)}
                        </span>
                      )}
                    </div>
                    <div className="mt-2 flex items-center gap-2 text-[11px] text-cyan-400">
                      <Navigation className="h-3 w-3" />
                      <span>Click to focus pin</span>
                      {isBest && (
                        <span className="flex items-center gap-1 text-emerald-400">
                          <Zap className="h-3 w-3" /> Top Pick
                        </span>
                      )}
                      {isAvailable && onReserveLot && (
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            onReserveLot(lot.lot_id, lot.name, lot.distance_m);
                          }}
                          className="ml-auto rounded-md bg-emerald-500/20 px-2 py-0.5 font-semibold text-emerald-300 hover:bg-emerald-500/30"
                        >
                          Reserve Slot
                        </button>
                      )}
                    </div>
                  </div>
                );
              })}
            </CardContent>
          </Card>
        )}
      </div>
    </motion.div>
  );
}
