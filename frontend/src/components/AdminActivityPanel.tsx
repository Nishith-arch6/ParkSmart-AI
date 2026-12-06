import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Activity,
  Brain,
  CalendarCheck,
  CarFront,
  MessageSquare,
  Radio,
  RefreshCw,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { api } from "@/lib/api";
import type { AdminActivityEvent, AdminActivityResponse, UserAccount } from "@/types/parking";

interface AdminActivityPanelProps {
  currentUser: UserAccount;
  authToken: string;
  refreshSignal: number;
  wsConnected: boolean;
  onAuthExpired: () => void;
}

type CategoryFilter = "all" | "reservation" | "recommendation" | "occupancy" | "feedback";

function formatEventTime(iso: string): string {
  try {
    return new Date(iso).toLocaleString(undefined, {
      month: "short",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
    });
  } catch {
    return iso;
  }
}

function categoryIcon(cat: string) {
  if (cat === "reservation") return <CalendarCheck className="h-4 w-4 text-emerald-400" />;
  if (cat === "recommendation") return <Brain className="h-4 w-4 text-cyan-400" />;
  if (cat === "feedback") return <MessageSquare className="h-4 w-4 text-amber-400" />;
  return <CarFront className="h-4 w-4 text-blue-400" />;
}

function severityVariant(sev: string): "low" | "default" | "medium" | "slate" {
  if (sev === "success") return "low";
  if (sev === "warning") return "medium";
  return "default";
}

export function AdminActivityPanel({
  currentUser,
  authToken,
  refreshSignal,
  wsConnected,
  onAuthExpired,
}: AdminActivityPanelProps) {
  const [activity, setActivity] = useState<AdminActivityResponse | null>(null);
  const [filter, setFilter] = useState<CategoryFilter>("all");
  const [loading, setLoading] = useState(false);

  const loadFeed = useCallback(async () => {
    setLoading(true);
    try {
      const res = await api.getAdminActivity(
        {
          userId: currentUser.user_id,
          role: currentUser.role,
          bearerToken: authToken,
        },
        45,
      );
      setActivity(res);
    } catch (err) {
      const msg = err instanceof Error ? err.message : "";
      if (msg.toLowerCase().includes("expired") || msg.toLowerCase().includes("log in")) {
        onAuthExpired();
      }
    } finally {
      setLoading(false);
    }
  }, [authToken, currentUser.role, currentUser.user_id, onAuthExpired]);

  useEffect(() => {
    void loadFeed();
  }, [loadFeed, refreshSignal]);

  const filteredEvents: AdminActivityEvent[] = useMemo(() => {
    const items = activity?.events ?? [];
    if (filter === "all") return items;
    return items.filter((item) => item.category === filter);
  }, [activity?.events, filter]);

  return (
    <Card className="border-cyan-500/30 bg-slate-900/80">
      <CardHeader className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800/80 pb-4">
        <div>
          <CardTitle className="flex items-center gap-2 text-lg text-white">
            <Activity className="h-5 w-5 text-cyan-400" />
            Live Operations &amp; Activity Monitor
          </CardTitle>
          <CardDescription>
            Real-time audit stream of bookings, AI recommendations, driver feedback, and occupancy
            changes across ParkSmart AI.
          </CardDescription>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Badge variant={wsConnected ? "low" : "slate"} className="gap-1.5">
            <Radio className={`h-3 w-3 ${wsConnected ? "animate-pulse" : ""}`} />
            {wsConnected
              ? `Live Stream (${activity?.ws_clients ?? 1} connected)`
              : "Polling Sync"}
          </Badge>
          <Button size="sm" variant="secondary" onClick={() => void loadFeed()} disabled={loading}>
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            Refresh Feed
          </Button>
        </div>
      </CardHeader>

      <CardContent className="space-y-4 pt-4">
        {/* Category Filters & Counts */}
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap gap-1.5">
            {(
              [
                { id: "all", label: "All Activity" },
                { id: "reservation", label: "Reservations" },
                { id: "recommendation", label: "AI Recommendations" },
                { id: "occupancy", label: "Occupancy Updates" },
                { id: "feedback", label: "Driver Feedback" },
              ] as { id: CategoryFilter; label: string }[]
            ).map((tab) => (
              <button
                key={tab.id}
                type="button"
                onClick={() => setFilter(tab.id)}
                className={`rounded-lg border px-2.5 py-1 text-xs font-medium transition-colors ${
                  filter === tab.id
                    ? "border-cyan-400 bg-cyan-500/20 text-cyan-200"
                    : "border-slate-800 bg-slate-950/60 text-slate-400 hover:text-white"
                }`}
              >
                {tab.label}
              </button>
            ))}
          </div>

          {activity && (
            <div className="flex flex-wrap gap-2 text-[11px] text-slate-400">
              <span>{activity.counts.reservations} bookings</span>
              <span>·</span>
              <span>{activity.counts.recommendations} AI decisions</span>
              <span>·</span>
              <span>{activity.counts.occupancy_logs} occupancy logs</span>
            </div>
          )}
        </div>

        {/* Live WebSocket Event Ticker */}
        {activity && activity.live_events.length > 0 && (
          <div className="rounded-xl border border-slate-800 bg-slate-950/80 p-3">
            <p className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-cyan-400">
              Recent Live WebSocket Broadcasts
            </p>
            <div className="flex flex-wrap gap-2">
              {activity.live_events.slice(0, 6).map((ev, idx) => (
                <div
                  key={`${ev.event}-${ev.timestamp}-${idx}`}
                  className="flex items-center gap-1.5 rounded-lg border border-slate-800 bg-slate-900 px-2.5 py-1 text-[11px] text-slate-200"
                >
                  <span className="h-1.5 w-1.5 rounded-full bg-emerald-400" />
                  <span className="font-mono text-cyan-300">{ev.event}</span>
                  <span className="text-slate-500">· {formatEventTime(ev.timestamp)}</span>
                </div>
              ))}
            </div>
          </div>
        )}

        {/* Unified System Timeline */}
        <div className="max-h-[340px] space-y-2 overflow-y-auto pr-1">
          {filteredEvents.length === 0 ? (
            <p className="py-10 text-center text-xs text-slate-400">
              No system events recorded in this category yet.
            </p>
          ) : (
            filteredEvents.map((ev) => (
              <div
                key={ev.id}
                className="flex items-start justify-between gap-3 rounded-xl border border-slate-800/90 bg-slate-950/70 p-3 text-xs"
              >
                <div className="flex items-start gap-2.5">
                  <div className="mt-0.5 rounded-lg bg-slate-900 p-1.5">
                    {categoryIcon(ev.category)}
                  </div>
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-semibold text-white">{ev.title}</span>
                      <Badge variant={severityVariant(ev.severity)} className="text-[10px]">
                        {ev.category}
                      </Badge>
                    </div>
                    <p className="mt-0.5 text-slate-300">{ev.detail}</p>
                  </div>
                </div>
                <span className="shrink-0 font-mono text-[10px] text-slate-500">
                  {formatEventTime(ev.timestamp)}
                </span>
              </div>
            ))
          )}
        </div>
      </CardContent>
    </Card>
  );
}
