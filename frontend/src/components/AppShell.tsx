import { useCallback, useEffect, useState } from "react";
import { NavLink, Outlet } from "react-router-dom";
import {
  Activity,
  BarChart3,
  BellRing,
  Cpu,
  FileSpreadsheet,
  History,
  LogOut,
  Menu,
  Moon,
  PanelLeftClose,
  PanelLeftOpen,
  Search,
  Settings,
  ShieldCheck,
  Shield,
  Sun,
} from "lucide-react";
import { useAuth } from "../context/AuthContext";
import { useTheme } from "../context/ThemeContext";
import { apiFetch } from "../lib/api";
import type { AnalyticsOverview, FraudEvent } from "../types/api";
import { CommandPalette } from "./CommandPalette";
import { DomainTabs } from "./DomainTabs";
import { EventInspectorDrawer } from "./EventInspectorDrawer";

export interface AppShellOutletContext {
  inspectEvent: (evt: FraudEvent) => void;
  refreshPendingAlerts: () => void;
}

const NAV_ITEMS = [
  { to: "/", label: "Dashboard", icon: BarChart3 },
  { to: "/live-monitor", label: "Live Monitor", icon: Activity },
  { to: "/alerts", label: "Alerts Queue", icon: BellRing, badge: true },
  { to: "/check", label: "Check Transaction", icon: ShieldCheck },
  { to: "/upload", label: "CSV Upload", icon: FileSpreadsheet },
  { to: "/history", label: "History", icon: History },
  { to: "/models", label: "Model Performance", icon: Cpu },
  { to: "/settings", label: "Settings", icon: Settings },
];

