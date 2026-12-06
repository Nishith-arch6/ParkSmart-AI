import { useState } from "react";
import { motion, AnimatePresence } from "framer-motion";
import {
  AlertTriangle,
  Brain,
  CarFront,
  CheckCircle2,
  Clock,
  Compass,
  IndianRupee,
  MapPin,
  MessageSquarePlus,
  RefreshCw,
  ShieldAlert,
  Sliders,
  Sparkles,
  Star,
  Zap,
} from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { ParkingMap } from "@/components/ParkingMap";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Select, Skeleton } from "@/components/ui/input";
import type {
  ParkingLot,
  RecommendationResponse,
  ScoredLot,
  VehicleType,
} from "@/types/parking";

interface DriverDashboardProps {
  lots: ParkingLot[];
  areas: string[];
  presets: Record<string, Record<string, number>>;
  recommendation: RecommendationResponse | null;
  loading: boolean;
  area: string;
  vehicleType: VehicleType;
  presetName: string;
  weights: Record<string, number>;
  maxDistance: number;
  maxPrice: number;
  simTimeEnabled: boolean;
  simHour: number;
  simWeekend: boolean;
  onAreaChange: (val: string) => void;
  onVehicleChange: (val: VehicleType) => void;
  onPresetChange: (preset: string) => void;
  onWeightsChange: (weights: Record<string, number>) => void;
  onMaxDistanceChange: (val: number) => void;
  onMaxPriceChange: (val: number) => void;
  onSimTimeToggle: (val: boolean) => void;
  onSimHourChange: (val: number) => void;
  onSimWeekendChange: (val: boolean) => void;
  onRunAgent: () => void;
  onOccupy: (lotId: number) => void;
  onSimulateFull: (lotId: number) => void;
  onSubmitFeedback: (payload: {
    rec_id: number;
    rating: number;
    accepted: boolean;
    comment: string;
  }) => Promise<void>;
  onOpenFullMap: () => void;
  onReserveLot: (lotId: number, lotName: string, distanceM: number) => void;
}

const VEHICLE_OPTIONS: { id: VehicleType; label: string }[] = [
  { id: "car", label: "Car" },
  { id: "bike", label: "2-Wheeler" },
  { id: "ev", label: "EV" },
  { id: "suv", label: "SUV" },
];

const WEIGHT_LABELS: { key: string; label: string }[] = [
  { key: "distance", label: "Distance" },
  { key: "price", label: "Price" },
  { key: "availability", label: "Availability" },
  { key: "vehicle_match", label: "Vehicle Match" },
  { key: "demand_risk", label: "Demand Safety" },
];

function demandVariant(level: string): "low" | "medium" | "high" {
  if (level === "Low") return "low";
  if (level === "High") return "high";
  return "medium";
}

function normalizeWeights(raw: Record<string, number>, changedKey: string, nextVal: number) {
  const updated = { ...raw, [changedKey]: nextVal };
  const total = Object.values(updated).reduce((a, b) => a + b, 0);
  if (total <= 0) return raw;
  const out: Record<string, number> = {};
  for (const [k, v] of Object.entries(updated)) {
    out[k] = Number((v / total).toFixed(4));
  }
  const diff = Number((1 - Object.values(out).reduce((a, b) => a + b, 0)).toFixed(4));
  out[changedKey] = Number((out[changedKey] + diff).toFixed(4));
  return out;
}

function CriterionBar({ label, value, maxWeight }: { label: string; value: number; maxWeight: number }) {
  const pct = maxWeight > 0 ? Math.min(100, Math.round((value / Math.max(0.01, maxWeight)) * 100)) : 0;
  return (
    <div className="space-y-1">
      <div className="flex items-center justify-between text-xs">
        <span className="text-slate-300">{label}</span>
        <span className="font-mono text-cyan-300">+{value.toFixed(3)}</span>
      </div>
      <div className="h-1.5 w-full overflow-hidden rounded-full bg-slate-800">
        <div
          className="h-full rounded-full bg-gradient-to-r from-cyan-400 to-blue-500 transition-all duration-300"
          style={{ width: `${pct}%` }}
        />
      </div>
    </div>
  );
}

