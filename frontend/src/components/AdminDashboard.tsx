import { useEffect, useState } from "react";
import { motion } from "framer-motion";
import {
  Activity,
  BarChart3,
  Brain,
  Building2,
  Check,
  Lock,
  Plus,
  Save,
  ShieldCheck,
  Trash2,
} from "lucide-react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { AdminActivityPanel } from "@/components/AdminActivityPanel";
import { AdminReservationsPanel } from "@/components/AdminReservationsPanel";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Select, Skeleton } from "@/components/ui/input";
import type {
  AnalyticsResponse,
  LotCreatePayload,
  ParkingLot,
  UserAccount,
} from "@/types/parking";

interface AdminDashboardProps {
  lots: ParkingLot[];
  analytics: AnalyticsResponse | null;
  loading: boolean;
  currentUser: UserAccount;
  authToken: string;
  wsConnected: boolean;
  refreshSignal: number;
  onAuthExpired: () => void;
  onNotify: (kind: "success" | "error" | "info", text: string) => void;
  onReservationChanged: () => void;
  onUpdateLot: (
    lotId: number,
    payload: { occupied_slots: number; is_open: boolean; price_per_hour: number },
  ) => Promise<void>;
  onCreateLot: (payload: LotCreatePayload) => Promise<void>;
  onDeleteLot: (lotId: number) => Promise<void>;
}

const TOOLTIP_STYLE = {
  backgroundColor: "#0f172a",
  borderColor: "#1e293b",
  borderRadius: "10px",
  color: "#f8fafc",
  fontSize: "12px",
};

