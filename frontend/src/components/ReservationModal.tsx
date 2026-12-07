import { useCallback, useEffect, useMemo, useState } from "react";
import { motion } from "framer-motion";
import {
  AlertTriangle,
  CalendarClock,
  CarFront,
  CheckCircle2,
  Clock,
  ExternalLink,
  Info,
  Loader2,
  MapPin,
  Navigation,
  ShieldAlert,
  X,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input, Select, Skeleton } from "@/components/ui/input";
import { api } from "@/lib/api";
import type {
  BookingRecord,
  ManagedFacilitySlots,
  ParkingSlotItem,
  PendingBookingDraft,
  UserAccount,
  VehicleType,
} from "@/types/parking";

interface ReservationModalProps {
  placeId: string;
  distanceLabel?: string;
  etaLabel?: string;
  initialDraft?: Partial<PendingBookingDraft> | null;
  currentUser: UserAccount | null;
  authToken: string | null;
  initialVehicleType?: VehicleType;
  refreshSignal?: number;
  onClose: () => void;
  onRequireAuth: (draft: PendingBookingDraft) => void;
  onBooked: (booking: BookingRecord) => void;
}

function splitDate(date: Date): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}

function splitTime(date: Date): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

function slotColorClass(slot: ParkingSlotItem, isSelected: boolean): string {
  if (isSelected) {
    return "border-cyan-300 bg-cyan-500/25 ring-2 ring-cyan-400 text-white shadow-lg shadow-cyan-500/25";
  }
  if (!slot.available_for_window && slot.status === "RESERVED") {
    return "border-blue-500/60 bg-blue-500/20 text-blue-200 cursor-not-allowed opacity-85";
  }
  if (slot.status === "AVAILABLE" || (slot.status === "RESERVED" && slot.available_for_window)) {
    return "border-emerald-500/60 bg-emerald-500/15 text-emerald-200 hover:border-emerald-400";
  }
  if (slot.status === "RESERVED") {
    return "border-blue-500/60 bg-blue-500/20 text-blue-200 cursor-not-allowed";
  }
  if (slot.status === "HELD") {
    return "border-amber-500/70 bg-amber-500/20 text-amber-200 cursor-not-allowed";
  }
  if (slot.status === "OCCUPIED") {
    return "border-rose-500/60 bg-rose-500/20 text-rose-200 cursor-not-allowed opacity-80";
  }
  return "border-slate-700 bg-slate-800/70 text-slate-400 cursor-not-allowed opacity-70";
}