export function DriverDashboard(props: DriverDashboardProps) {
  const {
    lots,
    areas,
    presets,
    recommendation,
    loading,
    area,
    vehicleType,
    presetName,
    weights,
    maxDistance,
    maxPrice,
    simTimeEnabled,
    simHour,
    simWeekend,
  } = props;

  const [rating, setRating] = useState(5);
  const [accepted, setAccepted] = useState(true);
  const [comment, setComment] = useState("");
  const [submittingFb, setSubmittingFb] = useState(false);

  const ranked = recommendation?.ranked ?? [];
  const best: ScoredLot | null = recommendation?.best ?? null;
  const alternatives = recommendation?.alternatives ?? [];

  const chartData = ranked.map((item) => ({
    name: `#${item.rank} ${item.lot.name.split(" ").slice(0, 2).join(" ")}`,
    Distance: item.breakdown.distance,
    Price: item.breakdown.price,
    Availability: item.breakdown.availability,
    Vehicle: item.breakdown.vehicle_match,
    Demand: item.breakdown.demand_risk,
  }));

  const handleFeedback = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!recommendation?.rec_id) return;
    setSubmittingFb(true);
    try {
      await props.onSubmitFeedback({
        rec_id: recommendation.rec_id,
        rating,
        accepted,
        comment,
      });
      setComment("");
    } finally {
      setSubmittingFb(false);
    }
  };

  return (
    <div className="space-y-6 pb-12">
      {/* Header + Simulated Data Disclosure */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="font-display text-2xl font-bold text-white sm:text-3xl">
            Driver Recommendation Console
          </h1>
          <p className="text-sm text-slate-400">
            Configure destination constraints and inspect real-time AI utility scores &amp; fallbacks.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {recommendation?.used_fallback_model && (
            <Badge variant="medium">
              <AlertTriangle className="h-3.5 w-3.5" />
              Rule-Based Fallback Mode
            </Badge>
          )}
          <Button variant="outline" size="sm" onClick={props.onRunAgent} disabled={loading}>
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            Re-Run Agent
          </Button>
        </div>
      </div>

      {/* Real-time Re-Planning Alert */}
      <AnimatePresence>
        {recommendation?.replan_notice && (
          <motion.div
            initial={{ opacity: 0, y: -8 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -8 }}
            className="flex items-start gap-3 rounded-2xl border border-amber-500/40 bg-amber-500/10 p-4 text-sm text-amber-200 shadow-lg"
          >
            <RefreshCw className="mt-0.5 h-5 w-5 shrink-0 text-amber-400" />
            <div>
              <p className="font-semibold text-amber-300">Automatic Agent Re-Plan Triggered</p>
              <p className="mt-0.5 text-amber-100/90">{recommendation.replan_notice}</p>
            </div>
          </motion.div>
        )}
      </AnimatePresence>

      <div className="grid gap-6 lg:grid-cols-12">
        {/* Left Preferences & Constraints Rail */}
        <Card className="h-fit lg:col-span-4">
          <CardHeader className="border-b border-slate-800/80">
            <CardTitle className="flex items-center gap-2 text-base">
              <Sliders className="h-4 w-4 text-cyan-400" />
              Perception &amp; Preferences
            </CardTitle>
            <CardDescription>Hard constraints and utility function weights</CardDescription>
          </CardHeader>
          <CardContent className="space-y-5 pt-5">
            <div className="space-y-1.5">
              <label className="text-xs font-medium uppercase tracking-wider text-slate-400">
                Destination Area
              </label>
              <Select value={area} onChange={(e) => props.onAreaChange(e.target.value)}>
                <option value="All Areas">All Areas</option>
                {areas.map((a) => (
                  <option key={a} value={a}>
                    {a}
                  </option>
                ))}
              </Select>
            </div>

            <div className="space-y-1.5">
              <label className="text-xs font-medium uppercase tracking-wider text-slate-400">
                Vehicle Type
              </label>
              <div className="grid grid-cols-2 gap-2">
                {VEHICLE_OPTIONS.map((v) => (
                  <button
                    key={v.id}
                    type="button"
                    onClick={() => props.onVehicleChange(v.id)}
                    className={`rounded-lg border px-3 py-2 text-xs font-semibold transition-all ${
                      vehicleType === v.id
                        ? "border-cyan-400 bg-cyan-500/15 text-cyan-200 shadow-sm shadow-cyan-500/20"
                        : "border-slate-800 bg-slate-950/60 text-slate-400 hover:border-slate-700 hover:text-slate-200"
                    }`}
                  >
                    {v.label}
                  </button>
                ))}
              </div>
            </div>

            <div className="space-y-1.5">
              <label className="text-xs font-medium uppercase tracking-wider text-slate-400">
                Strategy Preset
              </label>
              <Select value={presetName} onChange={(e) => props.onPresetChange(e.target.value)}>
                {Object.keys(presets).map((name) => (
                  <option key={name} value={name}>
                    {name}
                  </option>
                ))}
                <option value="Custom">Custom Weights</option>
              </Select>
            </div>

            {/* Weight Sliders */}
            <div className="space-y-3 rounded-xl border border-slate-800/80 bg-slate-950/60 p-3.5">
              <div className="flex items-center justify-between text-xs">
                <span className="font-semibold text-slate-300">Utility Weights</span>
                <span className="font-mono text-cyan-400">
                  Σw = {Object.values(weights).reduce((a, b) => a + b, 0).toFixed(2)}
                </span>
              </div>
              {WEIGHT_LABELS.map(({ key, label }) => (
                <div key={key} className="space-y-1">
                  <div className="flex justify-between text-xs text-slate-400">
                    <span>{label}</span>
                    <span className="font-mono text-slate-200">
                      {((weights[key] ?? 0) * 100).toFixed(0)}%
                    </span>
                  </div>
                  <input
                    type="range"
                    min={0.05}
                    max={0.8}
                    step={0.05}
                    value={weights[key] ?? 0.2}
                    onChange={(e) => {
                      const next = normalizeWeights(weights, key, Number(e.target.value));
                      props.onPresetChange("Custom");
                      props.onWeightsChange(next);
                    }}
                    className="parksmart-slider w-full cursor-pointer"
                  />
                </div>
              ))}
            </div>

            {/* Hard Constraints */}
            <div className="space-y-3">
              <div className="space-y-1">
                <div className="flex justify-between text-xs">
                  <span className="text-slate-400">Max Distance</span>
                  <span className="font-mono text-cyan-300">{maxDistance} m</span>
                </div>
                <input
                  type="range"
                  min={100}
                  max={2000}
                  step={50}
                  value={maxDistance}
                  onChange={(e) => props.onMaxDistanceChange(Number(e.target.value))}
                  className="parksmart-slider w-full cursor-pointer"
                />
              </div>

              <div className="space-y-1">
                <div className="flex justify-between text-xs">
                  <span className="text-slate-400">Max Tariff</span>
                  <span className="font-mono text-cyan-300">₹{maxPrice}/hr</span>
                </div>
                <input
                  type="range"
                  min={15}
                  max={250}
                  step={5}
                  value={maxPrice}
                  onChange={(e) => props.onMaxPriceChange(Number(e.target.value))}
                  className="parksmart-slider w-full cursor-pointer"
                />
              </div>
            </div>

            {/* Time Simulation */}
            <div className="space-y-2.5 rounded-xl border border-slate-800/80 bg-slate-950/60 p-3.5">
              <label className="flex cursor-pointer items-center justify-between text-xs font-medium text-slate-200">
                <span className="flex items-center gap-1.5">
                  <Clock className="h-3.5 w-3.5 text-cyan-400" />
                  Simulate Arrival Time
                </span>
                <input
                  type="checkbox"
                  checked={simTimeEnabled}
                  onChange={(e) => props.onSimTimeToggle(e.target.checked)}
                  className="h-4 w-4 accent-cyan-500"
                />
              </label>
              {simTimeEnabled && (
                <div className="space-y-2 pt-1">
                  <div className="flex justify-between text-xs text-slate-400">
                    <span>Arrival Hour</span>
                    <span className="font-mono text-cyan-300">
                      {String(simHour).padStart(2, "0")}:00
                    </span>
                  </div>
                  <input
                    type="range"
                    min={0}
                    max={23}
                    value={simHour}
                    onChange={(e) => props.onSimHourChange(Number(e.target.value))}
                    className="parksmart-slider w-full"
                  />
                  <div className="grid grid-cols-2 gap-2 pt-1">
                    <button
                      type="button"
                      onClick={() => props.onSimWeekendChange(false)}
                      className={`rounded-md border py-1 text-xs ${
                        !simWeekend
                          ? "border-cyan-500/60 bg-cyan-500/15 text-cyan-200"
                          : "border-slate-800 text-slate-400"
                      }`}
                    >
                      Weekday
                    </button>
                    <button
                      type="button"
                      onClick={() => props.onSimWeekendChange(true)}
                      className={`rounded-md border py-1 text-xs ${
                        simWeekend
                          ? "border-cyan-500/60 bg-cyan-500/15 text-cyan-200"
                          : "border-slate-800 text-slate-400"
                      }`}
                    >
                      Weekend
                    </button>
                  </div>
                </div>
              )}
            </div>
          </CardContent>
        </Card>

        {/* Right Main AI Results Column */}
        <div className="space-y-6 lg:col-span-8">
          {loading && !recommendation ? (
            <div className="space-y-4">
              <Skeleton className="h-64 w-full" />
              <div className="grid gap-4 sm:grid-cols-2">
                <Skeleton className="h-44 w-full" />
                <Skeleton className="h-44 w-full" />
              </div>
            </div>
          ) : !best ? (
            <Card className="border-rose-500/30 bg-rose-950/15">
              <CardContent className="flex flex-col items-center space-y-3 py-14 text-center">
                <ShieldAlert className="h-10 w-10 text-rose-400" />
                <h3 className="font-display text-xl font-semibold text-white">
                  No Feasible Parking Lots Found
                </h3>
                <p className="max-w-md text-sm text-slate-300">
                  Every lot in this area is either full, closed, incompatible with{" "}
                  <strong className="text-white">{vehicleType.toUpperCase()}</strong>, or exceeds
                  your distance/price filters. Relax your constraints or reopen lots in Admin.
                </p>
              </CardContent>
            </Card>
          ) : (
            <>
              {/* Hero Best Recommendation Card */}
              <motion.div
                key={best.lot.lot_id}
                initial={{ opacity: 0, y: 10 }}
                animate={{ opacity: 1, y: 0 }}
              >
                <Card className="overflow-hidden border-cyan-500/40 bg-gradient-to-br from-slate-900/95 via-slate-900/90 to-cyan-950/35 shadow-2xl shadow-cyan-950/30">
                  <CardContent className="space-y-5 p-6">
                    <div className="flex flex-wrap items-start justify-between gap-4">
                      <div className="space-y-1.5">
                        <div className="flex flex-wrap items-center gap-2">
                          <Badge variant="default">
                            <Sparkles className="h-3 w-3" />
                            Rank #1 Optimal Choice
                          </Badge>
                          <Badge variant={demandVariant(best.demand.level)}>
                            <Brain className="h-3 w-3" />
                            {best.demand.level} Demand
                          </Badge>
                        </div>
                        <h2 className="font-display text-2xl font-bold text-white sm:text-3xl">
                          {best.lot.name}
                        </h2>
                        <p className="flex flex-wrap items-center gap-x-4 gap-y-1 text-sm text-slate-300">
                          <span className="flex items-center gap-1">
                            <MapPin className="h-4 w-4 text-cyan-400" /> {best.lot.area}
                          </span>
                          <span className="flex items-center gap-1">
                            <Compass className="h-4 w-4 text-blue-400" /> {best.lot.distance_m} m
                          </span>
                          <span className="flex items-center gap-1">
                            <IndianRupee className="h-4 w-4 text-emerald-400" />
                            {best.lot.price_per_hour}/hr
                          </span>
                        </p>
                      </div>

                      <div className="rounded-2xl border border-cyan-500/30 bg-slate-950/80 px-5 py-3 text-right">
                        <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                          Utility Score
                        </p>
                        <p className="font-display text-3xl font-bold text-cyan-300">
                          {best.score.toFixed(2)}
                          <span className="text-sm font-normal text-slate-500"> / 1.00</span>
                        </p>
                      </div>
                    </div>

                    {/* Availability + RF Probability Strip */}
                    <div className="grid gap-3 sm:grid-cols-3">
                      <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-3">
                        <p className="text-xs text-slate-400">Available Capacity</p>
                        <p className="mt-1 font-display text-xl font-bold text-emerald-400">
                          {best.lot.available_slots}{" "}
                          <span className="text-xs font-normal text-slate-400">
                            / {best.lot.total_slots} total
                          </span>
                        </p>
                      </div>
                      <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-3">
                        <p className="text-xs text-slate-400">
                          {vehicleType.toUpperCase()} Bays Free
                        </p>
                        <p className="mt-1 font-display text-xl font-bold text-cyan-300">
                          {best.available_for_vehicle}
                          <span className="ml-1.5 text-xs font-normal text-slate-400">
                            {best.lot.dedicated_bays.includes(vehicleType)
                              ? "(Dedicated)"
                              : "(Shared)"}
                          </span>
                        </p>
                      </div>
                      <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-3">
                        <p className="text-xs text-slate-400">Demand Probabilities</p>
                        <p className="mt-1.5 font-mono text-xs text-slate-200">
                          L {(best.demand.probabilities.Low * 100).toFixed(0)}% · M{" "}
                          {(best.demand.probabilities.Medium * 100).toFixed(0)}% · H{" "}
                          {(best.demand.probabilities.High * 100).toFixed(0)}%
                        </p>
                      </div>
                    </div>

                    {/* Explainable Criterion Bars */}
                    <div className="space-y-3 rounded-xl border border-slate-800/90 bg-slate-950/70 p-4">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="text-xs font-semibold uppercase tracking-wider text-cyan-400">
                          Why {best.lot.name}?
                        </span>
                        <span className="font-mono text-xs text-slate-400">
                          {best.breakdown.explanation}
                        </span>
                      </div>
                      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
                        <CriterionBar
                          label="Distance"
                          value={best.breakdown.distance}
                          maxWeight={weights.distance ?? 0.3}
                        />
                        <CriterionBar
                          label="Price"
                          value={best.breakdown.price}
                          maxWeight={weights.price ?? 0.25}
                        />
                        <CriterionBar
                          label="Availability"
                          value={best.breakdown.availability}
                          maxWeight={weights.availability ?? 0.2}
                        />
                        <CriterionBar
                          label="Vehicle Match"
                          value={best.breakdown.vehicle_match}
                          maxWeight={weights.vehicle_match ?? 0.15}
                        />
                        <CriterionBar
                          label="Demand Safety"
                          value={best.breakdown.demand_risk}
                          maxWeight={weights.demand_risk ?? 0.1}
                        />
                      </div>
                    </div>

                    {/* Actions */}
                    <div className="flex flex-wrap items-center gap-3">
                      <Button
                        variant="emerald"
                        onClick={() =>
                          props.onReserveLot(best.lot.lot_id, best.lot.name, best.lot.distance_m)
                        }
                      >
                        <Sparkles className="h-4 w-4" />
                        Reserve Individual Slot
                      </Button>
                      <Button onClick={() => props.onOccupy(best.lot.lot_id)}>
                        <CarFront className="h-4 w-4" />
                        Quick Park (-1 Slot)
                      </Button>
                      <Button
                        variant="outline"
                        onClick={() => props.onSimulateFull(best.lot.lot_id)}
                      >
                        <Zap className="h-4 w-4 text-amber-400" />
                        Simulate Lot Full (Test Re-Plan)
                      </Button>
                      <Button variant="ghost" onClick={props.onOpenFullMap}>
                        <MapPin className="h-4 w-4 text-cyan-400" />
                        Open Full Map
                      </Button>
                    </div>
                  </CardContent>
                </Card>
              </motion.div>

              {/* Alternative Suggestions */}
              {alternatives.length > 0 && (
                <div className="space-y-3">
                  <div className="flex items-center justify-between">
                    <h3 className="font-display text-lg font-semibold text-white">
                      Fallback &amp; Alternative Parking Options
                    </h3>
                    <span className="text-xs text-slate-400">
                      Auto-promoted if {best.lot.name} fills up
                    </span>
                  </div>
                  <div className="grid gap-4 sm:grid-cols-2">
                    {alternatives.map((alt) => (
                      <Card
                        key={alt.lot.lot_id}
                        className="transition-colors hover:border-blue-500/40"
                      >
                        <CardContent className="space-y-3 p-4">
                          <div className="flex items-start justify-between gap-2">
                            <div>
                              <div className="flex items-center gap-2">
                                <Badge variant="blue">Rank #{alt.rank}</Badge>
                                <Badge variant={demandVariant(alt.demand.level)}>
                                  {alt.demand.level}
                                </Badge>
                              </div>
                              <h4 className="mt-1.5 font-display text-base font-semibold text-white">
                                {alt.lot.name}
                              </h4>
                              <p className="text-xs text-slate-400">{alt.lot.area}</p>
                            </div>
                            <span className="font-display text-xl font-bold text-blue-300">
                              {alt.score.toFixed(2)}
                            </span>
                          </div>

                          <div className="grid grid-cols-3 gap-2 rounded-lg bg-slate-950/70 p-2.5 text-center text-xs">
                            <div>
                              <p className="text-slate-500">Distance</p>
                              <p className="font-semibold text-slate-200">{alt.lot.distance_m} m</p>
                            </div>
                            <div>
                              <p className="text-slate-500">Tariff</p>
                              <p className="font-semibold text-slate-200">
                                ₹{alt.lot.price_per_hour}/hr
                              </p>
                            </div>
                            <div>
                              <p className="text-slate-500">Free</p>
                              <p className="font-semibold text-emerald-400">
                                {alt.lot.available_slots}/{alt.lot.total_slots}
                              </p>
                            </div>
                          </div>

                          <p className="truncate font-mono text-[11px] text-slate-400">
                            {alt.breakdown.explanation}
                          </p>

                          <div className="flex gap-2">
                            <Button
                              size="sm"
                              variant="emerald"
                              className="flex-1"
                              onClick={() =>
                                props.onReserveLot(
                                  alt.lot.lot_id,
                                  alt.lot.name,
                                  alt.lot.distance_m,
                                )
                              }
                            >
                              Reserve Slot
                            </Button>
                            <Button
                              size="sm"
                              variant="secondary"
                              onClick={() => props.onOccupy(alt.lot.lot_id)}
                            >
                              Park Here
                            </Button>
                            <Button
                              size="sm"
                              variant="outline"
                              onClick={() => props.onSimulateFull(alt.lot.lot_id)}
                            >
                              Mark Full
                            </Button>
                          </div>
                        </CardContent>
                      </Card>
                    ))}
                  </div>
                </div>
              )}

              {/* Recharts Utility Breakdown + Compact Map */}
              <div className="grid gap-5 xl:grid-cols-2">
                <Card>
                  <CardHeader>
                    <CardTitle className="text-base">
                      Multi-Criteria Utility Comparison
                    </CardTitle>
                    <CardDescription>
                      Stacked weighted contributions across Top-{ranked.length} candidates
                    </CardDescription>
                  </CardHeader>
                  <CardContent className="h-[300px]">
                    <ResponsiveContainer width="100%" height="100%">
                      <BarChart data={chartData} layout="vertical" margin={{ left: 10, right: 16 }}>
                        <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                        <XAxis type="number" domain={[0, 1]} stroke="#94a3b8" fontSize={11} />
                        <YAxis
                          type="category"
                          dataKey="name"
                          width={110}
                          stroke="#cbd5e1"
                          fontSize={11}
                        />
                        <Tooltip
                          contentStyle={{
                            backgroundColor: "#0f172a",
                            borderColor: "#1e293b",
                            borderRadius: "10px",
                            color: "#f8fafc",
                            fontSize: "12px",
                          }}
                        />
                        <Bar dataKey="Distance" stackId="u" fill="#06b6d4" />
                        <Bar dataKey="Price" stackId="u" fill="#3b82f6" />
                        <Bar dataKey="Availability" stackId="u" fill="#10b981" />
                        <Bar dataKey="Vehicle" stackId="u" fill="#8b5cf6" />
                        <Bar dataKey="Demand" stackId="u" fill="#f59e0b" />
                      </BarChart>
                    </ResponsiveContainer>
                  </CardContent>
                </Card>

                <ParkingMap
                  lots={lots}
                  ranked={ranked}
                  bestLotId={best.lot.lot_id}
                  areas={areas}
                  selectedArea={area}
                  onAreaChange={props.onAreaChange}
                  onOccupy={props.onOccupy}
                  onSimulateFull={props.onSimulateFull}
                  compact
                />
              </div>

              {/* Driver Feedback Form */}
              <Card>
                <CardHeader className="pb-3">
                  <CardTitle className="flex items-center gap-2 text-base">
                    <MessageSquarePlus className="h-4 w-4 text-emerald-400" />
                    Agent Feedback Loop
                  </CardTitle>
                  <CardDescription>
                    Your rating is stored in SQLite and adjusts future lot preference scores.
                  </CardDescription>
                </CardHeader>
                <CardContent>
                  <form onSubmit={handleFeedback} className="grid gap-4 sm:grid-cols-12">
                    <div className="space-y-1.5 sm:col-span-4">
                      <label className="text-xs text-slate-400">Rating</label>
                      <div className="flex items-center gap-1.5">
                        {[1, 2, 3, 4, 5].map((num) => (
                          <button
                            key={num}
                            type="button"
                            onClick={() => setRating(num)}
                            className={`rounded-lg border p-2 transition-colors ${
                              rating >= num
                                ? "border-amber-400/50 bg-amber-400/15 text-amber-300"
                                : "border-slate-800 bg-slate-950/60 text-slate-600"
                            }`}
                          >
                            <Star className="h-4 w-4 fill-current" />
                          </button>
                        ))}
                      </div>
                    </div>

                    <div className="space-y-1.5 sm:col-span-3">
                      <label className="text-xs text-slate-400">Outcome</label>
                      <div className="flex gap-2">
                        <button
                          type="button"
                          onClick={() => setAccepted(true)}
                          className={`flex-1 rounded-lg border px-2.5 py-2 text-xs font-medium ${
                            accepted
                              ? "border-emerald-500/60 bg-emerald-500/15 text-emerald-300"
                              : "border-slate-800 text-slate-400"
                          }`}
                        >
                          Accepted
                        </button>
                        <button
                          type="button"
                          onClick={() => setAccepted(false)}
                          className={`flex-1 rounded-lg border px-2.5 py-2 text-xs font-medium ${
                            !accepted
                              ? "border-rose-500/60 bg-rose-500/15 text-rose-300"
                              : "border-slate-800 text-slate-400"
                          }`}
                        >
                          Skipped
                        </button>
                      </div>
                    </div>

                    <div className="space-y-1.5 sm:col-span-5">
                      <label className="text-xs text-slate-400">Comment</label>
                      <div className="flex gap-2">
                        <Input
                          value={comment}
                          onChange={(e) => setComment(e.target.value)}
                          placeholder="e.g., Easy entry near Gate 2"
                        />
                        <Button
                          type="submit"
                          variant="emerald"
                          disabled={submittingFb || !recommendation?.rec_id}
                        >
                          <CheckCircle2 className="h-4 w-4" />
                          Save
                        </Button>
                      </div>
                    </div>
                  </form>
                </CardContent>
              </Card>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