export function AdminDashboard({
  lots,
  analytics,
  loading,
  currentUser,
  authToken,
  wsConnected,
  refreshSignal,
  onAuthExpired,
  onNotify,
  onReservationChanged,
  onUpdateLot,
  onCreateLot,
  onDeleteLot,
}: AdminDashboardProps) {
  const [selectedLotId, setSelectedLotId] = useState<number | null>(null);
  const [occInput, setOccInput] = useState(0);
  const [openInput, setOpenInput] = useState(true);
  const [priceInput, setPriceInput] = useState(30);
  const [saving, setSaving] = useState(false);

  const [showCreate, setShowCreate] = useState(false);
  const [newName, setNewName] = useState("");
  const [newArea, setNewArea] = useState("City Center Mall");
  const [newTotal, setNewTotal] = useState(80);
  const [newOcc, setNewOcc] = useState(20);
  const [newPrice, setNewPrice] = useState(35);
  const [newDist, setNewDist] = useState(220);
  const [newLat, setNewLat] = useState(12.972);
  const [newLon, setNewLon] = useState(77.595);
  const [newVehicles, setNewVehicles] = useState<string[]>(["car", "bike", "ev"]);

  const activeLot = lots.find((l) => l.lot_id === selectedLotId) ?? lots[0] ?? null;

  useEffect(() => {
    if (activeLot) {
      setSelectedLotId(activeLot.lot_id);
      setOccInput(activeLot.occupied_slots);
      setOpenInput(activeLot.is_open);
      setPriceInput(activeLot.price_per_hour);
    }
  }, [activeLot?.lot_id, activeLot?.occupied_slots, activeLot?.is_open, activeLot?.price_per_hour]);

  const handleSave = async () => {
    if (!activeLot) return;
    setSaving(true);
    try {
      await onUpdateLot(activeLot.lot_id, {
        occupied_slots: occInput,
        is_open: openInput,
        price_per_hour: priceInput,
      });
    } finally {
      setSaving(false);
    }
  };

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newName.trim() || newVehicles.length === 0) return;
    await onCreateLot({
      name: newName.trim(),
      area: newArea.trim(),
      latitude: newLat,
      longitude: newLon,
      total_slots: newTotal,
      occupied_slots: Math.min(newOcc, newTotal),
      price_per_hour: newPrice,
      distance_m: newDist,
      vehicle_types: newVehicles,
      dedicated_bays: [newVehicles[0]],
      is_open: true,
    });
    setNewName("");
    setShowCreate(false);
  };

  const toggleVehicle = (vt: string) => {
    setNewVehicles((prev) =>
      prev.includes(vt) ? (prev.length > 1 ? prev.filter((x) => x !== vt) : prev) : [...prev, vt],
    );
  };

  const sys = analytics?.system_summary;
  const meta = analytics?.model_metadata;
  const metrics = meta?.metrics;
  const isAdmin = currentUser.role.toUpperCase() === "ADMIN";

  if (!isAdmin) {
    return (
      <Card className="mx-auto max-w-2xl border-amber-500/35 bg-amber-500/10">
        <CardContent className="flex items-start gap-3 p-6 text-sm text-amber-100">
          <Lock className="mt-0.5 h-5 w-5 shrink-0 text-amber-400" />
          <div>
            <p className="font-semibold text-amber-300">
              Administrator Authorization Required (Role: {currentUser.role.toUpperCase()})
            </p>
            <p className="mt-1 text-xs text-amber-200/80">
              Your account ({currentUser.email}) has standard USER privileges. Admin facilities,
              slot inventory, tariffs, user access, and operations telemetry require an ADMIN role.
            </p>
          </div>
        </CardContent>
      </Card>
    );
  }

  return (
    <motion.div
      initial={{ opacity: 0, y: 12 }}
      animate={{ opacity: 1, y: 0 }}
      className="space-y-6 pb-12"
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="font-display text-2xl font-bold text-white sm:text-3xl">
              Operations Admin &amp; Demand Forecasting
            </h1>
            <Badge variant="low" className="gap-1">
              <ShieldCheck className="h-3.5 w-3.5" />
              {currentUser.full_name} ({currentUser.email})
            </Badge>
          </div>
          <p className="text-sm text-slate-400">
            Monitor live system activity, bookings, lot capacities, user roles, Random Forest
            accuracy, and grid trends.
          </p>
        </div>
        <Button onClick={() => setShowCreate((v) => !v)}>
          <Plus className="h-4 w-4" />
          {showCreate ? "Close Form" : "Add Parking Lot"}
        </Button>
      </div>

      {/* KPI Row */}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
        <Card>
          <CardContent className="p-4">
            <p className="text-xs text-slate-400">Open Facilities</p>
            <p className="mt-1 font-display text-2xl font-bold text-white">
              {sys ? `${sys.open_lots} / ${sys.total_lots}` : lots.length}
            </p>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="p-4">
            <p className="text-xs text-slate-400">Available Slots</p>
            <p className="mt-1 font-display text-2xl font-bold text-emerald-400">
              {sys ? `${sys.available_slots} / ${sys.total_slots}` : "—"}
            </p>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="p-4">
            <p className="text-xs text-slate-400">Grid Occupancy</p>
            <p className="mt-1 font-display text-2xl font-bold text-cyan-400">
              {sys ? `${sys.system_occupancy_pct}%` : "—"}
            </p>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="p-4">
            <p className="text-xs text-slate-400">RF Test Accuracy</p>
            <p className="mt-1 font-display text-2xl font-bold text-blue-400">
              {metrics ? `${(metrics.accuracy * 100).toFixed(2)}%` : "Fallback"}
            </p>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="p-4">
            <p className="text-xs text-slate-400">Driver Acceptance</p>
            <p className="mt-1 font-display text-2xl font-bold text-emerald-300">
              {sys?.acceptance_rate_pct !== null && sys?.acceptance_rate_pct !== undefined
                ? `${sys.acceptance_rate_pct}%`
                : "No feedback"}
            </p>
          </CardContent>
        </Card>
      </div>

      {/* Create New Lot Form */}
      {showCreate && (
        <Card className="border-cyan-500/40">
          <CardHeader>
            <CardTitle className="text-base">Register New Parking Facility</CardTitle>
            <CardDescription>
              Persists to SQLite and updates recommendation candidates immediately.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <form onSubmit={handleCreate} className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              <div className="space-y-1">
                <label className="text-xs text-slate-400">Facility Name</label>
                <Input
                  required
                  value={newName}
                  onChange={(e) => setNewName(e.target.value)}
                  placeholder="Metro West Deck"
                />
              </div>
              <div className="space-y-1">
                <label className="text-xs text-slate-400">Area</label>
                <Input required value={newArea} onChange={(e) => setNewArea(e.target.value)} />
              </div>
              <div className="space-y-1">
                <label className="text-xs text-slate-400">Total Slots</label>
                <Input
                  type="number"
                  min={5}
                  value={newTotal}
                  onChange={(e) => setNewTotal(Number(e.target.value))}
                />
              </div>
              <div className="space-y-1">
                <label className="text-xs text-slate-400">Initial Occupied</label>
                <Input
                  type="number"
                  min={0}
                  max={newTotal}
                  value={newOcc}
                  onChange={(e) => setNewOcc(Number(e.target.value))}
                />
              </div>
              <div className="space-y-1">
                <label className="text-xs text-slate-400">Tariff (₹/hr)</label>
                <Input
                  type="number"
                  min={0}
                  value={newPrice}
                  onChange={(e) => setNewPrice(Number(e.target.value))}
                />
              </div>
              <div className="space-y-1">
                <label className="text-xs text-slate-400">Distance (m)</label>
                <Input
                  type="number"
                  min={10}
                  value={newDist}
                  onChange={(e) => setNewDist(Number(e.target.value))}
                />
              </div>
              <div className="space-y-1">
                <label className="text-xs text-slate-400">Latitude / Longitude</label>
                <div className="flex gap-2">
                  <Input
                    type="number"
                    step="0.0001"
                    value={newLat}
                    onChange={(e) => setNewLat(Number(e.target.value))}
                  />
                  <Input
                    type="number"
                    step="0.0001"
                    value={newLon}
                    onChange={(e) => setNewLon(Number(e.target.value))}
                  />
                </div>
              </div>
              <div className="space-y-1">
                <label className="text-xs text-slate-400">Vehicle Support</label>
                <div className="flex flex-wrap gap-1.5 pt-1">
                  {["car", "bike", "ev", "suv"].map((vt) => (
                    <button
                      key={vt}
                      type="button"
                      onClick={() => toggleVehicle(vt)}
                      className={`rounded-md border px-2 py-1 text-xs uppercase ${
                        newVehicles.includes(vt)
                          ? "border-cyan-500/60 bg-cyan-500/20 text-cyan-200"
                          : "border-slate-800 text-slate-400"
                      }`}
                    >
                      {vt}
                    </button>
                  ))}
                </div>
              </div>
              <div className="sm:col-span-2 lg:col-span-4">
                <Button type="submit" variant="emerald">
                  <Check className="h-4 w-4" />
                  Create Facility
                </Button>
              </div>
            </form>
          </CardContent>
        </Card>
      )}

      {/* Live Slot Control & Facility Table */}
      <div className="grid gap-6 lg:grid-cols-12">
        <Card className="lg:col-span-5">
          <CardHeader className="border-b border-slate-800/80">
            <CardTitle className="flex items-center gap-2 text-base">
              <Building2 className="h-4 w-4 text-cyan-400" />
              Live Slot &amp; Status Control
            </CardTitle>
            <CardDescription>
              Updates persist transactionally and invalidate stale agent plans.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4 pt-5">
            {activeLot ? (
              <>
                <div className="space-y-1.5">
                  <label className="text-xs text-slate-400">Select Facility</label>
                  <Select
                    value={activeLot.lot_id}
                    onChange={(e) => setSelectedLotId(Number(e.target.value))}
                  >
                    {lots.map((l) => (
                      <option key={l.lot_id} value={l.lot_id}>
                        #{l.lot_id} · {l.name} ({l.area})
                      </option>
                    ))}
                  </Select>
                </div>

                <div className="space-y-1.5">
                  <div className="flex justify-between text-xs">
                    <span className="text-slate-400">Occupied Slots</span>
                    <span className="font-mono text-cyan-300">
                      {occInput} / {activeLot.total_slots} (Free:{" "}
                      {Math.max(0, activeLot.total_slots - occInput)})
                    </span>
                  </div>
                  <input
                    type="range"
                    min={0}
                    max={activeLot.total_slots}
                    value={occInput}
                    onChange={(e) => setOccInput(Number(e.target.value))}
                    className="parksmart-slider w-full"
                  />
                </div>

                <div className="grid grid-cols-2 gap-3">
                  <div className="space-y-1">
                    <label className="text-xs text-slate-400">Price (₹/hr)</label>
                    <Input
                      type="number"
                      min={0}
                      step={5}
                      value={priceInput}
                      onChange={(e) => setPriceInput(Number(e.target.value))}
                    />
                  </div>
                  <div className="space-y-1">
                    <label className="text-xs text-slate-400">Gate Status</label>
                    <button
                      type="button"
                      onClick={() => setOpenInput((v) => !v)}
                      className={`flex h-10 w-full items-center justify-center rounded-lg border text-xs font-semibold ${
                        openInput
                          ? "border-emerald-500/50 bg-emerald-500/15 text-emerald-300"
                          : "border-rose-500/50 bg-rose-500/15 text-rose-300"
                      }`}
                    >
                      {openInput ? "OPEN FOR ENTRY" : "CLOSED"}
                    </button>
                  </div>
                </div>

                {activeLot.vehicle_slots.length > 0 && (
                  <div className="rounded-xl border border-slate-800 bg-slate-950/60 p-3">
                    <p className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                      Per-Vehicle Allocation
                    </p>
                    <div className="grid grid-cols-2 gap-2 text-xs">
                      {activeLot.vehicle_slots.map((vs) => (
                        <div
                          key={vs.vehicle_type}
                          className="flex items-center justify-between rounded-lg bg-slate-900/90 px-2.5 py-1.5"
                        >
                          <span className="font-semibold uppercase text-slate-300">
                            {vs.vehicle_type}
                          </span>
                          <span className="font-mono text-emerald-400">
                            {vs.available_slots}/{vs.total_slots}
                          </span>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                <div className="flex gap-2 pt-1">
                  <Button className="flex-1" onClick={handleSave} disabled={saving}>
                    <Save className="h-4 w-4" />
                    {saving ? "Applying..." : "Apply & Re-Plan"}
                  </Button>
                  <Button
                    variant="destructive"
                    size="icon"
                    title="Delete facility"
                    onClick={() => onDeleteLot(activeLot.lot_id)}
                  >
                    <Trash2 className="h-4 w-4" />
                  </Button>
                </div>
              </>
            ) : (
              <p className="text-sm text-slate-400">No parking lots configured.</p>
            )}
          </CardContent>
        </Card>

        <Card className="lg:col-span-7">
          <CardHeader className="border-b border-slate-800/80">
            <CardTitle className="flex items-center gap-2 text-base">
              <Activity className="h-4 w-4 text-emerald-400" />
              All Facilities Snapshot
            </CardTitle>
          </CardHeader>
          <CardContent className="max-h-[420px] overflow-auto p-0">
            <table className="w-full text-left text-xs">
              <thead className="sticky top-0 bg-slate-950/95 text-[11px] uppercase text-slate-400">
                <tr>
                  <th className="px-4 py-3">Lot</th>
                  <th className="px-3 py-3">Area</th>
                  <th className="px-3 py-3">Status</th>
                  <th className="px-3 py-3">Free / Total</th>
                  <th className="px-3 py-3">Tariff</th>
                  <th className="px-3 py-3">Demand</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {lots.map((lot) => (
                  <tr
                    key={lot.lot_id}
                    onClick={() => setSelectedLotId(lot.lot_id)}
                    className={`cursor-pointer transition-colors hover:bg-slate-800/40 ${
                      lot.lot_id === activeLot?.lot_id ? "bg-cyan-500/10" : ""
                    }`}
                  >
                    <td className="px-4 py-2.5 font-medium text-white">{lot.name}</td>
                    <td className="px-3 py-2.5 text-slate-400">{lot.area}</td>
                    <td className="px-3 py-2.5">
                      <Badge variant={lot.is_open ? "low" : "high"}>
                        {lot.is_open ? "Open" : "Closed"}
                      </Badge>
                    </td>
                    <td className="px-3 py-2.5 font-mono text-slate-200">
                      {lot.available_slots}/{lot.total_slots}
                    </td>
                    <td className="px-3 py-2.5 text-slate-300">₹{lot.price_per_hour}</td>
                    <td className="px-3 py-2.5">
                      <Badge
                        variant={
                          lot.demand?.level === "Low"
                            ? "low"
                            : lot.demand?.level === "High"
                              ? "high"
                              : "medium"
                        }
                      >
                        {lot.demand?.level ?? "—"}
                      </Badge>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </CardContent>
        </Card>
      </div>

      {/* Analytics & Random Forest Model Evaluation */}
      {loading && !analytics ? (
        <div className="grid gap-5 lg:grid-cols-2">
          <Skeleton className="h-72 w-full" />
          <Skeleton className="h-72 w-full" />
        </div>
      ) : analytics ? (
        <>
          <div className="grid gap-5 lg:grid-cols-2">
            <Card>
              <CardHeader>
                <CardTitle className="flex items-center gap-2 text-base">
                  <BarChart3 className="h-4 w-4 text-cyan-400" />
                  Hourly Demand Curve (90-Day Simulation)
                </CardTitle>
              </CardHeader>
              <CardContent className="h-[280px]">
                <ResponsiveContainer width="100%" height="100%">
                  <AreaChart data={analytics.hourly_profile}>
                    <defs>
                      <linearGradient id="occFill" x1="0" y1="0" x2="0" y2="1">
                        <stop offset="5%" stopColor="#06b6d4" stopOpacity={0.45} />
                        <stop offset="95%" stopColor="#06b6d4" stopOpacity={0.02} />
                      </linearGradient>
                    </defs>
                    <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                    <XAxis dataKey="hour" stroke="#94a3b8" fontSize={11} />
                    <YAxis stroke="#94a3b8" fontSize={11} unit="%" />
                    <Tooltip contentStyle={TOOLTIP_STYLE} />
                    <Area
                      type="monotone"
                      dataKey="occupancy_pct"
                      name="Avg Occupancy %"
                      stroke="#06b6d4"
                      strokeWidth={2}
                      fill="url(#occFill)"
                    />
                  </AreaChart>
                </ResponsiveContainer>
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <CardTitle className="text-base">Area Occupancy vs. Capacity</CardTitle>
              </CardHeader>
              <CardContent className="h-[280px]">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={analytics.area_summary}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                    <XAxis dataKey="area" stroke="#94a3b8" fontSize={11} />
                    <YAxis stroke="#94a3b8" fontSize={11} />
                    <Tooltip contentStyle={TOOLTIP_STYLE} />
                    <Bar dataKey="occupied_slots" name="Occupied" stackId="a" fill="#3b82f6" />
                    <Bar dataKey="available_slots" name="Available" stackId="a" fill="#10b981" />
                  </BarChart>
                </ResponsiveContainer>
              </CardContent>
            </Card>
          </div>

          <div className="grid gap-5 lg:grid-cols-2">
            <Card>
              <CardHeader>
                <CardTitle className="text-base">Recent Occupancy Trend</CardTitle>
              </CardHeader>
              <CardContent className="h-[260px]">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={analytics.recent_trend}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                    <XAxis dataKey="label" stroke="#94a3b8" fontSize={10} hide />
                    <YAxis stroke="#94a3b8" fontSize={11} unit="%" />
                    <Tooltip contentStyle={TOOLTIP_STYLE} />
                    <Line
                      type="monotone"
                      dataKey="occupancy_pct"
                      name="Occupancy %"
                      stroke="#10b981"
                      strokeWidth={2}
                      dot={false}
                    />
                  </LineChart>
                </ResponsiveContainer>
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <CardTitle className="flex items-center gap-2 text-base">
                  <Brain className="h-4 w-4 text-blue-400" />
                  Random Forest Model Evaluation
                </CardTitle>
                <CardDescription>
                  {metrics
                    ? `Accuracy ${(metrics.accuracy * 100).toFixed(2)}% vs. Majority Baseline ${(
                        metrics.baseline_accuracy * 100
                      ).toFixed(2)}% (Macro F1: ${metrics.macro_f1.toFixed(4)})`
                    : "Model metadata unavailable — run scripts/train_model.py"}
                </CardDescription>
              </CardHeader>
              <CardContent className="h-[260px]">
                {meta?.top_features ? (
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart
                      data={meta.top_features.slice(0, 6)}
                      layout="vertical"
                      margin={{ left: 20 }}
                    >
                      <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                      <XAxis type="number" stroke="#94a3b8" fontSize={11} />
                      <YAxis
                        type="category"
                        dataKey="feature"
                        width={110}
                        stroke="#cbd5e1"
                        fontSize={11}
                      />
                      <Tooltip contentStyle={TOOLTIP_STYLE} />
                      <Bar dataKey="importance" name="Importance" fill="#06b6d4" radius={[0, 4, 4, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                ) : (
                  <p className="text-sm text-slate-400">No feature importance data found.</p>
                )}
              </CardContent>
            </Card>
          </div>
        </>
      ) : null}

      {/* Live Operations & Activity Monitor ("What's Going On") */}
      <AdminActivityPanel
        currentUser={currentUser}
        authToken={authToken}
        refreshSignal={refreshSignal}
        wsConnected={wsConnected}
        onAuthExpired={onAuthExpired}
      />

      {/* Reservation, Slot Inventory, Tariff & User Access Console */}
      <AdminReservationsPanel
        currentUser={currentUser}
        bearerToken={authToken}
        refreshSignal={refreshSignal}
        onNotify={onNotify}
        onChanged={onReservationChanged}
      />
    </motion.div>
  );
}
