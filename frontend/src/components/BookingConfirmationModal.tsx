import { QRCodeSVG } from "qrcode.react";
import { motion } from "framer-motion";
import {
  CalendarClock,
  CheckCircle2,
  Download,
  ExternalLink,
  ListChecks,
  MapPin,
  Navigation,
  ShieldCheck,
  X,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import type { BookingRecord } from "@/types/parking";

interface BookingConfirmationModalProps {
  booking: BookingRecord;
  onClose: () => void;
  onGetDirections: (booking: BookingRecord) => void;
  onGoToMyBookings: () => void;
}

function formatDateTime(iso: string): string {
  try {
    return new Date(iso).toLocaleString(undefined, {
      dateStyle: "medium",
      timeStyle: "short",
    });
  } catch {
    return iso;
  }
}

export function BookingConfirmationModal({
  booking,
  onClose,
  onGetDirections,
  onGoToMyBookings,
}: BookingConfirmationModalProps) {
  const handleDownloadConfirmation = () => {
    const receiptText = [
      "============================================",
      "        PARKSMART AI — BOOKING PASS         ",
      "============================================",
      `Booking ID       : ${booking.booking_id}`,
      `Status           : ${booking.booking_status}`,
      `Payment Status   : ${booking.payment_status} (Online payment not required)`,
      `Facility         : ${booking.facility_name}`,
      `Address          : ${booking.facility_address}`,
      `Slot Number      : ${booking.slot_number}`,
      `Vehicle          : ${booking.vehicle_type.toUpperCase()} (${booking.vehicle_number})`,
      `Entry Time       : ${formatDateTime(booking.entry_time)}`,
      `Exit Time        : ${formatDateTime(booking.exit_time)}`,
      `Estimated Fee    : ₹${booking.estimated_fee.toFixed(2)}`,
      `QR Verification  : ${booking.qr_token}`,
      "============================================",
      booking.is_simulated
        ? "Note: Simulated parking inventory demonstration record."
        : "",
    ]
      .filter(Boolean)
      .join("\n");

    const blob = new Blob([receiptText], { type: "text/plain;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${booking.booking_id}_confirmation.txt`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const dirsUrl = `https://www.google.com/maps/dir/?api=1&destination=${booking.facility_latitude},${booking.facility_longitude}`;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/80 p-4 backdrop-blur-md">
      <motion.div
        initial={{ opacity: 0, scale: 0.96, y: 12 }}
        animate={{ opacity: 1, scale: 1, y: 0 }}
        className="max-h-[92vh] w-full max-w-2xl overflow-y-auto rounded-2xl border border-emerald-500/40 bg-slate-900 shadow-2xl"
      >
        <div className="flex items-center justify-between border-b border-slate-800 px-6 py-4">
          <div className="flex items-center gap-2.5">
            <CheckCircle2 className="h-6 w-6 text-emerald-400" />
            <div>
              <h2 className="font-display text-lg font-bold text-white">
                Booking Confirmation Pass
              </h2>
              <p className="font-mono text-xs text-cyan-300">{booking.booking_id}</p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-800 hover:text-white"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="space-y-5 p-6">
          <div className="flex items-start gap-3 rounded-xl border border-emerald-500/35 bg-emerald-500/10 p-3.5 text-sm text-emerald-100">
            <ShieldCheck className="mt-0.5 h-5 w-5 shrink-0 text-emerald-400" />
            <div>
              <p className="font-semibold text-emerald-300">
                Your parking reservation has been successfully confirmed. No online payment is
                required at this stage.
              </p>
              <p className="mt-0.5 text-xs text-emerald-200/80">
                Present this QR code or Booking ID at the facility gate. Reserved for{" "}
                <span className="font-semibold text-white">{booking.user_name}</span>.
              </p>
            </div>
          </div>

          <div className="grid gap-5 sm:grid-cols-12">
            <div className="space-y-3 sm:col-span-7">
              <div className="flex flex-wrap items-center gap-2">
                <Badge variant="low">{booking.booking_status}</Badge>
                <Badge variant="default">Slot {booking.slot_number}</Badge>
                {booking.is_simulated && (
                  <Badge variant="slate">Simulated Inventory</Badge>
                )}
              </div>

              <div>
                <h3 className="font-display text-xl font-bold text-white">
                  {booking.facility_name}
                </h3>
                <p className="mt-0.5 flex items-center gap-1 text-xs text-slate-400">
                  <MapPin className="h-3.5 w-3.5 text-cyan-400" />
                  {booking.facility_address}
                </p>
              </div>

              <div className="grid grid-cols-2 gap-2.5 rounded-xl border border-slate-800 bg-slate-950/75 p-3.5 text-xs">
                <div>
                  <p className="text-slate-500">Reserved By</p>
                  <p className="font-semibold text-white">{booking.user_name}</p>
                </div>
                <div>
                  <p className="text-slate-500">Booking ID</p>
                  <p className="font-mono font-semibold text-cyan-300">{booking.booking_id}</p>
                </div>
                <div>
                  <p className="text-slate-500">Vehicle</p>
                  <p className="font-semibold text-white">
                    {booking.vehicle_type.toUpperCase()} · {booking.vehicle_number}
                  </p>
                </div>
                <div>
                  <p className="text-slate-500">Estimated Fee</p>
                  <p className="font-display text-base font-bold text-cyan-300">
                    ₹{booking.estimated_fee.toFixed(2)}
                  </p>
                </div>
                <div>
                  <p className="flex items-center gap-1 text-slate-500">
                    <CalendarClock className="h-3 w-3" /> Entry
                  </p>
                  <p className="font-medium text-slate-200">
                    {formatDateTime(booking.entry_time)}
                  </p>
                </div>
                <div>
                  <p className="flex items-center gap-1 text-slate-500">
                    <CalendarClock className="h-3 w-3" /> Expected Exit
                  </p>
                  <p className="font-medium text-slate-200">
                    {formatDateTime(booking.exit_time)}
                  </p>
                </div>
              </div>
            </div>

            <div className="flex flex-col items-center justify-center rounded-2xl border border-slate-800 bg-white p-4 sm:col-span-5">
              <QRCodeSVG value={booking.qr_token} size={160} level="M" includeMargin />
              <p className="mt-2 font-mono text-[11px] font-semibold text-slate-800">
                {booking.booking_id}
              </p>
              <p className="text-[10px] text-slate-500">Scan at Gate Entry</p>
            </div>
          </div>

          <div className="grid gap-2.5 pt-1 sm:grid-cols-2 lg:grid-cols-4">
            <Button variant="emerald" onClick={onGoToMyBookings}>
              <ListChecks className="h-4 w-4" />
              View My Bookings
            </Button>
            <Button onClick={() => onGetDirections(booking)}>
              <Navigation className="h-4 w-4" />
              Get Directions
            </Button>
            <Button variant="secondary" onClick={handleDownloadConfirmation}>
              <Download className="h-4 w-4" />
              Download Pass
            </Button>
            <Button variant="outline" onClick={onClose}>
              Close
            </Button>
          </div>

          <div className="text-right">
            <a
              href={dirsUrl}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1 text-xs text-cyan-400 hover:underline"
            >
              <ExternalLink className="h-3 w-3" />
              Open directly in Google Maps
            </a>
          </div>
        </div>
      </motion.div>
    </div>
  );
}
