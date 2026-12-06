import { useState } from "react";
import { motion } from "framer-motion";
import {
  AlertTriangle,
  ArrowRight,
  Brain,
  Compass,
  Cpu,
  Gauge,
  Layers,
  Loader2,
  LocateFixed,
  MapPin,
  RefreshCw,
  Search,
  ShieldAlert,
  Sparkles,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import type { AppView } from "@/components/Navbar";
import type { GeoCoords, GeoStatus } from "@/hooks/useGeolocation";
import type { AnalyticsResponse, BengaluruZoneGroup, HealthResponse } from "@/types/parking";

interface LandingHeroProps {
  onNavigate: (view: AppView) => void;
  health: HealthResponse | null;
  analytics: AnalyticsResponse | null;
  zones: BengaluruZoneGroup[];
  geoStatus: GeoStatus;
  geoCoords: GeoCoords | null;
  geoError: string | null;
  onUseCurrentLocation: () => void;
  onExploreLocality: (localityId: string) => void;
  onManualSearch: (query: string) => void;
}

const AGENT_CYCLE = [
  {
    step: "01",
    title: "Perception",
    desc: "Ingests browser GPS (with permission), Bengaluru locality, vehicle type, and live lot state.",
    icon: Gauge,
    accent: "text-cyan-400",
  },
  {
    step: "02",
    title: "Reasoning",
    desc: "Runs overlapping grid discovery, road ETA routing, and Random Forest demand prediction.",
    icon: Brain,
    accent: "text-blue-400",
  },
  {
    step: "03",
    title: "Decision",
    desc: "Evaluates U(lot) across road distance, tariff, availability, vehicle match, and congestion.",
    icon: Cpu,
    accent: "text-emerald-400",
  },
  {
    step: "04",
    title: "Action & Re-Plan",
    desc: "Surfaces explainable scores, Google Maps directions, and automatic backup promotions.",
    icon: RefreshCw,
    accent: "text-cyan-300",
  },
];

export function LandingHero({
  onNavigate,
  health,
  analytics,
  zones,
  geoStatus,
  geoCoords,
  geoError,
  onUseCurrentLocation,
  onExploreLocality,
  onManualSearch,
}: LandingHeroProps) {
  const [manualQuery, setManualQuery] = useState("");
  const sys = analytics?.system_summary;
  const accuracy = analytics?.model_metadata?.metrics?.accuracy;

  const handleSearchSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!manualQuery.trim()) return;
    onManualSearch(manualQuery.trim());
  };

  return (
    <div className="space-y-12 pb-16">
      {/* Cinematic Welcome & Location Detection Hero */}
      <section className="relative overflow-hidden rounded-3xl border border-slate-800/90 bg-slate-950 shadow-2xl">
        <div className="absolute inset-0">
          <img
            src="/images/hero-parking.jpg"
            alt="Modern illuminated urban highway and parking structure at night"
            className="h-full w-full object-cover object-center opacity-35"
            onError={(e) => {
              e.currentTarget.style.display = "none";
            }}
          />
          <div className="absolute inset-0 bg-gradient-to-r from-[#060a13] via-[#060a13]/88 to-[#060a13]/60" />
          <div className="absolute inset-0 bg-gradient-to-t from-[#060a13] via-transparent to-transparent" />
        </div>

        <div className="relative z-10 grid gap-10 px-6 py-12 sm:px-10 lg:grid-cols-12 lg:items-center lg:py-16">
          <motion.div
            initial={{ opacity: 0, y: 18 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.5 }}
            className="space-y-6 lg:col-span-7"
          >
            <div className="flex flex-wrap items-center gap-2">
              <Badge variant="default">
                <Sparkles className="h-3.5 w-3.5" />
                Bengaluru Smart Parking Discovery
              </Badge>
              <Badge variant="low">
                Random Forest {accuracy ? `${(accuracy * 100).toFixed(1)}% Acc` : "Active"}
              </Badge>
              <Badge variant="slate">7 Bengaluru Zones · 28 Localities</Badge>
            </div>

            <h1 className="font-display text-4xl font-bold leading-[1.08] tracking-tight text-white sm:text-5xl lg:text-6xl">
              ParkSmart AI{" "}
              <span className="bg-gradient-to-r from-cyan-400 via-blue-400 to-emerald-400 bg-clip-text text-transparent">
                Across Bengaluru
              </span>
            </h1>

            <p className="max-w-2xl text-base leading-relaxed text-slate-300 sm:text-lg">
              Discover real parking facilities across Central, East, Southeast, South, North, West
              Bengaluru &amp; Indiranagar. Grant browser GPS access to detect nearby parking with
              road ETAs, transparent availability labels, and AI-ranked backups.
            </p>

            {/* Primary Location CTA + Manual Fallback */}
            <div className="space-y-3 rounded-2xl border border-slate-800/90 bg-slate-900/75 p-4 backdrop-blur-md">
              <div className="flex flex-wrap items-center gap-3">
                <Button
                  size="lg"
                  onClick={onUseCurrentLocation}
                  disabled={geoStatus === "locating"}
                  className="shadow-xl shadow-cyan-500/25"
                >
                  {geoStatus === "locating" ? (
                    <Loader2 className="h-4 w-4 animate-spin" />
                  ) : (
                    <LocateFixed className="h-4 w-4" />
                  )}
                  {geoStatus === "locating"
                    ? "Detecting GPS Location..."
                    : "Use My Current Location"}
                </Button>

                <Button size="lg" variant="outline" onClick={() => onNavigate("explore")}>
                  <Compass className="h-4 w-4 text-cyan-400" />
                  Explore Bengaluru Zones
                </Button>

                <Button size="lg" variant="ghost" onClick={() => onNavigate("dashboard")}>
                  Driver AI Console
                  <ArrowRight className="h-4 w-4" />
                </Button>
              </div>

              {geoStatus === "granted" && geoCoords && (
                <p className="flex items-center gap-2 text-xs text-emerald-300">
                  <LocateFixed className="h-3.5 w-3.5" />
                  GPS Locked: {geoCoords.latitude.toFixed(4)}, {geoCoords.longitude.toFixed(4)}{" "}
                  (±{geoCoords.accuracy} m)
                </p>
              )}

              {geoError && (
                <div className="flex items-start gap-2 rounded-xl border border-amber-500/35 bg-amber-500/10 p-3 text-xs text-amber-200">
                  <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-400" />
                  <span>{geoError}</span>
                </div>
              )}

              <form onSubmit={handleSearchSubmit} className="flex flex-col gap-2 pt-1 sm:flex-row">
                <div className="relative flex-1">
                  <Search className="absolute left-3 top-3 h-4 w-4 text-slate-500" />
                  <Input
                    value={manualQuery}
                    onChange={(e) => setManualQuery(e.target.value)}
                    placeholder="Or enter a Bengaluru destination, landmark or street (e.g., MG Road, ITPL, Indiranagar)"
                    className="pl-9"
                  />
                </div>
                <Button type="submit" variant="secondary">
                  Search Destination
                </Button>
              </form>
            </div>
          </motion.div>

          {/* Right HUD Telemetry Panel */}
          <motion.div
            initial={{ opacity: 0, scale: 0.96 }}
            animate={{ opacity: 1, scale: 1 }}
            transition={{ duration: 0.55, delay: 0.1 }}
            className="lg:col-span-5"
          >
            <div className="glass-panel space-y-4 rounded-2xl p-6 shadow-2xl">
              <div className="flex items-center justify-between border-b border-slate-800 pb-3">
                <span className="font-mono text-xs uppercase tracking-widest text-cyan-400">
                  Urban Grid Telemetry
                </span>
                <span className="flex items-center gap-1.5 text-xs text-emerald-400">
                  <span className="h-2 w-2 animate-pulse rounded-full bg-emerald-400" />
                  Agent Online
                </span>
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div className="rounded-xl border border-slate-800/80 bg-slate-950/70 p-3.5">
                  <p className="text-xs text-slate-400">Managed Demo Slots</p>
                  <p className="mt-1 font-display text-2xl font-bold text-emerald-400">
                    {sys ? sys.available_slots : "—"}
                    <span className="ml-1 text-xs font-normal text-slate-500">
                      / {sys ? sys.total_slots : "—"}
                    </span>
                  </p>
                </div>
                <div className="rounded-xl border border-slate-800/80 bg-slate-950/70 p-3.5">
                  <p className="text-xs text-slate-400">Bengaluru Localities</p>
                  <p className="mt-1 font-display text-2xl font-bold text-cyan-400">
                    28 <span className="text-xs font-normal text-slate-400">in 7 zones</span>
                  </p>
                </div>
                <div className="rounded-xl border border-slate-800/80 bg-slate-950/70 p-3.5">
                  <p className="text-xs text-slate-400">Discovery Engine</p>
                  <p className="mt-1 font-display text-base font-bold text-white">
                    {health?.google_places_configured ? "Google Places New" : "Grid + OSM"}
                  </p>
                </div>
                <div className="rounded-xl border border-slate-800/80 bg-slate-950/70 p-3.5">
                  <p className="text-xs text-slate-400">Demand Model</p>
                  <p className="mt-1 font-display text-xl font-bold text-blue-400">
                    {accuracy ? `${(accuracy * 100).toFixed(1)}%` : "RF Active"}
                  </p>
                </div>
              </div>

              <div className="flex items-start gap-2.5 rounded-xl border border-amber-500/20 bg-amber-500/5 p-3 text-xs text-amber-200/90">
                <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-amber-400" />
                <span>
                  Availability transparency enforced: Google Places / OSM facilities show{" "}
                  <strong>UNKNOWN</strong> vacancy unless manually updated or verified live.
                </span>
              </div>
            </div>
          </motion.div>
        </div>
      </section>

      {/* Bengaluru 7-Zone Quick Explorer */}
      {zones.length > 0 && (
        <section className="space-y-4">
          <div className="flex flex-wrap items-end justify-between gap-3">
            <div>
              <span className="font-mono text-xs uppercase tracking-widest text-cyan-400">
                Citywide Coverage
              </span>
              <h2 className="mt-1 font-display text-2xl font-bold text-white">
                Explore All 7 Bengaluru Parking Zones
              </h2>
            </div>
            <Button variant="outline" size="sm" onClick={() => onNavigate("explore")}>
              Open Full Explorer
              <ArrowRight className="h-3.5 w-3.5" />
            </Button>
          </div>

          <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-4">
            {zones.map((zg) => (
              <Card key={zg.zone} className="border-slate-800/90 bg-slate-900/70">
                <CardContent className="space-y-3 p-4">
                  <div className="flex items-center justify-between">
                    <span className="font-mono text-xs font-semibold text-cyan-400">{zg.zone}</span>
                    <MapPin className="h-3.5 w-3.5 text-slate-500" />
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {zg.localities.map((loc) => (
                      <button
                        key={loc.id}
                        type="button"
                        onClick={() => onExploreLocality(loc.id)}
                        className="rounded-lg border border-slate-800 bg-slate-950/80 px-2.5 py-1 text-xs text-slate-200 transition-colors hover:border-cyan-500/50 hover:text-cyan-300"
                      >
                        {loc.name}
                      </button>
                    ))}
                  </div>
                </CardContent>
              </Card>
            ))}
          </div>
        </section>
      )}

      {/* Visual Facility Showcase */}
      <section className="grid gap-6 md:grid-cols-2">
        <motion.div
          initial={{ opacity: 0, y: 16 }}
          whileInView={{ opacity: 1, y: 0 }}
          viewport={{ once: true }}
          className="group relative overflow-hidden rounded-2xl border border-slate-800/90 bg-slate-900/70"
        >
          <div className="relative h-52 overflow-hidden">
            <img
              src="/images/garage-bay.jpg"
              alt="Modern underground parking garage with overhead lights"
              className="h-full w-full object-cover transition-transform duration-500 group-hover:scale-105"
              onError={(e) => {
                e.currentTarget.style.display = "none";
              }}
            />
            <div className="absolute inset-0 bg-gradient-to-t from-slate-950 via-slate-950/40 to-transparent" />
            <Badge variant="low" className="absolute left-4 top-4">
              Overlapping Grid Discovery
            </Badge>
          </div>
          <div className="p-5">
            <h3 className="font-display text-xl font-semibold text-white">
              Zero Blind-Spot Cell Search
            </h3>
            <p className="mt-1.5 text-sm text-slate-400">
              Subdivides localities and map viewports into overlapping geographical cells,
              deduplicating by Place ID with quota &amp; TTL caching.
            </p>
          </div>
        </motion.div>

        <motion.div
          initial={{ opacity: 0, y: 16 }}
          whileInView={{ opacity: 1, y: 0 }}
          viewport={{ once: true }}
          transition={{ delay: 0.08 }}
          className="group relative overflow-hidden rounded-2xl border border-slate-800/90 bg-slate-900/70"
        >
          <div className="relative h-52 overflow-hidden">
            <img
              src="/images/highway-night.jpg"
              alt="Smart city commercial road and parking access deck"
              className="h-full w-full object-cover transition-transform duration-500 group-hover:scale-105"
              onError={(e) => {
                e.currentTarget.style.display = "none";
              }}
            />
            <div className="absolute inset-0 bg-gradient-to-t from-slate-950 via-slate-950/40 to-transparent" />
            <Badge variant="blue" className="absolute left-4 top-4">
              Transparent Availability
            </Badge>
          </div>
          <div className="p-5">
            <h3 className="font-display text-xl font-semibold text-white">
              Honest Live vs. Unknown Telemetry
            </h3>
            <p className="mt-1.5 text-sm text-slate-400">
              Clearly separates <strong>VERIFIED LIVE</strong>,{" "}
              <strong>RECENTLY UPDATED</strong>, <strong>UNKNOWN</strong>, and{" "}
              <strong>FULL</strong> statuses without ever fabricating slot counts.
            </p>
          </div>
        </motion.div>
      </section>

      {/* 4-Stage Agent Loop */}
      <section className="space-y-5">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div>
            <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-widest text-cyan-400">
              <Layers className="h-3.5 w-3.5" />
              PEAS Intelligent Architecture
            </div>
            <h2 className="mt-1 font-display text-2xl font-bold text-white sm:text-3xl">
              How the ParkSmart AI Agent Operates
            </h2>
          </div>
          <Button variant="outline" onClick={() => onNavigate("explore")}>
            Discover Bengaluru Parking
            <ArrowRight className="h-4 w-4" />
          </Button>
        </div>

        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {AGENT_CYCLE.map((item, idx) => {
            const Icon = item.icon;
            return (
              <motion.div
                key={item.step}
                initial={{ opacity: 0, y: 14 }}
                whileInView={{ opacity: 1, y: 0 }}
                viewport={{ once: true }}
                transition={{ delay: idx * 0.06 }}
              >
                <Card className="h-full transition-colors hover:border-cyan-500/40">
                  <CardContent className="space-y-3 p-5">
                    <div className="flex items-center justify-between">
                      <span className="font-mono text-xs font-semibold text-slate-500">
                        STAGE {item.step}
                      </span>
                      <Icon className={`h-5 w-5 ${item.accent}`} />
                    </div>
                    <h3 className="font-display text-lg font-semibold text-white">{item.title}</h3>
                    <p className="text-sm leading-relaxed text-slate-400">{item.desc}</p>
                  </CardContent>
                </Card>
              </motion.div>
            );
          })}
        </div>
      </section>
    </div>
  );
}
