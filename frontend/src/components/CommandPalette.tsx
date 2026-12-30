import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { ArrowRight, Search, SunMoon } from "lucide-react";
import { useAuth } from "../context/AuthContext";
import { useTheme } from "../context/ThemeContext";
import { apiFetch, domainDisplayName, formatScoreValue } from "../lib/api";
import type { FraudEvent, PaginatedEvents } from "../types/api";
import { RiskBadge } from "./RiskBadge";

const NAV_COMMANDS = [
  { path: "/", label: "Go to Dashboard Overview", group: "Navigation" },
  { path: "/live-monitor", label: "Open Live Monitor Replay", group: "Navigation" },
  { path: "/alerts", label: "Open Alerts Triage Queue", group: "Navigation" },
  { path: "/check", label: "Open Check Transaction Form", group: "Navigation" },
  { path: "/upload", label: "Open Batch CSV Upload", group: "Navigation" },
  { path: "/history", label: "Open Event History & Export", group: "Navigation" },
  { path: "/models", label: "Open Model Performance & Calibration", group: "Navigation" },
  { path: "/settings", label: "Open Thresholds & Settings", group: "Navigation" },
];

export function CommandPalette({
  open,
  onClose,
  onSelectEvent,
}: {
  open: boolean;
  onClose: () => void;
  onSelectEvent: (evt: FraudEvent) => void;
}) {
  const navigate = useNavigate();
  const { token, domains, setActiveDomain } = useAuth();
  const { toggleTheme } = useTheme();
  const [query, setQuery] = useState("");
  const [events, setEvents] = useState<FraudEvent[]>([]);
  const [searching, setSearching] = useState(false);

  useEffect(() => {
    if (!open) {
      setQuery("");
      setEvents([]);
      return;
    }
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, onClose]);

  useEffect(() => {
    if (!open || !token || query.trim().length < 2) {
      setEvents([]);
      return;
    }
    let active = true;
    setSearching(true);
    const timer = setTimeout(() => {
      apiFetch<PaginatedEvents>(
        `/api/v1/events?search=${encodeURIComponent(query.trim())}&limit=5`,
        { token }
      )
        .then((res) => {
          if (active) setEvents(res.items);
        })
        .catch(() => {
          if (active) setEvents([]);
        })
        .finally(() => {
          if (active) setSearching(false);
        });
    }, 180);

    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [open, query, token]);

  if (!open) return null;

  const q = query.trim().toLowerCase();
  const filteredNav = NAV_COMMANDS.filter((c) => c.label.toLowerCase().includes(q));
  const filteredDomains = domains.filter((d) =>
    `${d.display_name} ${d.domain_id}`.toLowerCase().includes(q)
  );

  return (
    <div
      className="fixed inset-0 z-50 flex items-start justify-center pt-20 px-4 bg-black/60 backdrop-blur-[1px]"
      onClick={onClose}
      role="dialog"
      aria-modal="true"
      aria-label="Command palette"
    >
      <div
        className="w-full max-w-lg rounded-lg bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant shadow-2xl overflow-hidden"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="px-3.5 py-2.5 border-b border-light-outline-variant dark:border-dark-outline-variant flex items-center gap-2.5">
          <Search className="w-4 h-4 text-light-on-surface-variant dark:text-dark-on-surface-variant shrink-0" />
          <input
            autoFocus
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Jump to a screen, filter domain, or search masked entity..."
            className="w-full bg-transparent text-sm text-light-on-surface dark:text-dark-on-surface placeholder:text-light-on-surface-variant dark:placeholder:text-dark-on-surface-variant focus:outline-none"
          />
          <kbd className="font-mono text-[11px] px-1.5 py-0.5 rounded-xs border border-light-outline-variant dark:border-dark-outline-variant text-light-on-surface-variant dark:text-dark-on-surface-variant">
            ESC
          </kbd>
        </div>

        <div className="max-h-96 overflow-y-auto p-2 flex flex-col gap-3">
          {events.length > 0 && (
            <div>
              <div className="px-2 py-1 text-[11px] font-semibold uppercase tracking-wide text-light-on-surface-variant dark:text-dark-on-surface-variant">
                Matching Events ({events.length})
              </div>
              {events.map((evt) => {
                const sc = formatScoreValue(evt.fraud_probability, evt.fraud_domain);
                return (
                  <button
                    key={evt.id}
                    type="button"
                    onClick={() => {
                      onSelectEvent(evt);
                      onClose();
                    }}
                    className="w-full px-2.5 py-2 rounded-sm flex items-center justify-between gap-2 text-left hover:bg-light-surface-container-low dark:hover:bg-dark-surface-container"
                  >
                    <div className="flex items-center gap-2 min-w-0">
                      <span className="font-mono text-xs text-light-on-surface dark:text-dark-on-surface truncate">
                        {evt.entity_masked}
                      </span>
                      <span className="text-xs text-light-on-surface-variant dark:text-dark-on-surface-variant truncate">
                        {domainDisplayName(evt.fraud_domain)} · {evt.location || evt.channel || "—"}
                      </span>
                    </div>
                    <div className="flex items-center gap-2 shrink-0">
                      <span className="font-mono text-xs text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums">
                        {sc.primary}
                      </span>
                      <RiskBadge level={evt.risk_level} />
                    </div>
                  </button>
                );
              })}
            </div>
          )}

          {searching && (
            <div className="px-3 py-1 text-xs text-light-on-surface-variant dark:text-dark-on-surface-variant">
              Searching live event records...
            </div>
          )}

          {filteredNav.length > 0 && (
            <div>
              <div className="px-2 py-1 text-[11px] font-semibold uppercase tracking-wide text-light-on-surface-variant dark:text-dark-on-surface-variant">
                Screens
              </div>
              {filteredNav.map((item) => (
                <button
                  key={item.path}
                  type="button"
                  onClick={() => {
                    navigate(item.path);
                    onClose();
                  }}
                  className="w-full px-2.5 py-1.5 rounded-sm flex items-center justify-between text-xs text-light-on-surface dark:text-dark-on-surface hover:bg-light-surface-container-low dark:hover:bg-dark-surface-container"
                >
                  <span>{item.label}</span>
                  <ArrowRight className="w-3.5 h-3.5 text-light-on-surface-variant dark:text-dark-on-surface-variant" />
                </button>
              ))}
            </div>
          )}

          <div>
            <div className="px-2 py-1 text-[11px] font-semibold uppercase tracking-wide text-light-on-surface-variant dark:text-dark-on-surface-variant">
              Domain Filters &amp; Quick Actions
            </div>
            <button
              type="button"
              onClick={() => {
                setActiveDomain("all");
                onClose();
              }}
              className="w-full px-2.5 py-1.5 rounded-sm text-left text-xs text-light-on-surface dark:text-dark-on-surface hover:bg-light-surface-container-low dark:hover:bg-dark-surface-container"
            >
              Filter Domain: All Active Domains
            </button>
            {filteredDomains.map((d) => (
              <button
                key={d.domain_id}
                type="button"
                onClick={() => {
                  setActiveDomain(d.domain_id);
                  onClose();
                }}
                className="w-full px-2.5 py-1.5 rounded-sm text-left text-xs text-light-on-surface dark:text-dark-on-surface hover:bg-light-surface-container-low dark:hover:bg-dark-surface-container"
              >
                Filter Domain: {d.display_name}
              </button>
            ))}
            <button
              type="button"
              onClick={() => {
                toggleTheme();
                onClose();
              }}
              className="w-full px-2.5 py-1.5 rounded-sm flex items-center justify-between text-xs text-light-on-surface dark:text-dark-on-surface hover:bg-light-surface-container-low dark:hover:bg-dark-surface-container"
            >
              <span>Toggle Dark / Light Theme</span>
              <SunMoon className="w-3.5 h-3.5 text-light-on-surface-variant dark:text-dark-on-surface-variant" />
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
