import { useCallback, useEffect, useState } from "react";
import { CheckCircle2, ShieldAlert } from "lucide-react";
import { useOutletContext } from "react-router-dom";
import type { AppShellOutletContext } from "../components/AppShell";
import { AnalystDecisionBadge, RiskBadge } from "../components/RiskBadge";
import { EmptyState, ErrorBanner, LoadingTableRows } from "../components/StateViews";
import { useAuth } from "../context/AuthContext";
import {
  apiFetch,
  domainDisplayName,
  formatCurrency,
  formatScoreValue,
  formatUtcTime,
} from "../lib/api";
import type { FraudEvent, PaginatedEvents } from "../types/api";

export function AlertsQueuePage() {
  const { token, activeDomain } = useAuth();
  const { refreshPendingAlerts } = useOutletContext<AppShellOutletContext>();

  const [alerts, setAlerts] = useState<FraudEvent[]>([]);
  const [total, setTotal] = useState(0);
  const [riskFilter, setRiskFilter] = useState<"all" | "Block" | "Review">("all");
  const [statusFilter, setStatusFilter] = useState<"unreviewed" | "confirmed_fraud" | "marked_safe">(
    "unreviewed"
  );
  const [selectedIdx, setSelectedIdx] = useState(0);
  const [notes, setNotes] = useState("");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);

  const loadAlerts = useCallback(async () => {
    if (!token) return;
    setLoading(true);
    setError(null);
    const params = new URLSearchParams();
    params.set("limit", "50");
    if (activeDomain !== "all") params.set("fraud_domain", activeDomain);
    if (riskFilter !== "all") params.set("risk_level", riskFilter);

    try {
      const path =
        statusFilter === "unreviewed"
          ? `/api/v1/alerts?${params.toString()}`
          : `/api/v1/events?${params.toString()}&analyst_status=${statusFilter}`;
      const res = await apiFetch<PaginatedEvents>(path, { token });
      setAlerts(res.items);
      setTotal(res.total);
      setSelectedIdx(0);
      setNotes(res.items[0]?.analyst_notes ?? "");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load alerts queue.");
    } finally {
      setLoading(false);
    }
  }, [token, activeDomain, riskFilter, statusFilter]);

  useEffect(() => {
    loadAlerts();
  }, [loadAlerts]);

  const selectedAlert = alerts[selectedIdx] ?? null;

  useEffect(() => {
    setNotes(selectedAlert?.analyst_notes ?? "");
  }, [selectedAlert?.id]);

  const submitDecision = useCallback(
    async (decision: "confirmed_fraud" | "marked_safe") => {
      if (!token || !selectedAlert || saving) return;
      setSaving(true);
      setFeedback(null);
      setError(null);
      try {
        await apiFetch<FraudEvent>(`/api/v1/events/${selectedAlert.id}/decision`, {
          method: "POST",
          token,
          body: JSON.stringify({ decision, notes: notes.trim() || null }),
        });
        setFeedback(
          `EVT-${selectedAlert.id} ${
            decision === "confirmed_fraud" ? "confirmed as fraud" : "marked safe"
          }.`
        );
        refreshPendingAlerts();
        await loadAlerts();
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to submit decision.");
      } finally {
        setSaving(false);
      }
    },
    [token, selectedAlert, saving, notes, loadAlerts, refreshPendingAlerts]
  );

  // J / K / F / S keyboard triage when focus is outside input/textarea
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement | null)?.tagName;
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
      const key = e.key.toLowerCase();
      if (key === "j") {
        setSelectedIdx((i) => Math.min(alerts.length - 1, i + 1));
      } else if (key === "k") {
        setSelectedIdx((i) => Math.max(0, i - 1));
      } else if (key === "f") {
        submitDecision("confirmed_fraud");
      } else if (key === "s") {
        submitDecision("marked_safe");
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [alerts.length, submitDecision]);

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-baseline gap-2.5">
          <h1 className="text-lg font-semibold tracking-tight text-light-on-surface dark:text-dark-on-surface">
            Analyst Alerts Queue
          </h1>
          <span className="font-mono text-xs text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums">
            {total} {statusFilter.replace("_", " ")}
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex items-center p-0.5 rounded-sm bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant">
            {(["all", "Block", "Review"] as const).map((level) => (
              <button
                key={level}
                type="button"
                onClick={() => setRiskFilter(level)}
                className={`px-2.5 py-1 rounded-xs text-xs font-medium ${
                  riskFilter === level
                    ? "bg-light-surface-container-high dark:bg-dark-surface-container-high text-light-on-surface dark:text-dark-on-surface"
                    : "text-light-on-surface-variant dark:text-dark-on-surface-variant"
                }`}
              >
                {level === "all" ? "All Flagged" : level}
              </button>
            ))}
          </div>

          <div className="inline-flex items-center p-0.5 rounded-sm bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant">
            {(
              [
                ["unreviewed", "Unreviewed"],
                ["confirmed_fraud", "Confirmed Fraud"],
                ["marked_safe", "Marked Safe"],
              ] as const
            ).map(([val, lbl]) => (
              <button
                key={val}
                type="button"
                onClick={() => setStatusFilter(val)}
                className={`px-2.5 py-1 rounded-xs text-xs font-medium ${
                  statusFilter === val
                    ? "bg-light-surface-container-high dark:bg-dark-surface-container-high text-light-on-surface dark:text-dark-on-surface"
                    : "text-light-on-surface-variant dark:text-dark-on-surface-variant"
                }`}
              >
                {lbl}
              </button>
            ))}
          </div>
        </div>
      </div>

      {/* Keyboard shortcut bar */}
      <div className="px-3 py-1.5 rounded-sm bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant flex flex-wrap items-center justify-between gap-2 text-xs">
        <div className="flex flex-wrap items-center gap-4 text-light-on-surface-variant dark:text-dark-on-surface-variant">
          <span>
            <kbd className="font-mono px-1 rounded-xs border border-light-outline-variant dark:border-dark-outline-variant">
              J
            </kbd>{" "}
            /{" "}
            <kbd className="font-mono px-1 rounded-xs border border-light-outline-variant dark:border-dark-outline-variant">
              K
            </kbd>{" "}
            Select
          </span>
          <span>
            <kbd className="font-mono px-1 rounded-xs border border-light-outline-variant dark:border-dark-outline-variant">
              F
            </kbd>{" "}
            Confirm Fraud
          </span>
          <span>
            <kbd className="font-mono px-1 rounded-xs border border-light-outline-variant dark:border-dark-outline-variant">
              S
            </kbd>{" "}
            Mark Safe
          </span>
        </div>
        {feedback && (
          <span className="font-mono text-light-legitimate dark:text-dark-legitimate">
            {feedback}
          </span>
        )}
      </div>

      {error && <ErrorBanner message={error} onRetry={loadAlerts} />}

      {loading ? (
        <LoadingTableRows rows={6} cols={5} />
      ) : alerts.length === 0 ? (
        <EmptyState
          title="No alerts in this queue view"
          description="All flagged events under your current domain/status filters have been reviewed."
          actionLabel="Reset Queue Filters"
          onAction={() => {
            setRiskFilter("all");
            setStatusFilter("unreviewed");
          }}
        />
      ) : (
        <section className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-start">
          {/* Table List */}
          <div className="lg:col-span-7 rounded bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant overflow-x-auto">
            <table className="w-full text-left border-collapse text-xs">
              <thead className="bg-light-surface-container-low dark:bg-dark-surface-container border-b border-light-outline-variant dark:border-dark-outline-variant text-light-on-surface-variant dark:text-dark-on-surface-variant">
                <tr>
                  <th className="px-3 py-2 font-medium">Entity</th>
                  <th className="px-3 py-2 font-medium">Domain</th>
                  <th className="px-3 py-2 font-medium text-right">Amount</th>
                  <th className="px-3 py-2 font-medium text-right">Score</th>
                  <th className="px-3 py-2 font-medium">Verdict</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-light-outline-variant dark:divide-dark-outline-variant">
                {alerts.map((evt, idx) => {
                  const sc = formatScoreValue(evt.fraud_probability, evt.fraud_domain);
                  const active = idx === selectedIdx;
                  return (
                    <tr
                      key={evt.id}
                      onClick={() => setSelectedIdx(idx)}
                      className={`cursor-pointer transition-colors ${
                        active
                          ? "bg-light-primary-container/50 dark:bg-dark-surface-container-high"
                          : "hover:bg-light-surface-container-low dark:hover:bg-dark-surface-container"
                      }`}
                    >
                      <td className="px-3 py-2 font-mono whitespace-nowrap">{evt.entity_masked}</td>
                      <td className="px-3 py-2 whitespace-nowrap">{domainDisplayName(evt.fraud_domain)}</td>
                      <td className="px-3 py-2 font-mono text-right tabular-nums whitespace-nowrap">
                        {evt.amount !== null ? formatCurrency(evt.amount, evt.currency ?? "USD") : "—"}
                      </td>
                      <td className="px-3 py-2 font-mono text-right tabular-nums whitespace-nowrap">
                        {sc.primary}
                      </td>
                      <td className="px-3 py-2 whitespace-nowrap">
                        <RiskBadge level={evt.risk_level} />
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          {/* Triage Panel */}
          {selectedAlert && (
            <article className="lg:col-span-5 p-4 rounded bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant flex flex-col gap-4">
              <header className="pb-3 border-b border-light-outline-variant dark:border-dark-outline-variant flex items-start justify-between gap-2">
                <div>
                  <div className="flex items-center gap-2">
                    <span className="font-mono text-xs text-light-on-surface-variant dark:text-dark-on-surface-variant">
                      EVT-{selectedAlert.id}
                    </span>
                    <RiskBadge level={selectedAlert.risk_level} />
                    <AnalystDecisionBadge status={selectedAlert.analyst_status} />
                  </div>
                  <h2 className="mt-1 text-sm font-semibold text-light-on-surface dark:text-dark-on-surface">
                    {selectedAlert.entity_masked} · {domainDisplayName(selectedAlert.fraud_domain)}
                  </h2>
                  <p className="font-mono text-[11px] text-light-on-surface-variant dark:text-dark-on-surface-variant">
                    {formatUtcTime(selectedAlert.event_time)} · {selectedAlert.location || selectedAlert.channel || "—"}
                  </p>
                </div>
                <div className="text-right">
                  <div className="text-[11px] text-light-on-surface-variant dark:text-dark-on-surface-variant">
                    {selectedAlert.fraud_domain === "account_takeover" ? "Rule Score" : "Fraud Score"}
                  </div>
                  <div className="font-mono text-lg font-semibold tabular-nums">
                    {formatScoreValue(selectedAlert.fraud_probability, selectedAlert.fraud_domain).primary}
                  </div>
                </div>
              </header>

              {/* Top 3 Reasons */}
              <div className="flex flex-col gap-2">
                <h3 className="text-xs font-semibold uppercase tracking-wide text-light-on-surface-variant dark:text-dark-on-surface-variant">
                  Top Risk Drivers
                </h3>
                {(selectedAlert.top_reasons_json ?? []).map((r, i) => (
                  <div
                    key={`${r.feature}-${i}`}
                    className="px-2.5 py-2 rounded-xs bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant flex items-center justify-between gap-2 text-xs"
                  >
                    <span className="font-mono truncate">{r.detail}</span>
                    <span
                      className={`font-mono text-[11px] shrink-0 ${
                        r.direction === "increases_risk"
                          ? "text-light-block dark:text-dark-block"
                          : "text-light-legitimate dark:text-dark-legitimate"
                      }`}
                    >
                      {r.direction === "increases_risk" ? "+Risk" : "-Risk"}
                    </span>
                  </div>
                ))}
              </div>

              {/* Analyst Decision Controls */}
              <div className="flex flex-col gap-2.5 pt-2 border-t border-light-outline-variant dark:border-dark-outline-variant">
                <textarea
                  rows={2}
                  value={notes}
                  onChange={(e) => setNotes(e.target.value)}
                  placeholder="Optional analyst disposition notes..."
                  className="w-full px-3 py-2 rounded-sm bg-light-surface-container-low dark:bg-dark-surface-container text-xs text-light-on-surface dark:text-dark-on-surface border border-light-outline-variant dark:border-dark-outline-variant focus:border-accent focus:outline-none"
                />
                <div className="grid grid-cols-2 gap-2">
                  <button
                    type="button"
                    disabled={saving}
                    onClick={() => submitDecision("confirmed_fraud")}
                    className="inline-flex items-center justify-center gap-1.5 px-3 py-2 rounded-sm bg-light-block-container dark:bg-dark-block-container text-light-on-block-container dark:text-dark-on-block-container border border-light-block/40 dark:border-dark-block/40 text-xs font-medium hover:opacity-90 disabled:opacity-50"
                  >
                    <ShieldAlert className="w-3.5 h-3.5" />
                    <span>Confirm Fraud</span>
                  </button>
                  <button
                    type="button"
                    disabled={saving}
                    onClick={() => submitDecision("marked_safe")}
                    className="inline-flex items-center justify-center gap-1.5 px-3 py-2 rounded-sm bg-light-legitimate-container dark:bg-dark-legitimate-container text-light-on-legitimate-container dark:text-dark-on-legitimate-container border border-light-legitimate/40 dark:border-dark-legitimate/40 text-xs font-medium hover:opacity-90 disabled:opacity-50"
                  >
                    <CheckCircle2 className="w-3.5 h-3.5" />
                    <span>Mark Safe</span>
                  </button>
                </div>
              </div>
            </article>
          )}
        </section>
      )}
    </div>
  );
}
