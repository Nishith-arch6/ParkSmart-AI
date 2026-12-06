import { useCallback, useEffect, useState } from "react";
import {
  CalendarCheck,
  Clock,
  Lock,
  LogIn,
  LogOut,
  Plus,
  RefreshCw,
  Search,
  ShieldCheck,
  Users,
  Wrench,
  XCircle,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Select } from "@/components/ui/input";
import { api } from "@/lib/api";
import type {
  BookingRecord,
  ManagedFacilitySlots,
  ManagedFacilitySummary,
  ReservationStats,
  SlotStatus,
  UserAccount,
} from "@/types/parking";

interface AdminReservationsPanelProps {
  currentUser: UserAccount;
  bearerToken?: string;
  refreshSignal: number;
  onNotify: (kind: "success" | "error" | "info", text: string) => void;
  onChanged: () => void;
}

function slotBg(status: SlotStatus): string {
  if (status === "AVAILABLE") return "border-emerald-500/50 bg-emerald-500/15 text-emerald-200";
  if (status === "RESERVED") return "border-blue-500/50 bg-blue-500/15 text-blue-200";
  if (status === "OCCUPIED") return "border-rose-500/50 bg-rose-500/15 text-rose-200";
  return "border-slate-700 bg-slate-800/70 text-slate-400";
}

