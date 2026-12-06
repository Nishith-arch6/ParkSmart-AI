import { useEffect, useRef, useState } from "react";
import { motion } from "framer-motion";
import {
  Activity,
  BarChart3,
  CalendarCheck,
  CarFront,
  ChevronDown,
  Compass,
  History,
  LogOut,
  Map,
  MapPin,
  Radio,
  Settings,
  ShieldCheck,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";
import type { HealthResponse, UserAccount } from "@/types/parking";

export type AppView =
  | "landing"
  | "explore"
  | "dashboard"
  | "map"
  | "bookings"
  | "admin"
  | "history"
  | "profile";

interface NavbarProps {
  activeView: AppView;
  onNavigate: (view: AppView) => void;
  health: HealthResponse | null;
  currentUser: UserAccount;
  onLogout: () => void;
  wsConnected: boolean;
}

const BASE_NAV_ITEMS: { id: AppView; label: string; icon: typeof Compass; adminOnly?: boolean }[] = [
  { id: "landing", label: "Overview", icon: Compass },
  { id: "explore", label: "Explore Bengaluru", icon: MapPin },
  { id: "dashboard", label: "Find & Reserve", icon: CarFront },
  { id: "map", label: "Live Map", icon: Map },
  { id: "bookings", label: "My Bookings", icon: CalendarCheck },
  { id: "admin", label: "Admin & ML", icon: BarChart3, adminOnly: true },
  { id: "history", label: "History", icon: History },
];

export function Navbar({
  activeView,
  onNavigate,
  health,
  currentUser,
  onLogout,
  wsConnected,
}: NavbarProps) {
  const [menuOpen, setMenuOpen] = useState(false);
  const menuRef = useRef<HTMLDivElement | null>(null);
  const isAdmin = currentUser.role.toUpperCase() === "ADMIN";

  useEffect(() => {
    const handleOutside = (e: MouseEvent) => {
      if (menuRef.current && !menuRef.current.contains(e.target as Node)) {
        setMenuOpen(false);
      }
    };
    document.addEventListener("mousedown", handleOutside);
    return () => document.removeEventListener("mousedown", handleOutside);
  }, []);

  const navItems = BASE_NAV_ITEMS.filter((item) => !item.adminOnly || isAdmin);

  return (
    <header className="sticky top-0 z-40 border-b border-slate-800/80 bg-[#060a13]/85 backdrop-blur-xl">
      <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-3 px-4 py-3 sm:px-6">
        <button
          type="button"
          onClick={() => onNavigate("landing")}
          className="group flex items-center gap-3 text-left"
        >
          <div className="relative flex h-10 w-10 items-center justify-center rounded-xl bg-gradient-to-br from-cyan-400 to-blue-600 text-slate-950 shadow-lg shadow-cyan-500/25 transition-transform group-hover:scale-105">
            <CarFront className="h-5 w-5" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <span className="font-display text-lg font-bold tracking-tight text-white">
                ParkSmart <span className="text-cyan-400">AI</span>
              </span>
              <Badge variant="default" className="hidden sm:inline-flex">
                Find Your Space
              </Badge>
            </div>
            <p className="text-[11px] text-slate-400">Find Your Space. Park Smarter.</p>
          </div>
        </button>

        <nav className="flex items-center gap-1 rounded-xl border border-slate-800/90 bg-slate-900/70 p-1">
          {navItems.map((item) => {
            const Icon = item.icon;
            const active = activeView === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => onNavigate(item.id)}
                className={cn(
                  "relative flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-xs font-medium transition-colors sm:text-sm",
                  active ? "text-slate-950" : "text-slate-300 hover:text-white",
                )}
              >
                {active && (
                  <motion.span
                    layoutId="nav-pill"
                    transition={{ type: "spring", stiffness: 380, damping: 32 }}
                    className="absolute inset-0 rounded-lg bg-gradient-to-r from-cyan-400 to-blue-500"
                  />
                )}
                <Icon className="relative z-10 h-4 w-4" />
                <span className="relative z-10 hidden lg:inline">{item.label}</span>
              </button>
            );
          })}
        </nav>

        <div className="flex flex-wrap items-center gap-2">
          <div className="hidden items-center gap-2 xl:flex">
            {health && (
              <Badge variant={health.model_loaded ? "low" : "medium"}>
                <Activity className="h-3 w-3" />
                {health.model_loaded ? "RF Live" : "Fallback"}
              </Badge>
            )}
            <Badge variant={wsConnected ? "default" : "slate"}>
              <Radio className={`h-3 w-3 ${wsConnected ? "animate-pulse" : ""}`} />
              {wsConnected ? "Live WS" : "Sync"}
            </Badge>
          </div>

          {/* Authenticated User Profile Menu */}
          <div className="relative" ref={menuRef}>
            <button
              type="button"
              onClick={() => setMenuOpen((v) => !v)}
              className="flex items-center gap-2 rounded-xl border border-slate-700/90 bg-slate-900/90 px-3 py-1.5 text-left text-xs transition-colors hover:border-cyan-500/50"
            >
              <div className="flex h-6 w-6 items-center justify-center rounded-full bg-gradient-to-br from-cyan-400 to-blue-600 font-bold text-slate-950">
                {currentUser.full_name.slice(0, 1).toUpperCase()}
              </div>
              <div className="hidden sm:block">
                <p className="font-semibold leading-tight text-white">{currentUser.full_name}</p>
                <p className="text-[10px] leading-tight text-slate-400">{currentUser.email}</p>
              </div>
              <Badge variant={isAdmin ? "low" : "default"} className="text-[10px]">
                {isAdmin ? "ADMIN" : "USER"}
              </Badge>
              <ChevronDown className="h-3.5 w-3.5 text-slate-400" />
            </button>

            {menuOpen && (
              <div className="absolute right-0 mt-2 w-60 overflow-hidden rounded-2xl border border-slate-800 bg-slate-950/95 shadow-2xl backdrop-blur-xl">
                <div className="border-b border-slate-800 px-4 py-3">
                  <p className="text-xs font-semibold text-white">{currentUser.full_name}</p>
                  <p className="truncate text-[11px] text-slate-400">{currentUser.email}</p>
                </div>
                <div className="p-1.5 text-xs">
                  <button
                    type="button"
                    onClick={() => {
                      setMenuOpen(false);
                      onNavigate("bookings");
                    }}
                    className="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-slate-200 hover:bg-slate-900 hover:text-cyan-300"
                  >
                    <CalendarCheck className="h-4 w-4 text-cyan-400" />
                    My Bookings
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setMenuOpen(false);
                      onNavigate("profile");
                    }}
                    className="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-slate-200 hover:bg-slate-900 hover:text-cyan-300"
                  >
                    <Settings className="h-4 w-4 text-blue-400" />
                    Profile Settings
                  </button>
                  {isAdmin && (
                    <button
                      type="button"
                      onClick={() => {
                        setMenuOpen(false);
                        onNavigate("admin");
                      }}
                      className="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-emerald-300 hover:bg-slate-900"
                    >
                      <ShieldCheck className="h-4 w-4 text-emerald-400" />
                      Admin &amp; Operations
                    </button>
                  )}
                  <div className="my-1 border-t border-slate-800" />
                  <button
                    type="button"
                    onClick={() => {
                      setMenuOpen(false);
                      onLogout();
                    }}
                    className="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-rose-300 hover:bg-rose-950/50"
                  >
                    <LogOut className="h-4 w-4 text-rose-400" />
                    Logout
                  </button>
                </div>
              </div>
            )}
          </div>
        </div>
      </div>
    </header>
  );
}