export function ReservationModal({
  placeId,
  distanceLabel,
  etaLabel,
  initialDraft,
  currentUser,
  authToken,
  initialVehicleType = "car",
  refreshSignal = 0,
  onClose,
  onRequireAuth,
  onBooked,
}: ReservationModalProps) {
  const defaultTimes = useMemo(() => {
    const start = new Date();
    start.setMinutes(start.getMinutes() + 15, 0, 0);
    const end = new Date(start.getTime() + 2 * 3600 * 1000);
    return {
      entryDate: splitDate(start),
      entryTime: splitTime(start),
      exitDate: splitDate(end),
      exitTime: splitTime(end),
    };
  }, []);

  const [entryDate, setEntryDate] = useState(initialDraft?.entryDate ?? defaultTimes.entryDate);
  const [entryTime, setEntryTime] = useState(initialDraft?.entryTime ?? defaultTimes.entryTime);
  const [exitDate, setExitDate] = useState(initialDraft?.exitDate ?? defaultTimes.exitDate);
  const [exitTime, setExitTime] = useState(initialDraft?.exitTime ?? defaultTimes.exitTime);
  const [vehicleType, setVehicleType] = useState<VehicleType>(
    initialDraft?.vehicleType ?? initialVehicleType,
  );
  const [vehicleNumber, setVehicleNumber] = useState(
    initialDraft?.vehicleNumber ?? "KA-01-MJ-4021",
  );

  const [facilityData, setFacilityData] = useState<ManagedFacilitySlots | null>(null);
  const [unavailableInventory, setUnavailableInventory] = useState(false);
  const [selectedSlotId, setSelectedSlotId] = useState<number | null>(
    initialDraft?.selectedSlotId ?? null,
  );
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const toSafeIso = (dateStr: string, timeStr: string): string | null => {
    if (!dateStr || !timeStr) return null;
    const dt = new Date(`${dateStr}T${timeStr}:00`);
    return Number.isFinite(dt.getTime()) ? dt.toISOString() : null;
  };

  const entryIso = useMemo(() => toSafeIso(entryDate, entryTime), [entryDate, entryTime]);
  const exitIso = useMemo(() => toSafeIso(exitDate, exitTime), [exitDate, exitTime]);

  const loadSlots = useCallback(async (opts?: { preserveError?: boolean }) => {
    setLoading(true);
    if (!opts?.preserveError) {
      setErrorMsg(null);
    }
    setUnavailableInventory(false);
    const hasValidWindow =
      entryIso !== null &&
      exitIso !== null &&
      new Date(exitIso).getTime() > new Date(entryIso).getTime();
    try {
      const data = await api.getFacilitySlots({
        placeId,
        entryTime: hasValidWindow ? (entryIso ?? undefined) : undefined,
        exitTime: hasValidWindow ? (exitIso ?? undefined) : undefined,
      });
      setFacilityData(data);
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Could not load facility slots.";
      const meta = initialDraft?.facilityMeta;
      if (msg.toLowerCase().includes("managed") && meta) {
        try {
          const onboarded = await api.onboardFacility({
            place_id: placeId,
            name: meta.name,
            address: meta.address,
            area: meta.area,
            latitude: meta.latitude,
            longitude: meta.longitude,
            facility_type: meta.facilityType,
            price_per_hour: meta.pricePerHour,
            entry_time: hasValidWindow ? (entryIso ?? undefined) : undefined,
            exit_time: hasValidWindow ? (exitIso ?? undefined) : undefined,
          });
          setFacilityData(onboarded);
          return;
        } catch (onboardErr) {
          setErrorMsg(
            onboardErr instanceof Error
              ? onboardErr.message
              : "Could not initialize slots for this facility.",
          );
          return;
        }
      }
      if (msg.toLowerCase().includes("managed")) {
        setUnavailableInventory(true);
        setFacilityData(null);
      } else {
        setErrorMsg(msg);
      }
    } finally {
      setLoading(false);
    }
  }, [placeId, entryIso, exitIso, initialDraft?.facilityMeta]);

  useEffect(() => {
    void loadSlots();
  }, [loadSlots, refreshSignal]);

  const compatibleSlots = useMemo(() => {
    if (!facilityData) return [];
    return facilityData.slots;
  }, [facilityData]);

  const selectedSlot = useMemo(
    () => compatibleSlots.find((s) => s.slot_id === selectedSlotId) ?? null,
    [compatibleSlots, selectedSlotId],
  );

  // Preserve chosen slot if valid; otherwise auto-pick first available compatible slot
  useEffect(() => {
    if (!facilityData) return;
    if (
      selectedSlot &&
      selectedSlot.available_for_window &&
      selectedSlot.vehicle_type === vehicleType
    ) {
      return;
    }
    const firstValid = facilityData.slots.find(
      (s) => s.available_for_window && s.vehicle_type === vehicleType,
    );
    setSelectedSlotId(firstValid ? firstValid.slot_id : null);
  }, [facilityData, vehicleType, selectedSlot]);

  const durationHours = useMemo(() => {
    if (!entryIso || !exitIso) return 0;
    const start = new Date(entryIso).getTime();
    const end = new Date(exitIso).getTime();
    if (!Number.isFinite(start) || !Number.isFinite(end) || end <= start) return 0;
    return Math.max(0.25, (end - start) / 3600000);
  }, [entryIso, exitIso]);

  const estimatedFee = useMemo(() => {
    if (!selectedSlot || durationHours <= 0) return 0;
    return Number((Math.max(0.5, durationHours) * selectedSlot.hourly_price).toFixed(2));
  }, [selectedSlot, durationHours]);

  const handleConfirm = async () => {
    if (!authToken || !currentUser) {
      onRequireAuth({
        placeId,
        distanceLabel,
        etaLabel,
        selectedSlotId,
        vehicleType,
        vehicleNumber,
        entryDate,
        entryTime,
        exitDate,
        exitTime,
      });
      return;
    }
    if (!entryIso || !exitIso || durationHours <= 0) {
      setErrorMsg("Please select valid entry and exit dates and times (exit must be after entry).");
      return;
    }
    if (!vehicleNumber.trim()) {
      setErrorMsg("Please enter your vehicle registration number.");
      return;
    }
    if (!selectedSlot) {
      setErrorMsg(
        `No available ${vehicleType.toUpperCase()} slot is selected for this time window. Please select another slot, vehicle type, or time range.`,
      );
      return;
    }
    setSubmitting(true);
    setErrorMsg(null);
    try {
      const booking = await api.createBookingJwt(
        {
          slot_id: selectedSlot.slot_id,
          vehicle_type: vehicleType,
          vehicle_number: vehicleNumber.trim().toUpperCase(),
          entry_time: entryIso,
          exit_time: exitIso,
        },
        authToken,
      );
      onBooked(booking);
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Reservation failed.";
      const lower = msg.toLowerCase();
      if (lower.includes("token") || lower.includes("expired") || lower.includes("unauthorized") || lower.includes("401")) {
        onRequireAuth({
          placeId,
          distanceLabel,
          etaLabel,
          selectedSlotId,
          vehicleType,
          vehicleNumber,
          entryDate,
          entryTime,
          exitDate,
          exitTime,
        });
        return;
      }
      setErrorMsg(msg);
      await loadSlots({ preserveError: true });
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-end justify-center bg-slate-950/70 p-2 backdrop-blur-sm sm:items-center sm:p-4">
      <motion.div
        initial={{ opacity: 0, scale: 0.97, y: 16 }}
        animate={{ opacity: 1, scale: 1, y: 0 }}
        className="max-h-[92vh] w-full max-w-4xl overflow-y-auto rounded-2xl border border-cyan-500/35 bg-slate-900/95 shadow-2xl"
      >
        {/* Header */}
        <div className="flex items-start justify-between border-b border-slate-800 px-6 py-4">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <Badge variant="default">Quick Parking Reservation</Badge>
              {facilityData?.is_simulated ? (
                <Badge variant="slate">Simulated Demonstration Inventory</Badge>
              ) : facilityData ? (
                <Badge variant="low">Operator-Confirmed Inventory</Badge>
              ) : (
                <Badge variant="slate">UNKNOWN Inventory</Badge>
              )}
              <Badge variant="low">No Prepayment Required</Badge>
            </div>
            <h2 className="mt-1.5 font-display text-xl font-bold text-white">
              {facilityData?.name ??
                (unavailableInventory ? "Unmanaged Public Parking Spot" : "Loading Facility...")}
            </h2>
            {facilityData && (
              <p className="mt-0.5 flex flex-wrap items-center gap-x-3 text-xs text-slate-400">
                <span className="flex items-center gap-1">
                  <MapPin className="h-3.5 w-3.5 text-cyan-400" />
                  {facilityData.address}
                </span>
                {distanceLabel && (
                  <span className="flex items-center gap-1 text-slate-300">
                    <Navigation className="h-3.5 w-3.5 text-blue-400" />
                    {distanceLabel}
                  </span>
                )}
                {etaLabel && (
                  <span className="flex items-center gap-1 text-emerald-300">
                    <Clock className="h-3.5 w-3.5" />
                    {etaLabel}
                  </span>
                )}
              </p>
            )}
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-800 hover:text-white"
            aria-label="Close booking modal"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        {unavailableInventory ? (
          <div className="space-y-4 p-6 text-sm">
            <div className="flex items-start gap-3 rounded-2xl border border-amber-500/40 bg-amber-500/10 p-4 text-amber-100">
              <ShieldAlert className="mt-0.5 h-5 w-5 shrink-0 text-amber-400" />
              <div>
                <p className="font-semibold text-amber-300">
                  UNKNOWN Availability · Online booking unavailable
                </p>
                <p className="mt-1 text-xs text-amber-200/85">
                  This location is a public OpenStreetMap / quiet inner-road spot without managed or
                  operator-connected slot inventory. ParkSmart AI never fabricates slot numbers or
                  fake online reservations for unverified locations.
                </p>
              </div>
            </div>
            <div className="flex flex-wrap justify-end gap-2">
              <a
                href={`https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(placeId)}`}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1.5 rounded-xl border border-slate-700 bg-slate-950 px-4 py-2 text-xs font-medium text-cyan-300 hover:border-cyan-500/40"
              >
                <ExternalLink className="h-3.5 w-3.5" />
                Open Google Maps
              </a>
              <Button variant="secondary" onClick={onClose}>
                Back to Map
              </Button>
            </div>
          </div>
        ) : (
          <div className="grid gap-6 p-6 lg:grid-cols-12">
            {/* Left: Dates, Times, Vehicle & Individual Slot Grid */}
            <div className="space-y-5 lg:col-span-7">
              <div className="grid gap-3 sm:grid-cols-2">
                <div className="space-y-1">
                  <label className="flex items-center gap-1 text-xs text-slate-400">
                    <CalendarClock className="h-3.5 w-3.5 text-cyan-400" /> Entry Date
                  </label>
                  <Input
                    type="date"
                    value={entryDate}
                    onChange={(e) => setEntryDate(e.target.value)}
                  />
                </div>
                <div className="space-y-1">
                  <label className="flex items-center gap-1 text-xs text-slate-400">
                    <Clock className="h-3.5 w-3.5 text-cyan-400" /> Entry Time
                  </label>
                  <Input
                    type="time"
                    value={entryTime}
                    onChange={(e) => setEntryTime(e.target.value)}
                  />
                </div>
                <div className="space-y-1">
                  <label className="flex items-center gap-1 text-xs text-slate-400">
                    <CalendarClock className="h-3.5 w-3.5 text-blue-400" /> Exit Date
                  </label>
                  <Input
                    type="date"
                    value={exitDate}
                    onChange={(e) => setExitDate(e.target.value)}
                  />
                </div>
                <div className="space-y-1">
                  <label className="flex items-center gap-1 text-xs text-slate-400">
                    <Clock className="h-3.5 w-3.5 text-blue-400" /> Exit Time
                  </label>
                  <Input
                    type="time"
                    value={exitTime}
                    onChange={(e) => setExitTime(e.target.value)}
                  />
                </div>
                <div className="space-y-1">
                  <label className="text-xs text-slate-400">Vehicle Type</label>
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
                <div className="space-y-1">
                  <label className="text-xs text-slate-400">Vehicle Number</label>
                  <Input
                    value={vehicleNumber}
                    onChange={(e) => setVehicleNumber(e.target.value.toUpperCase())}
                    placeholder="KA-01-MJ-4021"
                  />
                </div>
              </div>

              {/* Interactive Individual Slot Grid */}
              <div className="space-y-3 rounded-2xl border border-slate-800 bg-slate-950/75 p-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h3 className="font-display text-sm font-semibold text-white">
                    Select Parking Slot
                  </h3>
                  <div className="flex flex-wrap gap-2 text-[11px] text-slate-300">
                    <span className="flex items-center gap-1">
                      <span className="h-2.5 w-2.5 rounded-sm bg-emerald-500" /> Available
                    </span>
                    <span className="flex items-center gap-1">
                      <span className="h-2.5 w-2.5 rounded-sm bg-blue-500" /> Reserved
                    </span>
                    <span className="flex items-center gap-1">
                      <span className="h-2.5 w-2.5 rounded-sm bg-rose-500" /> Occupied
                    </span>
                    <span className="flex items-center gap-1">
                      <span className="h-2.5 w-2.5 rounded-sm bg-amber-500" /> Held
                    </span>
                    <span className="flex items-center gap-1">
                      <span className="h-2.5 w-2.5 rounded-sm bg-slate-600" /> Unknown/Maint
                    </span>
                  </div>
                </div>

                {loading ? (
                  <div className="grid grid-cols-3 gap-2.5 sm:grid-cols-4">
                    {[1, 2, 3, 4, 5, 6, 7, 8].map((n) => (
                      <Skeleton key={n} className="h-16 w-full" />
                    ))}
                  </div>
                ) : (
                  <div className="grid grid-cols-3 gap-2.5 sm:grid-cols-4">
                    {compatibleSlots.map((slot) => {
                      const isSelected = slot.slot_id === selectedSlotId;
                      const matchesVehicle = slot.vehicle_type === vehicleType;
                      const clickable = slot.available_for_window && matchesVehicle;

                      return (
                        <button
                          key={slot.slot_id}
                          type="button"
                          disabled={!clickable}
                          onClick={() => setSelectedSlotId(slot.slot_id)}
                          className={`flex flex-col items-start justify-between rounded-xl border p-2.5 text-left transition-all ${slotColorClass(
                            slot,
                            isSelected,
                          )} ${!matchesVehicle ? "opacity-40" : ""}`}
                        >
                          <div className="flex w-full items-center justify-between">
                            <span className="font-mono text-xs font-bold">{slot.slot_number}</span>
                            <span className="text-[10px] uppercase">{slot.vehicle_type}</span>
                          </div>
                          <div className="mt-1.5 flex w-full items-center justify-between text-[10px]">
                            <span>
                              {slot.status === "RESERVED" && slot.available_for_window
                                ? "FREE NOW"
                                : slot.status}
                            </span>
                            <span>₹{slot.hourly_price}/h</span>
                          </div>
                        </button>
                      );
                    })}
                  </div>
                )}
                {!loading &&
                  facilityData &&
                  !facilityData.slots.some(
                    (s) => s.available_for_window && s.vehicle_type === vehicleType,
                  ) && (
                    <div className="rounded-xl border border-amber-500/35 bg-amber-500/10 p-2.5 text-xs text-amber-200">
                      No available{" "}
                      <span className="font-semibold uppercase">{vehicleType}</span> bays found in
                      this facility for the selected time window. Try switching Vehicle Type or
                      adjusting entry/exit times.
                    </div>
                  )}
              </div>
            </div>

            {/* Right: Booking Summary & Confirmation */}
            <div className="flex flex-col justify-between space-y-4 rounded-2xl border border-slate-800 bg-slate-950/80 p-5 lg:col-span-5">
              <div className="space-y-3.5">
                <h3 className="flex items-center gap-2 font-display text-base font-semibold text-white">
                  <CarFront className="h-4 w-4 text-cyan-400" />
                  Booking Summary
                </h3>

                <div className="space-y-2 text-xs">
                  <div className="flex justify-between gap-2 text-slate-400">
                    <span>Facility</span>
                    <span className="text-right font-medium text-white">
                      {facilityData?.name ?? "—"}
                    </span>
                  </div>
                  <div className="flex justify-between gap-2 text-slate-400">
                    <span>Address</span>
                    <span className="max-w-[200px] truncate text-right text-slate-300">
                      {facilityData?.address ?? "—"}
                    </span>
                  </div>
                  <div className="flex justify-between text-slate-400">
                    <span>Selected Slot</span>
                    <span className="font-mono font-bold text-cyan-300">
                      {selectedSlot ? selectedSlot.slot_number : "None selected"}
                    </span>
                  </div>
                  <div className="flex justify-between text-slate-400">
                    <span>Vehicle Type</span>
                    <span className="uppercase text-slate-200">
                      {selectedSlot ? selectedSlot.vehicle_type : vehicleType}
                    </span>
                  </div>
                  <div className="flex justify-between text-slate-400">
                    <span>Entry</span>
                    <span className="text-slate-200">
                      {entryDate} · {entryTime}
                    </span>
                  </div>
                  <div className="flex justify-between text-slate-400">
                    <span>Exit</span>
                    <span className="text-slate-200">
                      {exitDate} · {exitTime}
                    </span>
                  </div>
                  <div className="flex justify-between text-slate-400">
                    <span>Hourly Tariff</span>
                    <span className="text-slate-200">
                      {selectedSlot ? `₹${selectedSlot.hourly_price}/hr` : "—"}
                    </span>
                  </div>
                  <div className="border-t border-slate-800 pt-2.5">
                    <div className="flex items-baseline justify-between">
                      <span className="text-sm font-medium text-slate-300">
                        Estimated Total Amount
                      </span>
                      <span className="font-display text-2xl font-bold text-emerald-400">
                        ₹{estimatedFee.toFixed(2)}
                      </span>
                    </div>
                  </div>
                </div>

                <div className="flex items-start gap-2 rounded-xl border border-cyan-500/25 bg-cyan-500/10 p-3 text-xs text-cyan-100">
                  <Info className="mt-0.5 h-4 w-4 shrink-0 text-cyan-400" />
                  <span>Online payment is not required at this stage.</span>
                </div>

                {errorMsg && (
                  <div className="flex items-start gap-2 rounded-xl border border-rose-500/40 bg-rose-500/15 p-3 text-xs text-rose-200">
                    <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-rose-400" />
                    <span>{errorMsg}</span>
                  </div>
                )}
              </div>

              <div className="space-y-2 pt-2">
                <Button
                  className="w-full"
                  size="lg"
                  disabled={submitting}
                  onClick={() => void handleConfirm()}
                >
                  {submitting ? (
                    <Loader2 className="h-4 w-4 animate-spin" />
                  ) : (
                    <CheckCircle2 className="h-4 w-4" />
                  )}
                  {submitting ? "Confirming Slot..." : "CONFIRM RESERVATION"}
                </Button>
                <Button variant="ghost" className="w-full" onClick={onClose}>
                  Cancel
                </Button>
              </div>
            </div>
          </div>
        )}
      </motion.div>
    </div>
  );
}
