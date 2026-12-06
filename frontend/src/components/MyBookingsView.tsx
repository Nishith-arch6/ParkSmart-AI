import { useMemo, useState } from "react";
import { motion } from "framer-motion";
import {
  CalendarClock,
  ListChecks,
  MapPin,
  Navigation,
  QrCode,
  RefreshCw,
  XCircle,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import type { BookingRecord, UserAccount } from "@/types/parking";

interface MyBookingsViewProps {
  bookings: BookingRecord[];
  currentUser: UserAccount;
  loading: boolean;
  onRefresh: () => void;
  onViewQr: (booking: BookingRecord) => void;
  onGetDirections: (booking: BookingRecord) => void;
  onCancelBooking: (bookingId: string) => Promise<void>;
  onGoExplore: () => void;
}

type BookingTab = "all" | "upcoming" | "active" | "completed" | "cancelled";

function statusVariant(
  status: string,
): "low" | "default" | "medium" | "high" | "slate" {
  if (status === "CONFIRMED") return "default";
  if (status === "CHECKED_IN") return "low";
  if (status === "COMPLETED") return "slate";
  if (status === "CANCELLED" || status === "EXPIRED") return "high";
  return "medium";
}

function formatTs(iso: string): string {
  try {
    return new Date(iso).toLocaleString(undefined, {
      dateStyle: "medium",
      timeStyle: "short",
    });
  } catch {
    return iso;
  }
}

export function MyBookingsView({
  bookings,
  currentUser,
  loading,
  onRefresh,
  onViewQr,
  onGetDirections,
  onCancelBooking,
  onGoExplore,
}: MyBookingsViewProps) {
  const [tab, setTab] = useState<BookingTab>("all");
  const [cancellingId, setCancellingId] = useState<string | null>(null);

  const nowMs = Date.now();

  const categorized = useMemo(() => {
    const upcoming: BookingRecord[] = [];
    const active: BookingRecord[] = [];
    const completed: BookingRecord[] = [];
    const cancelled: BookingRecord[] = [];

    for (const b of bookings) {
      const entryMs = new Date(b.entry_time).getTime();
      if (b.booking_status === "CHECKED_IN") {
        active.push(b);
      } else if (b.booking_status === "CONFIRMED") {
        if (entryMs > nowMs) upcoming.push(b);
        else active.push(b);
      } else if (b.booking_status === "COMPLETED") {
        completed.push(b);
      } else {
        cancelled.push(b);
      }
    }
    return { all: bookings, upcoming, active, completed, cancelled };
  }, [bookings, nowMs]);

  const displayed = categorized[tab];

  const handleCancel = async (bookingId: string) => {
    setCancellingId(bookingId);
    try {
      await onCancelBooking(bookingId);
    } finally {
      setCancellingId(null);
    }
  };

  const tabs: { id: BookingTab; label: string; count: number }[] = [
    { id: "all", label: "All", count: categorized.all.length },
    { id: "upcoming", label: "Upcoming", count: categorized.upcoming.length },
    { id: "active", label: "Active", count: categorized.active.length },
    { id: "completed", label: "Completed", count: categorized.completed.length },
    { id: "cancelled", label: "Cancelled / Expired", count: categorized.cancelled.length },
  ];

  return (
    <motion.div
      initial={{ opacity: 0, y: 10 }}
      animate={{ opacity: 1, y: 0 }}
      className="space-y-6 pb-14"
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="flex items-center gap-2">
            <Badge variant="default">
              <ListChecks className="h-3.5 w-3.5" />
              {currentUser.full_name} ({currentUser.role})
            </Badge>
            <Badge variant="slate">Online Payment Deferred</Badge>
          </div>
          <h1 className="mt-2 font-display text-2xl font-bold text-white sm:text-3xl">
            My Parking Bookings
          </h1>
          <p className="text-sm text-slate-400">
            Track upcoming, active, completed, and cancelled slot reservations with QR gate passes.
          </p>
        </div>
        <div className="flex gap-2">
          <Button variant="outline" onClick={onRefresh} disabled={loading}>
            <RefreshCw className={`h-4 w-4 ${loading ? "animate-spin" : ""}`} />
            Refresh
          </Button>
          <Button onClick={onGoExplore}>Reserve New Slot</Button>
        </div>
      </div>

      {/* Category Filter Tabs */}
      <div className="flex flex-wrap gap-2">
        {tabs.map((t) => (
          <button
            key={t.id}
            type="button"
            onClick={() => setTab(t.id)}
            className={`rounded-xl border px-3.5 py-2 text-xs font-semibold transition-colors ${
              tab === t.id
                ? "border-cyan-400 bg-cyan-500/20 text-cyan-200"
                : "border-slate-800 bg-slate-900/70 text-slate-400 hover:text-white"
            }`}
          >
            {t.label} ({t.count})
          </button>
        ))}
      </div>

      {displayed.length === 0 ? (
        <Card>
          <CardContent className="space-y-3 py-14 text-center">
            <p className="font-display text-lg font-semibold text-white">
              No reservations in this category
            </p>
            <p className="text-sm text-slate-400">
              Open Explore Bengaluru or Driver AI to select a managed facility and reserve a slot.
            </p>
            <Button onClick={onGoExplore}>Find &amp; Reserve a Slot</Button>
          </CardContent>
        </Card>
      ) : (
        <div className="grid gap-4 md:grid-cols-2">
          {displayed.map((b) => (
            <Card key={b.booking_id} className="border-slate-800/90">
              <CardContent className="space-y-4 p-5">
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-mono text-xs font-bold text-cyan-300">
                        {b.booking_id}
                      </span>
                      <Badge variant={statusVariant(b.booking_status)}>{b.booking_status}</Badge>
                      <Badge variant="blue">Slot {b.slot_number}</Badge>
                    </div>
                    <h3 className="mt-1.5 font-display text-lg font-semibold text-white">
                      {b.facility_name}
                    </h3>
                    <p className="flex items-center gap-1 text-xs text-slate-400">
                      <MapPin className="h-3.5 w-3.5 text-cyan-400" />
                      {b.facility_address}
                    </p>
                  </div>
                  <div className="text-right">
                    <p className="text-[11px] text-slate-500">Est. Fee</p>
                    <p className="font-display text-xl font-bold text-emerald-400">
                      ₹{b.estimated_fee.toFixed(2)}
                    </p>
                    <p className="text-[10px] text-slate-400">Payment: {b.payment_status}</p>
                  </div>
                </div>

                <div className="grid grid-cols-2 gap-2 rounded-xl border border-slate-800 bg-slate-950/75 p-3 text-xs">
                  <div>
                    <span className="flex items-center gap-1 text-slate-500">
                      <CalendarClock className="h-3 w-3" /> Entry
                    </span>
                    <span className="font-medium text-slate-200">{formatTs(b.entry_time)}</span>
                  </div>
                  <div>
                    <span className="flex items-center gap-1 text-slate-500">
                      <CalendarClock className="h-3 w-3" /> Exit
                    </span>
                    <span className="font-medium text-slate-200">{formatTs(b.exit_time)}</span>
                  </div>
                  <div>
                    <span className="text-slate-500">Vehicle: </span>
                    <span className="font-medium text-white">
                      {b.vehicle_type.toUpperCase()} · {b.vehicle_number}
                    </span>
                  </div>
                  <div>
                    <span className="text-slate-500">Slot Status: </span>
                    <span className="font-mono text-cyan-300">{b.slot_status}</span>
                  </div>
                </div>

                <div className="flex flex-wrap gap-2">
                  <Button size="sm" variant="secondary" onClick={() => onViewQr(b)}>
                    <QrCode className="h-3.5 w-3.5 text-cyan-400" />
                    QR Pass
                  </Button>
                  <Button size="sm" variant="outline" onClick={() => onGetDirections(b)}>
                    <Navigation className="h-3.5 w-3.5 text-blue-400" />
                    Directions
                  </Button>
                  {b.booking_status === "CONFIRMED" && (
                    <Button
                      size="sm"
                      variant="destructive"
                      disabled={cancellingId === b.booking_id}
                      onClick={() => void handleCancel(b.booking_id)}
                    >
                      <XCircle className="h-3.5 w-3.5" />
                      {cancellingId === b.booking_id ? "Cancelling..." : "Cancel"}
                    </Button>
                  )}
                </div>
              </CardContent>
            </Card>
          ))}
        </div>
      )}
    </motion.div>
  );
}
