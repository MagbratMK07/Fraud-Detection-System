import { useCallback, useEffect, useState } from "react";
import { ChevronLeft, ChevronRight, Download, Search } from "lucide-react";
import { useOutletContext } from "react-router-dom";
import type { AppShellOutletContext } from "../components/AppShell";
import { AnalystDecisionBadge, RiskBadge } from "../components/RiskBadge";
import { EmptyState, ErrorBanner, LoadingTableRows } from "../components/StateViews";
import { useAuth } from "../context/AuthContext";
import {
  apiFetch,
  domainDisplayName,
  downloadAuthenticatedCsv,
  formatCurrency,
  formatScoreValue,
  formatUtcTime,
} from "../lib/api";
import type { FraudEvent, PaginatedEvents } from "../types/api";

export function HistoryPage() {
  const { token, activeDomain } = useAuth();
  const { inspectEvent } = useOutletContext<AppShellOutletContext>();

  const [search, setSearch] = useState("");
  const [riskLevel, setRiskLevel] = useState("");
  const [analystStatus, setAnalystStatus] = useState("");
  const [source, setSource] = useState("");
  const [minAmount, setMinAmount] = useState("");
  const [maxAmount, setMaxAmount] = useState("");
  const [sortBy, setSortBy] = useState("created_at");
  const [offset, setOffset] = useState(0);
  const limit = 25;

  const [events, setEvents] = useState<FraudEvent[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const buildFilterQs = useCallback(
    (includePaging: boolean) => {
      const p = new URLSearchParams();
      if (activeDomain !== "all") p.set("fraud_domain", activeDomain);
      if (search.trim()) p.set("search", search.trim());
      if (riskLevel) p.set("risk_level", riskLevel);
      if (analystStatus) p.set("analyst_status", analystStatus);
      if (source) p.set("source", source);
      if (minAmount.trim()) p.set("min_amount", minAmount.trim());
      if (maxAmount.trim()) p.set("max_amount", maxAmount.trim());
      if (includePaging) {
        p.set("sort_by", sortBy);
        p.set("sort_dir", "desc");
        p.set("limit", String(limit));
        p.set("offset", String(offset));
      }
      return p.toString();
    },
    [activeDomain, search, riskLevel, analystStatus, source, minAmount, maxAmount, sortBy, offset]
  );

  const loadHistory = useCallback(async () => {
    if (!token) return;
    setLoading(true);
    setError(null);
    try {
      const res = await apiFetch<PaginatedEvents>(`/api/v1/events?${buildFilterQs(true)}`, {
        token,
      });
      setEvents(res.items);
      setTotal(res.total);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load history.");
    } finally {
      setLoading(false);
    }
  }, [token, buildFilterQs]);

  useEffect(() => {
    const t = setTimeout(loadHistory, 180);
    return () => clearTimeout(t);
  }, [loadHistory]);

  const resetFilters = () => {
    setSearch("");
    setRiskLevel("");
    setAnalystStatus("");
    setSource("");
    setMinAmount("");
    setMaxAmount("");
    setOffset(0);
  };

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-baseline gap-2.5">
          <h1 className="text-lg font-semibold tracking-tight text-light-on-surface dark:text-dark-on-surface">
            Event History &amp; Audit Archive
          </h1>
          <span className="font-mono text-xs text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums">
            {total.toLocaleString()} matching events
          </span>
        </div>

        <button
          type="button"
          onClick={() =>
            downloadAuthenticatedCsv(
              `/api/v1/events/export?${buildFilterQs(false)}`,
              "fraudshield_history_export.csv",
              token
            )
          }
          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-sm bg-light-surface-container-lowest dark:bg-dark-surface-container text-light-on-surface dark:text-dark-on-surface border border-light-outline-variant dark:border-dark-outline-variant text-xs font-medium hover:bg-light-surface-container-low dark:hover:bg-dark-surface-container-high"
        >
          <Download className="w-3.5 h-3.5" />
          <span>Export CSV</span>
        </button>
      </div>

      {/* Filter Bar */}
      <section className="p-3 rounded bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-12 gap-2.5 items-end">
        <label className="lg:col-span-4 flex flex-col gap-1">
          <span className="text-[11px] font-medium text-light-on-surface-variant dark:text-dark-on-surface-variant">
            Search Masked Entity, Channel, Location, or ID
          </span>
          <div className="relative flex items-center">
            <Search className="w-3.5 h-3.5 absolute left-2.5 text-light-on-surface-variant dark:text-dark-on-surface-variant" />
            <input
              type="text"
              value={search}
              onChange={(e) => {
                setSearch(e.target.value);
                setOffset(0);
              }}
              placeholder="e.g. 0366, corp.io, Chicago..."
              className="w-full pl-8 pr-2.5 py-1.5 rounded-sm bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant text-xs focus:border-accent focus:outline-none"
            />
          </div>
        </label>

        <label className="lg:col-span-2 flex flex-col gap-1">
          <span className="text-[11px] font-medium text-light-on-surface-variant dark:text-dark-on-surface-variant">
            Risk Level
          </span>
          <select
            value={riskLevel}
            onChange={(e) => {
              setRiskLevel(e.target.value);
              setOffset(0);
            }}
            className="w-full px-2.5 py-1.5 rounded-sm bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant text-xs"
          >
            <option value="">All Levels</option>
            <option value="Block">Block</option>
            <option value="Review">Review</option>
            <option value="Legitimate">Legitimate</option>
          </select>
        </label>

        <label className="lg:col-span-2 flex flex-col gap-1">
          <span className="text-[11px] font-medium text-light-on-surface-variant dark:text-dark-on-surface-variant">
            Analyst Status
          </span>
          <select
            value={analystStatus}
            onChange={(e) => {
              setAnalystStatus(e.target.value);
              setOffset(0);
            }}
            className="w-full px-2.5 py-1.5 rounded-sm bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant text-xs"
          >
            <option value="">All Statuses</option>
            <option value="unreviewed">Unreviewed</option>
            <option value="confirmed_fraud">Confirmed Fraud</option>
            <option value="marked_safe">Marked Safe</option>
          </select>
        </label>

        <label className="lg:col-span-2 flex flex-col gap-1">
          <span className="text-[11px] font-medium text-light-on-surface-variant dark:text-dark-on-surface-variant">
            Source / Sort
          </span>
          <div className="grid grid-cols-2 gap-1.5">
            <select
              value={source}
              onChange={(e) => {
                setSource(e.target.value);
                setOffset(0);
              }}
              className="px-2 py-1.5 rounded-sm bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant text-xs"
            >
              <option value="">All</option>
              <option value="manual">Manual</option>
              <option value="csv_upload">CSV</option>
              <option value="live_feed">Live</option>
            </select>
            <select
              value={sortBy}
              onChange={(e) => setSortBy(e.target.value)}
              className="px-2 py-1.5 rounded-sm bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant text-xs"
            >
              <option value="created_at">Newest</option>
              <option value="fraud_probability">Score</option>
              <option value="amount">Amount</option>
            </select>
          </div>
        </label>

        <div className="lg:col-span-2 flex flex-col gap-1">
          <span className="text-[11px] font-medium text-light-on-surface-variant dark:text-dark-on-surface-variant">
            Amount Min / Max
          </span>
          <div className="grid grid-cols-2 gap-1.5">
            <input
              type="number"
              placeholder="Min"
              value={minAmount}
              onChange={(e) => {
                setMinAmount(e.target.value);
                setOffset(0);
              }}
              className="w-full px-2 py-1.5 rounded-sm bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant font-mono text-xs tabular-nums"
            />
            <input
              type="number"
              placeholder="Max"
              value={maxAmount}
              onChange={(e) => {
                setMaxAmount(e.target.value);
                setOffset(0);
              }}
              className="w-full px-2 py-1.5 rounded-sm bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant font-mono text-xs tabular-nums"
            />
          </div>
        </div>
      </section>

      {error && <ErrorBanner message={error} onRetry={loadHistory} />}

      {loading ? (
        <LoadingTableRows rows={8} cols={7} />
      ) : events.length === 0 ? (
        <EmptyState
          title="No matching history records"
          description="No transactions or login events match the active filters."
          actionLabel="Clear Filters"
          onAction={resetFilters}
        />
      ) : (
        <>
          <div className="rounded bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant overflow-x-auto">
            <table className="w-full text-left border-collapse text-xs">
              <thead className="bg-light-surface-container-low dark:bg-dark-surface-container border-b border-light-outline-variant dark:border-dark-outline-variant text-light-on-surface-variant dark:text-dark-on-surface-variant">
                <tr>
                  <th className="px-3 py-2 font-medium">Event Time</th>
                  <th className="px-3 py-2 font-medium">Domain</th>
                  <th className="px-3 py-2 font-medium">Source</th>
                  <th className="px-3 py-2 font-medium">Masked Entity</th>
                  <th className="px-3 py-2 font-medium text-right">Amount</th>
                  <th className="px-3 py-2 font-medium text-right">Score</th>
                  <th className="px-3 py-2 font-medium">Verdict</th>
                  <th className="px-3 py-2 font-medium">Disposition</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-light-outline-variant dark:divide-dark-outline-variant">
                {events.map((evt) => {
                  const sc = formatScoreValue(evt.fraud_probability, evt.fraud_domain);
                  return (
                    <tr
                      key={evt.id}
                      onClick={() => inspectEvent(evt)}
                      className="cursor-pointer hover:bg-light-surface-container-low dark:hover:bg-dark-surface-container transition-colors"
                    >
                      <td className="px-3 py-2 font-mono text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums whitespace-nowrap">
                        {formatUtcTime(evt.event_time)}
                      </td>
                      <td className="px-3 py-2 whitespace-nowrap">{domainDisplayName(evt.fraud_domain)}</td>
                      <td className="px-3 py-2 font-mono whitespace-nowrap">{evt.source}</td>
                      <td className="px-3 py-2 font-mono whitespace-nowrap">{evt.entity_masked}</td>
                      <td className="px-3 py-2 font-mono text-right tabular-nums whitespace-nowrap">
                        {evt.amount !== null ? formatCurrency(evt.amount, evt.currency ?? "USD") : "—"}
                      </td>
                      <td className="px-3 py-2 font-mono text-right tabular-nums whitespace-nowrap">
                        {sc.primary}
                      </td>
                      <td className="px-3 py-2 whitespace-nowrap">
                        <RiskBadge level={evt.risk_level} />
                      </td>
                      <td className="px-3 py-2 whitespace-nowrap">
                        <AnalystDecisionBadge status={evt.analyst_status} />
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          <div className="flex items-center justify-between text-xs text-light-on-surface-variant dark:text-dark-on-surface-variant">
            <span className="font-mono tabular-nums">
              Showing {offset + 1}–{Math.min(offset + limit, total)} of {total}
            </span>
            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={offset === 0}
                onClick={() => setOffset((o) => Math.max(0, o - limit))}
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-sm border border-light-outline-variant dark:border-dark-outline-variant disabled:opacity-40"
              >
                <ChevronLeft className="w-3.5 h-3.5" />
                <span>Prev</span>
              </button>
              <button
                type="button"
                disabled={offset + limit >= total}
                onClick={() => setOffset((o) => o + limit)}
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-sm border border-light-outline-variant dark:border-dark-outline-variant disabled:opacity-40"
              >
                <span>Next</span>
                <ChevronRight className="w-3.5 h-3.5" />
              </button>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
