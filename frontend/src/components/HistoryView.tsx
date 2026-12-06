import { useMemo, useState } from "react";
import { motion } from "framer-motion";
import { Download, History, Search, Star } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Select } from "@/components/ui/input";
import type { HistoryResponse } from "@/types/parking";

interface HistoryViewProps {
  history: HistoryResponse | null;
}

export function HistoryView({ history }: HistoryViewProps) {
  const [query, setQuery] = useState("");
  const [demandFilter, setDemandFilter] = useState("All");

  const entries = history?.entries ?? [];
  const summary = history?.summary;

  const filtered = useMemo(() => {
    return entries.filter((item) => {
      const matchesDemand =
        demandFilter === "All" || item.predicted_demand.toLowerCase() === demandFilter.toLowerCase();
      const q = query.trim().toLowerCase();
      const matchesQuery =
        !q ||
        item.lot_name.toLowerCase().includes(q) ||
        item.destination_area.toLowerCase().includes(q) ||
        item.vehicle_type.toLowerCase().includes(q) ||
        (item.comment ?? "").toLowerCase().includes(q);
      return matchesDemand && matchesQuery;
    });
  }, [entries, query, demandFilter]);

  const exportCsv = () => {
    const headers = [
      "rec_id",
      "created_at",
      "vehicle_type",
      "destination_area",
      "lot_name",
      "score",
      "predicted_demand",
      "rating",
      "accepted",
      "comment",
    ];
    const rows = filtered.map((r) =>
      [
        r.rec_id,
        r.created_at,
        r.vehicle_type,
        `"${r.destination_area.replace(/"/g, '""')}"`,
        `"${r.lot_name.replace(/"/g, '""')}"`,
        r.score,
        r.predicted_demand,
        r.rating ?? "",
        r.accepted === null ? "" : r.accepted ? "Yes" : "No",
        `"${(r.comment ?? "").replace(/"/g, '""')}"`,
      ].join(","),
    );
    const blob = new Blob([[headers.join(","), ...rows].join("\n")], {
      type: "text/csv;charset=utf-8;",
    });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = "parksmart_history_feedback.csv";
    link.click();
    URL.revokeObjectURL(url);
  };

  return (
    <motion.div
      initial={{ opacity: 0, y: 12 }}
      animate={{ opacity: 1, y: 0 }}
      className="space-y-6 pb-12"
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="font-display text-2xl font-bold text-white sm:text-3xl">
            Recommendation Audit &amp; Feedback Log
          </h1>
          <p className="text-sm text-slate-400">
            Persisted agent decisions, driver ratings, and feedback adjustments stored in SQLite.
          </p>
        </div>
        <Button variant="outline" onClick={exportCsv} disabled={filtered.length === 0}>
          <Download className="h-4 w-4" />
          Export CSV
        </Button>
      </div>

      <div className="grid gap-4 sm:grid-cols-3">
        <Card>
          <CardContent className="p-4">
            <p className="text-xs text-slate-400">Total Logged Recommendations</p>
            <p className="mt-1 font-display text-2xl font-bold text-white">
              {summary?.recommendations_count ?? entries.length}
            </p>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="p-4">
            <p className="text-xs text-slate-400">Average Satisfaction</p>
            <p className="mt-1 flex items-center gap-1.5 font-display text-2xl font-bold text-amber-300">
              <Star className="h-5 w-5 fill-current" />
              {summary?.average_rating ? `${summary.average_rating} / 5` : "—"}
            </p>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="p-4">
            <p className="text-xs text-slate-400">Acceptance Rate</p>
            <p className="mt-1 font-display text-2xl font-bold text-emerald-400">
              {summary?.acceptance_rate_pct !== null && summary?.acceptance_rate_pct !== undefined
                ? `${summary.acceptance_rate_pct}%`
                : "—"}
            </p>
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader className="flex flex-col gap-3 border-b border-slate-800/80 sm:flex-row sm:items-center sm:justify-between">
          <CardTitle className="flex items-center gap-2 text-base">
            <History className="h-4 w-4 text-cyan-400" />
            Decision Log ({filtered.length})
          </CardTitle>
          <div className="flex flex-wrap gap-2">
            <div className="relative w-56">
              <Search className="absolute left-3 top-2.5 h-4 w-4 text-slate-500" />
              <Input
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Search lot, area, comment..."
                className="pl-9"
              />
            </div>
            <Select
              value={demandFilter}
              onChange={(e) => setDemandFilter(e.target.value)}
              className="w-36"
            >
              <option value="All">All Demand</option>
              <option value="Low">Low</option>
              <option value="Medium">Medium</option>
              <option value="High">High</option>
            </Select>
          </div>
        </CardHeader>
        <CardContent className="overflow-x-auto p-0">
          {filtered.length === 0 ? (
            <div className="py-12 text-center text-sm text-slate-400">
              No recommendation history records match your filter yet.
            </div>
          ) : (
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-950/90 text-[11px] uppercase text-slate-400">
                <tr>
                  <th className="px-4 py-3">ID</th>
                  <th className="px-3 py-3">Timestamp</th>
                  <th className="px-3 py-3">Lot</th>
                  <th className="px-3 py-3">Vehicle</th>
                  <th className="px-3 py-3">Score</th>
                  <th className="px-3 py-3">Demand</th>
                  <th className="px-3 py-3">Rating</th>
                  <th className="px-3 py-3">Accepted</th>
                  <th className="px-4 py-3">Comment</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {filtered.map((row) => (
                  <tr key={row.rec_id} className="hover:bg-slate-800/35">
                    <td className="px-4 py-2.5 font-mono text-slate-400">#{row.rec_id}</td>
                    <td className="px-3 py-2.5 text-slate-300">{row.created_at}</td>
                    <td className="px-3 py-2.5 font-medium text-white">{row.lot_name}</td>
                    <td className="px-3 py-2.5 uppercase text-cyan-300">{row.vehicle_type}</td>
                    <td className="px-3 py-2.5 font-mono text-slate-200">
                      {row.score.toFixed(2)}
                    </td>
                    <td className="px-3 py-2.5">
                      <Badge
                        variant={
                          row.predicted_demand === "Low"
                            ? "low"
                            : row.predicted_demand === "High"
                              ? "high"
                              : "medium"
                        }
                      >
                        {row.predicted_demand}
                      </Badge>
                    </td>
                    <td className="px-3 py-2.5 text-amber-300">
                      {row.rating ? `${row.rating} ★` : "—"}
                    </td>
                    <td className="px-3 py-2.5">
                      {row.accepted === null ? (
                        <span className="text-slate-500">—</span>
                      ) : row.accepted ? (
                        <Badge variant="low">Yes</Badge>
                      ) : (
                        <Badge variant="high">No</Badge>
                      )}
                    </td>
                    <td className="px-4 py-2.5 text-slate-400">{row.comment || "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </CardContent>
      </Card>
    </motion.div>
  );
}