export function AppShell() {
  const { user, token, domains, activeDomain, setActiveDomain, logout } = useAuth();
  const { theme, toggleTheme } = useTheme();
  const [collapsed, setCollapsed] = useState(false);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [cmdkOpen, setCmdkOpen] = useState(false);
  const [inspectedEvent, setInspectedEvent] = useState<FraudEvent | null>(null);
  const [pendingAlerts, setPendingAlerts] = useState<number>(0);

  const refreshPendingAlerts = useCallback(() => {
    if (!token) return;
    apiFetch<AnalyticsOverview>("/api/v1/analytics/overview", { token })
      .then((res) => setPendingAlerts(res.kpis.pending_alerts_count))
      .catch(() => {});
  }, [token]);

  useEffect(() => {
    refreshPendingAlerts();
  }, [refreshPendingAlerts]);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setCmdkOpen((prev) => !prev);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  const initials = (user?.full_name || user?.username || "OP")
    .split(/\s+/)
    .slice(0, 2)
    .map((s) => s[0]?.toUpperCase() || "")
    .join("");

  return (
    <div className="min-h-screen flex bg-light-background dark:bg-dark-background text-light-on-background dark:text-dark-on-background">
      {/* Mobile Sidebar Backdrop */}
      {mobileMenuOpen && (
        <div
          className="fixed inset-0 z-30 bg-black/50 lg:hidden"
          onClick={() => setMobileMenuOpen(false)}
        />
      )}

      {/* Left Sidebar */}
      <aside
        className={`fixed inset-y-0 left-0 z-40 lg:static shrink-0 bg-light-surface-container-lowest dark:bg-dark-surface-container-low border-r border-light-outline-variant dark:border-dark-outline-variant flex flex-col justify-between transition-all duration-150 ${
          collapsed ? "w-16" : "w-60"
        } ${mobileMenuOpen ? "translate-x-0" : "-translate-x-full lg:translate-x-0"}`}
      >
        <div className="flex flex-col">
          {/* Brand Row */}
          <div className="h-14 px-3.5 flex items-center justify-between border-b border-light-outline-variant dark:border-dark-outline-variant">
            <div className="flex items-center gap-2 overflow-hidden">
              <div className="w-7 h-7 rounded-xs bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant flex items-center justify-center shrink-0">
                <Shield className="w-4 h-4 text-accent" />
              </div>
              {!collapsed && (
                <span className="font-title text-[15px] font-semibold tracking-tight text-light-on-surface dark:text-dark-on-surface truncate">
                  FraudShield
                </span>
              )}
            </div>
            <button
              type="button"
              onClick={() => setCollapsed((c) => !c)}
              aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
              className="hidden lg:inline-flex p-1 rounded-xs text-light-on-surface-variant dark:text-dark-on-surface-variant hover:text-light-on-surface dark:hover:text-dark-on-surface hover:bg-light-surface-container-low dark:hover:bg-dark-surface-container"
            >
              {collapsed ? (
                <PanelLeftOpen className="w-4 h-4" />
              ) : (
                <PanelLeftClose className="w-4 h-4" />
              )}
            </button>
          </div>

          {/* Nav Links */}
          <nav aria-label="Console navigation" className="py-2 pr-2 flex flex-col gap-0.5">
            {NAV_ITEMS.map((item) => {
              const Icon = item.icon;
              return (
                <NavLink
                  key={item.to}
                  to={item.to}
                  end={item.to === "/"}
                  onClick={() => setMobileMenuOpen(false)}
                  className={({ isActive }) =>
                    `flex items-center justify-between gap-2.5 px-3 py-2 rounded-r-sm border-l-2 text-[13px] font-medium transition-colors ${
                      isActive
                        ? "border-accent bg-light-surface-container-low dark:bg-dark-surface-container text-light-on-surface dark:text-dark-on-surface"
                        : "border-transparent text-light-on-surface-variant dark:text-dark-on-surface-variant hover:bg-light-surface-container-low dark:hover:bg-dark-surface-container hover:text-light-on-surface dark:hover:text-dark-on-surface"
                    }`
                  }
                >
                  <div className="flex items-center gap-2.5 min-w-0">
                    <Icon className="w-4 h-4 shrink-0" />
                    {!collapsed && <span className="truncate">{item.label}</span>}
                  </div>
                  {!collapsed && item.badge && (
                    <span className="font-mono text-[11px] px-1.5 py-0.5 rounded-xs bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant text-light-on-surface dark:text-dark-on-surface tabular-nums">
                      {pendingAlerts}
                    </span>
                  )}
                </NavLink>
              );
            })}
          </nav>
        </div>

        {/* Sidebar Footer */}
        <div className="p-3 border-t border-light-outline-variant dark:border-dark-outline-variant flex flex-col gap-1.5">
          {!collapsed && (
            <span className="font-mono text-[11px] text-light-on-surface-variant dark:text-dark-on-surface-variant">
              Calibrated XGB + Rules
            </span>
          )}
          <div className="flex items-center justify-between gap-2">
            {!collapsed && (
              <span className="font-mono text-[11px] text-light-on-surface-variant dark:text-dark-on-surface-variant">
                Simulated Data Active
              </span>
            )}
            <button
              type="button"
              onClick={() => logout()}
              aria-label="Sign out"
              title="Sign out"
              className="inline-flex items-center gap-1.5 px-2 py-1 rounded-xs text-xs text-light-on-surface-variant dark:text-dark-on-surface-variant hover:text-light-on-surface dark:hover:text-dark-on-surface hover:bg-light-surface-container-low dark:hover:bg-dark-surface-container"
            >
              <LogOut className="w-3.5 h-3.5" />
              {!collapsed && <span>Sign out</span>}
            </button>
          </div>
        </div>
      </aside>

      {/* Main Column */}
      <div className="flex-1 min-w-0 flex flex-col">
        {/* Top Utility Bar */}
        <header className="sticky top-0 z-20 h-14 px-4 lg:px-6 bg-light-surface-container-lowest dark:bg-dark-surface-container-low border-b border-light-outline-variant dark:border-dark-outline-variant flex items-center justify-between gap-4">
          <div className="flex items-center gap-3 min-w-0 h-full">
            <button
              type="button"
              onClick={() => setMobileMenuOpen(true)}
              aria-label="Open menu"
              className="lg:hidden p-1.5 rounded-sm border border-light-outline-variant dark:border-dark-outline-variant text-light-on-surface-variant dark:text-dark-on-surface-variant"
            >
              <Menu className="w-4 h-4" />
            </button>

            <DomainTabs
              domains={domains}
              value={activeDomain}
              onChange={setActiveDomain}
              includeAll
              className="h-full"
            />
          </div>

          <div className="flex items-center gap-2.5 shrink-0">
            <button
              type="button"
              onClick={() => setCmdkOpen(true)}
              className="hidden sm:inline-flex items-center gap-2 px-2.5 py-1 rounded-sm bg-light-surface-container-low dark:bg-dark-surface-container text-light-on-surface-variant dark:text-dark-on-surface-variant border border-light-outline-variant dark:border-dark-outline-variant hover:text-light-on-surface dark:hover:text-dark-on-surface text-xs"
            >
              <Search className="w-3.5 h-3.5" />
              <span>Search or jump...</span>
              <kbd className="font-mono text-[10px] px-1 rounded-xs bg-light-surface-container dark:bg-dark-surface-container-high border border-light-outline-variant dark:border-dark-outline-variant">
                Ctrl+K
              </kbd>
            </button>

            <span
              role="status"
              className="hidden md:inline-flex items-center gap-1.5 px-2 py-1 rounded-xs bg-light-surface-container-low dark:bg-dark-surface-container text-light-on-surface-variant dark:text-dark-on-surface-variant border border-light-outline-variant dark:border-dark-outline-variant text-[11px] font-medium"
            >
              <span className="w-1.5 h-1.5 rounded-full bg-light-review dark:bg-dark-review" />
              <span>Simulated Data</span>
            </span>

            <button
              type="button"
              onClick={toggleTheme}
              aria-label="Toggle dark and light theme"
              className="inline-flex items-center justify-center w-8 h-8 rounded-sm bg-light-surface-container-low dark:bg-dark-surface-container text-light-on-surface-variant dark:text-dark-on-surface-variant border border-light-outline-variant dark:border-dark-outline-variant hover:text-light-on-surface dark:hover:text-dark-on-surface"
            >
              {theme === "dark" ? <Sun className="w-4 h-4" /> : <Moon className="w-4 h-4" />}
            </button>

            <div className="flex items-center gap-2 pl-2 border-l border-light-outline-variant dark:border-dark-outline-variant">
              <div className="w-7 h-7 rounded-xs bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant flex items-center justify-center text-[11px] font-semibold">
                {initials}
              </div>
              <div className="hidden sm:flex flex-col leading-tight">
                <span className="text-xs font-medium text-light-on-surface dark:text-dark-on-surface">
                  {user?.full_name || user?.username}
                </span>
                <span className="font-mono text-[10px] uppercase text-light-on-surface-variant dark:text-dark-on-surface-variant">
                  {user?.role}
                </span>
              </div>
            </div>
          </div>
        </header>

        {/* Active Screen */}
        <main className="flex-1 p-4 lg:p-6">
          <Outlet
            context={
              {
                inspectEvent: setInspectedEvent,
                refreshPendingAlerts,
              } satisfies AppShellOutletContext
            }
          />
        </main>
      </div>

      <CommandPalette
        open={cmdkOpen}
        onClose={() => setCmdkOpen(false)}
        onSelectEvent={setInspectedEvent}
      />

      <EventInspectorDrawer
        event={inspectedEvent}
        onClose={() => setInspectedEvent(null)}
        onDecisionUpdated={(updated) => {
          setInspectedEvent(updated);
          refreshPendingAlerts();
        }}
      />
    </div>
  );
}