export function AdminReservationsPanel({
  currentUser,
  bearerToken,
  refreshSignal,
  onNotify,
  onChanged,
}: AdminReservationsPanelProps) {
  const [stats, setStats] = useState<ReservationStats | null>(null);
  const [bookings, setBookings] = useState<BookingRecord[]>([]);
  const [usersList, setUsersList] = useState<UserAccount[]>([]);
  const [bookingSearch, setBookingSearch] = useState("");
  const [facilities, setFacilities] = useState<ManagedFacilitySummary[]>([]);
  const [selectedFacId, setSelectedFacId] = useState<number | null>(null);
  const [facSlots, setFacSlots] = useState<ManagedFacilitySlots | null>(null);

  // Add slot form
  const [newSlotNum, setNewSlotNum] = useState("");
  const [newSlotVehicle, setNewSlotVehicle] = useState("car");
  const [newSlotPrice, setNewSlotPrice] = useState("40");

  // Tariff form
  const [tariffVehicle, setTariffVehicle] = useState("car");
  const [tariffRate, setTariffRate] = useState("40");

  const isAdmin = currentUser.role.toUpperCase() === "ADMIN";

  const loadAdminData = useCallback(async () => {
    if (!isAdmin) return;
    try {
      const userHdr = { userId: currentUser.user_id, role: currentUser.role, bearerToken };
      const [statsRes, bookingsRes, managedRes, usersRes] = await Promise.all([
        api.adminReservationStats(userHdr),
        api.adminListReservations(userHdr, bookingSearch),
        api.getManagedFacilities(),
        api.adminListUsers(userHdr),
      ]);
      setStats(statsRes);
      setBookings(bookingsRes.bookings);
      setFacilities(managedRes.facilities);
      setUsersList(usersRes.users);

      const targetId = selectedFacId ?? managedRes.facilities[0]?.facility_id ?? null;
      if (targetId !== null) {
        setSelectedFacId(targetId);
        const slotsRes = await api.getFacilitySlots({ facilityId: targetId });
        setFacSlots(slotsRes);
      }
    } catch (err) {
      onNotify("error", err instanceof Error ? err.message : "Could not load admin reservations.");
    }
  }, [bearerToken, bookingSearch, currentUser.role, currentUser.user_id, isAdmin, onNotify, selectedFacId]);

  useEffect(() => {
    void loadAdminData();
  }, [loadAdminData, refreshSignal]);

  if (!isAdmin) {
    return (
      <Card className="border-amber-500/35 bg-amber-500/10">
        <CardContent className="flex items-center gap-3 p-5 text-sm text-amber-200">
          <Lock className="h-5 w-5 shrink-0 text-amber-400" />
          <div>
            <p className="font-semibold text-amber-300">
              Role-Based Authorization: Admin Role Required
            </p>
            <p className="text-xs text-amber-100/80">
              You are currently signed in as <strong>{currentUser.full_name}</strong> (role:{" "}
              <code>{currentUser.role}</code>). Switch to <strong>Operations Admin (admin)</strong>{" "}
              in the top navigation bar to manage slots, tariffs, check-ins, and reservations.
            </p>
          </div>
        </CardContent>
      </Card>
    );
  }

  const userHdr = { userId: currentUser.user_id, role: currentUser.role, bearerToken };

  const handleAction = async (fn: () => Promise<unknown>, msg: string) => {
    try {
      await fn();
      onNotify("success", msg);
      await loadAdminData();
      onChanged();
    } catch (err) {
      onNotify("error", err instanceof Error ? err.message : "Admin operation failed.");
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="font-display text-xl font-bold text-white">
            Reservations, Slot Inventory &amp; Tariff Controls
          </h2>
          <p className="text-xs text-slate-400">
            Role-authorized operations: check-in/out, booking search, slot state, and hourly tariffs.
          </p>
        </div>
        <div className="flex gap-2">
          <Button
            size="sm"
            variant="outline"
            onClick={() =>
              void handleAction(
                () => api.adminExpireBookings(userHdr),
                "Checked & expired past-due reservations.",
              )
            }
          >
            <Clock className="h-3.5 w-3.5 text-amber-400" />
            Run Expiry Sweep
          </Button>
          <Button size="sm" variant="secondary" onClick={() => void loadAdminData()}>
            <RefreshCw className="h-3.5 w-3.5" />
            Refresh
          </Button>
        </div>
      </div>

      {/* Reservation Stats KPIs */}
      {stats && (
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
          <Card>
            <CardContent className="p-3.5">
              <p className="text-[11px] text-slate-400">Confirmed (Upcoming)</p>
              <p className="font-display text-2xl font-bold text-cyan-300">{stats.confirmed}</p>
            </CardContent>
          </Card>
          <Card>
            <CardContent className="p-3.5">
              <p className="text-[11px] text-slate-400">Checked In (Active)</p>
              <p className="font-display text-2xl font-bold text-emerald-400">
                {stats.checked_in}
              </p>
            </CardContent>
          </Card>
          <Card>
            <CardContent className="p-3.5">
              <p className="text-[11px] text-slate-400">Completed</p>
              <p className="font-display text-2xl font-bold text-white">{stats.completed}</p>
            </CardContent>
          </Card>
          <Card>
            <CardContent className="p-3.5">
              <p className="text-[11px] text-slate-400">Cancelled / Expired</p>
              <p className="font-display text-2xl font-bold text-rose-400">
                {stats.cancelled + stats.expired}
              </p>
            </CardContent>
          </Card>
          <Card>
            <CardContent className="p-3.5">
              <p className="text-[11px] text-slate-400">Slots Reserved / Avail</p>
              <p className="font-display text-xl font-bold text-blue-300">
                {stats.slots_reserved} <span className="text-xs text-slate-500">res</span> ·{" "}
                <span className="text-emerald-400">{stats.slots_available}</span>{" "}
                <span className="text-xs text-slate-500">free</span>
              </p>
            </CardContent>
          </Card>
        </div>
      )}

      {/* Slot Inventory & Tariff Editor */}
      <div className="grid gap-5 lg:grid-cols-12">
        <Card className="lg:col-span-7">
          <CardHeader className="flex flex-row items-center justify-between border-b border-slate-800/80 py-3.5">
            <div>
              <CardTitle className="flex items-center gap-2 text-base">
                <Wrench className="h-4 w-4 text-cyan-400" />
                Individual Slot Layout
              </CardTitle>
              <CardDescription>Click a slot status button to toggle operational state</CardDescription>
            </div>
            <div className="w-56">
              <Select
                value={selectedFacId ?? ""}
                onChange={(e) => setSelectedFacId(Number(e.target.value))}
              >
                {facilities.map((f) => (
                  <option key={f.facility_id} value={f.facility_id}>
                    {f.name}
                  </option>
                ))}
              </Select>
            </div>
          </CardHeader>
          <CardContent className="space-y-4 pt-4">
            {facSlots && (
              <>
                <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-3 md:grid-cols-4">
                  {facSlots.slots.map((slot) => (
                    <div
                      key={slot.slot_id}
                      className={`space-y-1.5 rounded-xl border p-2.5 text-xs ${slotBg(slot.status)}`}
                    >
                      <div className="flex items-center justify-between font-bold">
                        <span className="font-mono">{slot.slot_number}</span>
                        <span className="text-[10px] uppercase">{slot.vehicle_type}</span>
                      </div>
                      <div className="flex items-center justify-between text-[10px]">
                        <span>{slot.status}</span>
                        <span>₹{slot.hourly_price}/h</span>
                      </div>
                      <div className="flex gap-1 pt-0.5">
                        {(["AVAILABLE", "OCCUPIED", "MAINTENANCE"] as SlotStatus[]).map((st) => (
                          <button
                            key={st}
                            type="button"
                            onClick={() =>
                              void handleAction(
                                () => api.adminUpdateSlot(slot.slot_id, { status: st }, userHdr),
                                `Slot ${slot.slot_number} set to ${st}.`,
                              )
                            }
                            className="flex-1 rounded bg-slate-950/60 px-1 py-0.5 text-[9px] font-semibold hover:bg-slate-950"
                            title={`Set ${slot.slot_number} to ${st}`}
                          >
                            {st.slice(0, 3)}
                          </button>
                        ))}
                      </div>
                    </div>
                  ))}
                </div>

                {/* Add Slot + Tariff Quick Controls */}
                <div className="grid gap-3 border-t border-slate-800 pt-3 sm:grid-cols-2">
                  <div className="space-y-2 rounded-xl bg-slate-950/60 p-3">
                    <p className="text-xs font-semibold text-white">Add New Slot</p>
                    <div className="flex gap-1.5">
                      <Input
                        placeholder="Slot # (e.g. A-15)"
                        value={newSlotNum}
                        onChange={(e) => setNewSlotNum(e.target.value)}
                      />
                      <Select
                        value={newSlotVehicle}
                        onChange={(e) => setNewSlotVehicle(e.target.value)}
                        className="w-24"
                      >
                        <option value="car">car</option>
                        <option value="bike">bike</option>
                        <option value="ev">ev</option>
                        <option value="suv">suv</option>
                      </Select>
                      <Input
                        type="number"
                        placeholder="₹/hr"
                        value={newSlotPrice}
                        onChange={(e) => setNewSlotPrice(e.target.value)}
                        className="w-20"
                      />
                      <Button
                        size="sm"
                        onClick={() => {
                          if (!newSlotNum.trim()) return;
                          void handleAction(
                            () =>
                              api.adminCreateSlot(
                                {
                                  facility_id: facSlots.facility_id,
                                  slot_number: newSlotNum.trim(),
                                  vehicle_type: newSlotVehicle,
                                  hourly_price: Number(newSlotPrice || 30),
                                  status: "AVAILABLE",
                                },
                                userHdr,
                              ),
                            `Added slot ${newSlotNum.toUpperCase()}.`,
                          );
                          setNewSlotNum("");
                        }}
                      >
                        <Plus className="h-3.5 w-3.5" />
                      </Button>
                    </div>
                  </div>

                  <div className="space-y-2 rounded-xl bg-slate-950/60 p-3">
                    <p className="text-xs font-semibold text-white">Update Vehicle Tariff</p>
                    <div className="flex gap-1.5">
                      <Select
                        value={tariffVehicle}
                        onChange={(e) => setTariffVehicle(e.target.value)}
                      >
                        <option value="car">car</option>
                        <option value="bike">bike</option>
                        <option value="ev">ev</option>
                        <option value="suv">suv</option>
                      </Select>
                      <Input
                        type="number"
                        min={0}
                        value={tariffRate}
                        onChange={(e) => setTariffRate(e.target.value)}
                        placeholder="₹/hr"
                      />
                      <Button
                        size="sm"
                        variant="emerald"
                        onClick={() =>
                          void handleAction(
                            () =>
                              api.adminUpdateTariff(
                                {
                                  facility_id: facSlots.facility_id,
                                  vehicle_type: tariffVehicle,
                                  hourly_rate: Number(tariffRate || 30),
                                },
                                userHdr,
                              ),
                            `Updated ${tariffVehicle.toUpperCase()} tariff to ₹${tariffRate}/hr.`,
                          )
                        }
                      >
                        Save
                      </Button>
                    </div>
                  </div>
                </div>
              </>
            )}
          </CardContent>
        </Card>

        {/* Reservations Management Table */}
        <Card className="flex max-h-[540px] flex-col lg:col-span-5">
          <CardHeader className="space-y-2 border-b border-slate-800/80 py-3.5">
            <CardTitle className="flex items-center gap-2 text-base">
              <CalendarCheck className="h-4 w-4 text-emerald-400" />
              All Reservations ({bookings.length})
            </CardTitle>
            <div className="relative">
              <Search className="absolute left-3 top-2.5 h-4 w-4 text-slate-500" />
              <Input
                value={bookingSearch}
                onChange={(e) => setBookingSearch(e.target.value)}
                placeholder="Search by Booking ID (e.g. PKSM-...)"
                className="pl-9"
              />
            </div>
          </CardHeader>
          <CardContent className="flex-1 space-y-2.5 overflow-y-auto p-4">
            {bookings.length === 0 ? (
              <p className="py-10 text-center text-xs text-slate-400">
                No reservations match your query yet.
              </p>
            ) : (
              bookings.map((b) => (
                <div
                  key={b.booking_id}
                  className="space-y-2 rounded-xl border border-slate-800 bg-slate-950/75 p-3 text-xs"
                >
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <span className="font-mono font-bold text-cyan-300">{b.booking_id}</span>
                      <p className="font-medium text-white">
                        {b.facility_name} · Slot {b.slot_number}
                      </p>
                      <p className="text-slate-400">
                        {b.user_name} · {b.vehicle_type.toUpperCase()} ({b.vehicle_number})
                      </p>
                    </div>
                    <Badge
                      variant={
                        b.booking_status === "CONFIRMED"
                          ? "default"
                          : b.booking_status === "CHECKED_IN"
                            ? "low"
                            : b.booking_status === "COMPLETED"
                              ? "slate"
                              : "high"
                      }
                    >
                      {b.booking_status}
                    </Badge>
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {b.booking_status === "CONFIRMED" && (
                      <Button
                        size="sm"
                        variant="emerald"
                        onClick={() =>
                          void handleAction(
                            () => api.adminCheckin(b.booking_id, userHdr),
                            `Checked in ${b.booking_id}.`,
                          )
                        }
                      >
                        <LogIn className="h-3 w-3" />
                        Check In
                      </Button>
                    )}
                    {(b.booking_status === "CHECKED_IN" || b.booking_status === "CONFIRMED") && (
                      <Button
                        size="sm"
                        variant="secondary"
                        onClick={() =>
                          void handleAction(
                            () => api.adminCheckout(b.booking_id, userHdr),
                            `Checked out ${b.booking_id}; slot restored.`,
                          )
                        }
                      >
                        <LogOut className="h-3 w-3" />
                        Check Out
                      </Button>
                    )}
                    {b.booking_status === "CONFIRMED" && (
                      <Button
                        size="sm"
                        variant="destructive"
                        onClick={() =>
                          void handleAction(
                            () => api.adminCancelReservation(b.booking_id, userHdr),
                            `Admin cancelled ${b.booking_id}.`,
                          )
                        }
                      >
                        <XCircle className="h-3 w-3" />
                        Cancel
                      </Button>
                    )}
                  </div>
                </div>
              ))
            )}
          </CardContent>
        </Card>
      </div>

      {/* User Access & Role Management */}
      <Card>
        <CardHeader className="border-b border-slate-800/80 py-3.5">
          <CardTitle className="flex items-center gap-2 text-base">
            <Users className="h-4 w-4 text-cyan-400" />
            Registered Users &amp; Role Access ({usersList.length})
          </CardTitle>
          <CardDescription>
            Manage USER and ADMIN permissions across registered ParkSmart AI accounts.
          </CardDescription>
        </CardHeader>
        <CardContent className="grid gap-2.5 pt-4 sm:grid-cols-2 lg:grid-cols-3">
          {usersList.map((u) => {
            const uIsAdmin = u.role.toUpperCase() === "ADMIN";
            const isSelf = u.user_id === currentUser.user_id;
            return (
              <div
                key={u.user_id}
                className="flex items-center justify-between gap-2 rounded-xl border border-slate-800 bg-slate-950/75 p-3 text-xs"
              >
                <div className="min-w-0">
                  <p className="truncate font-semibold text-white">{u.full_name}</p>
                  <p className="truncate text-[11px] text-slate-400">{u.email}</p>
                  {u.phone && <p className="text-[10px] text-slate-500">{u.phone}</p>}
                </div>
                <div className="flex shrink-0 items-center gap-1.5">
                  <Badge variant={uIsAdmin ? "low" : "slate"}>{uIsAdmin ? "ADMIN" : "USER"}</Badge>
                  {!isSelf && (
                    <Button
                      size="sm"
                      variant="outline"
                      onClick={() =>
                        void handleAction(
                          () =>
                            api.adminUpdateUserRole(
                              u.user_id,
                              uIsAdmin ? "USER" : "ADMIN",
                              userHdr,
                            ),
                          `Updated ${u.full_name} role to ${uIsAdmin ? "USER" : "ADMIN"}.`,
                        )
                      }
                    >
                      <ShieldCheck className="h-3 w-3 text-cyan-400" />
                      {uIsAdmin ? "Set USER" : "Make ADMIN"}
                    </Button>
                  )}
                </div>
              </div>
            );
          })}
        </CardContent>
      </Card>
    </div>
  );
}
