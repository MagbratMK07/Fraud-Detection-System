import { useCallback, useEffect, useState } from "react";
import { Bar, Line } from "react-chartjs-2";
import { useNavigate, useOutletContext } from "react-router-dom";
import type { AppShellOutletContext } from "../components/AppShell";
import { RiskBadge } from "../components/RiskBadge";
import { EmptyState, ErrorBanner, LoadingCards, LoadingTableRows } from "../components/StateViews";
import { useAuth } from "../context/AuthContext";
import { useTheme } from "../context/ThemeContext";
import {
  apiFetch,
  domainDisplayName,
  formatCurrency,
  formatPercent,
  formatScoreValue,
  formatUtcTime,
} from "../lib/api";
import { getChartPalette } from "../lib/charts";
import type { AnalyticsOverview, FraudEvent, PaginatedEvents } from "../types/api";

export function DashboardPage() {
  const navigate = useNavigate();
  const { token, activeDomain, domains } = useAuth();
  const { theme } = useTheme();
  const { inspectEvent } = useOutletContext<AppShellOutletContext>();

  const [overview, setOverview] = useState<AnalyticsOverview | null>(null);
  const [recentEvents, setRecentEvents] = useState<FraudEvent[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    if (!token) return;
    setLoading(true);
    setError(null);
    const domainQs = activeDomain !== "all" ? `fraud_domain=${encodeURIComponent(activeDomain)}` : "";
    try {
      const [ovRes, evRes] = await Promise.all([
        apiFetch<AnalyticsOverview>(`/api/v1/analytics/overview${domainQs ? `?${domainQs}` : ""}`, {
          token,
        }),
        apiFetch<PaginatedEvents>(
          `/api/v1/events?limit=8&sort_by=created_at&sort_dir=desc${domainQs ? `&${domainQs}` : ""}`,
          { token }
        ),
      ]);
      setOverview(ovRes);
      setRecentEvents(evRes.items);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load analytics overview.");
    } finally {
      setLoading(false);
    }
  }, [token, activeDomain]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const palette = getChartPalette(theme);
  const activeDomainMeta = domains.find((d) => d.domain_id === activeDomain);

  const trendData = {
    labels: (overview?.risk_trends ?? []).map((t) => t.bucket),
    datasets: [
      {
        label: "Legitimate",
        data: (overview?.risk_trends ?? []).map((t) => t.legitimate),
        borderColor: palette.legitimate,
        backgroundColor: "transparent",
        tension: 0.25,
        pointRadius: 2,
      },
      {
        label: "Review",
        data: (overview?.risk_trends ?? []).map((t) => t.review),
        borderColor: palette.review,
        backgroundColor: "transparent",
        tension: 0.25,
        pointRadius: 2,
      },
      {
        label: "Block",
        data: (overview?.risk_trends ?? []).map((t) => t.block),
        borderColor: palette.block,
        backgroundColor: "transparent",
        tension: 0.25,
        pointRadius: 2,
      },
    ],
  };

  const categoryData = {
    labels: (overview?.top_categories_or_channels ?? []).slice(0, 7).map((c) => c.name),
    datasets: [
      {
        label: "Flagged",
        data: (overview?.top_categories_or_channels ?? []).slice(0, 7).map((c) => c.flagged),
        backgroundColor: palette.block,
      },
      {
        label: "Legitimate",
        data: (overview?.top_categories_or_channels ?? [])
          .slice(0, 7)
          .map((c) => Math.max(0, c.total - c.flagged)),
        backgroundColor: palette.grid,
      },
    ],
  };

  return (
    <div className="flex flex-col gap-5">
      {/* Page Title */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-baseline gap-2.5 flex-wrap">
          <h1 className="text-lg font-semibold tracking-tight text-light-on-surface dark:text-dark-on-surface">
            Multi-Domain Risk Overview
          </h1>
          <span className="font-mono text-xs text-light-on-surface-variant dark:text-dark-on-surface-variant">
            {activeDomain === "all" ? "All Active Domains" : domainDisplayName(activeDomain)}
          </span>
        </div>

        {activeDomainMeta && (
          <div className="font-mono text-xs text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums">
            Active Cutoffs: Review &ge; {activeDomainMeta.review_threshold.toFixed(2)} · Block &ge;{" "}
            {activeDomainMeta.block_threshold.toFixed(2)}
          </div>
        )}
      </div>

      {error && <ErrorBanner message={error} onRetry={loadData} />}

      {loading ? (
        <>
          <LoadingCards count={4} />
          <LoadingTableRows rows={5} cols={6} />
        </>
      ) : !overview || overview.kpis.total_events === 0 ? (
        <EmptyState
          title="No scored events recorded yet"
          description="Use Live Monitor to replay holdout transactions, submit a Check Transaction event, or upload a CSV batch to populate live database metrics."
          actionLabel="Open Live Monitor"
          onAction={() => navigate("/live-monitor")}
        />
      ) : (
        <>
          {/* KPI Strip */}
          <section className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
            <article className="p-4 rounded bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant flex flex-col justify-between gap-1.5">
              <span className="text-xs font-medium text-light-on-surface-variant dark:text-dark-on-surface-variant">
                Total Events
              </span>
              <div className="flex items-baseline justify-between gap-2">
                <span className="text-2xl font-semibold text-light-on-surface dark:text-dark-on-surface tabular-nums">
                  {overview.kpis.total_events.toLocaleString()}
                </span>
                <span className="font-mono text-xs text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums">
                  {formatCurrency(overview.kpis.total_amount)} vol
                </span>
              </div>
            </article>

            <article className="p-4 rounded bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant flex flex-col justify-between gap-1.5">
              <span className="text-xs font-medium text-light-on-surface-variant dark:text-dark-on-surface-variant">
                Flagged Exposure
              </span>
              <div className="flex items-baseline justify-between gap-2">
                <span className="text-2xl font-semibold text-light-on-surface dark:text-dark-on-surface tabular-nums">
                  {formatCurrency(overview.kpis.flagged_amount)}
                </span>
                <span className="font-mono text-xs text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums">
                  {overview.kpis.flagged_count.toLocaleString()} flagged
                </span>
              </div>
            </article>

            <article className="p-4 rounded bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant flex flex-col justify-between gap-1.5">
              <span className="text-xs font-medium text-light-on-surface-variant dark:text-dark-on-surface-variant">
                Flagged Rate (Block + Review)
              </span>
              <div className="flex items-baseline justify-between gap-2">
                <span className="text-2xl font-semibold text-light-on-surface dark:text-dark-on-surface tabular-nums">
                  {formatPercent(overview.kpis.flagged_rate, 2)}
                </span>
                <span className="font-mono text-xs text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums">
                  {overview.kpis.block_count} Block · {overview.kpis.review_count} Review
                </span>
              </div>
            </article>

            <article className="p-4 rounded bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant flex flex-col justify-between gap-1.5">
              <span className="text-xs font-medium text-light-on-surface-variant dark:text-dark-on-surface-variant">
                Pending Analyst Queue
              </span>
              <div className="flex items-baseline justify-between gap-2">
                <span className="text-2xl font-semibold text-light-on-surface dark:text-dark-on-surface tabular-nums">
                  {overview.kpis.pending_alerts_count.toLocaleString()}
                </span>
                <span className="font-mono text-xs text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums">
                  {overview.kpis.confirmed_fraud_count} Fraud · {overview.kpis.marked_safe_count} Safe
                </span>
              </div>
            </article>
          </section>

          {/* Charts Row */}
          <section className="grid grid-cols-1 lg:grid-cols-12 gap-4">
            <article className="lg:col-span-7 p-4 rounded bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant flex flex-col gap-3">
              <div>
                <h2 className="text-sm font-semibold text-light-on-surface dark:text-dark-on-surface">
                  Risk Trends Over Event Time
                </h2>
                <p className="text-xs text-light-on-surface-variant dark:text-dark-on-surface-variant">
                  Daily event counts split by Legitimate, Review, and Block
                </p>
              </div>
              <div className="h-56">
                <Line
                  data={trendData}
                  options={{
                    responsive: true,
                    maintainAspectRatio: false,
                    plugins: {
                      legend: {
                        labels: { color: palette.text, boxWidth: 10, font: { size: 11 } },
                      },
                    },
                    scales: {
                      x: {
                        ticks: { color: palette.text, font: { size: 10 } },
                        grid: { color: palette.grid },
                      },
                      y: {
                        beginAtZero: true,
                        ticks: { color: palette.text, font: { size: 10 }, precision: 0 },
                        grid: { color: palette.grid },
                      },
                    },
                  }}
                />
              </div>
            </article>

            <article className="lg:col-span-5 p-4 rounded bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant flex flex-col gap-3">
              <div>
                <h2 className="text-sm font-semibold text-light-on-surface dark:text-dark-on-surface">
                  Top Categories &amp; Channels
                </h2>
                <p className="text-xs text-light-on-surface-variant dark:text-dark-on-surface-variant">
                  Flagged vs legitimate volume across highest-risk channels
                </p>
              </div>
              <div className="h-56">
                <Bar
                  data={categoryData}
                  options={{
                    indexAxis: "y",
                    responsive: true,
                    maintainAspectRatio: false,
                    plugins: {
                      legend: {
                        labels: { color: palette.text, boxWidth: 10, font: { size: 11 } },
                      },
                    },
                    scales: {
                      x: {
                        stacked: true,
                        ticks: { color: palette.text, font: { size: 10 }, precision: 0 },
                        grid: { color: palette.grid },
                      },
                      y: {
                        stacked: true,
                        ticks: { color: palette.text, font: { size: 10 } },
                        grid: { display: false },
                      },
                    },
                  }}
                />
              </div>
            </article>
          </section>

          {/* Domain & Top Locations Row */}
          <section className="grid grid-cols-1 lg:grid-cols-12 gap-4">
            <article className="lg:col-span-6 p-4 rounded bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant flex flex-col gap-3">
              <h2 className="text-sm font-semibold text-light-on-surface dark:text-dark-on-surface">
                Domain Risk Breakdown
              </h2>
              <div className="flex flex-col gap-3">
                {overview.domain_breakdown.map((d) => {
                  const legPct = d.total ? ((d.legitimate / d.total) * 100).toFixed(1) : "0";
                  const revPct = d.total ? ((d.review / d.total) * 100).toFixed(1) : "0";
                  const blkPct = d.total ? ((d.block / d.total) * 100).toFixed(1) : "0";
                  return (
                    <div key={d.fraud_domain} className="flex flex-col gap-1">
                      <div className="flex items-center justify-between text-xs">
                        <span className="font-medium text-light-on-surface dark:text-dark-on-surface">
                          {domainDisplayName(d.fraud_domain)}
                        </span>
                        <span className="font-mono text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums">
                          {d.total} events · {formatPercent(d.flagged_rate, 1)} flagged
                        </span>
                      </div>
                      <div className="h-2 w-full rounded-full bg-light-surface-container dark:bg-dark-surface-container-high overflow-hidden flex">
                        <div className="bg-light-legitimate dark:bg-dark-legitimate" style={{ width: `${legPct}%` }} />
                        <div className="bg-light-review dark:bg-dark-review" style={{ width: `${revPct}%` }} />
                        <div className="bg-light-block dark:bg-dark-block" style={{ width: `${blkPct}%` }} />
                      </div>
                    </div>
                  );
                })}
              </div>
            </article>

            <article className="lg:col-span-6 p-4 rounded bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant flex flex-col gap-3">
              <h2 className="text-sm font-semibold text-light-on-surface dark:text-dark-on-surface">
                Top Flagged Locations
              </h2>
              {overview.top_locations.length === 0 ? (
                <p className="text-xs text-light-on-surface-variant dark:text-dark-on-surface-variant">
                  No geographic location attributes in filtered events.
                </p>
              ) : (
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                  {overview.top_locations.slice(0, 6).map((loc) => (
                    <div
                      key={loc.name}
                      className="px-3 py-2 rounded-sm bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant flex items-center justify-between gap-2 text-xs"
                    >
                      <span className="truncate text-light-on-surface dark:text-dark-on-surface">{loc.name}</span>
                      <span className="font-mono text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums shrink-0">
                        {loc.flagged}/{loc.total} flagged
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </article>
          </section>

          {/* Recent Events Table */}
          <article className="rounded bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant overflow-hidden">
            <header className="px-4 py-3 border-b border-light-outline-variant dark:border-dark-outline-variant flex items-center justify-between">
              <h2 className="text-sm font-semibold text-light-on-surface dark:text-dark-on-surface">
                Recent Scored Events
              </h2>
              <button
                type="button"
                onClick={() => navigate("/history")}
                className="text-xs text-accent hover:underline"
              >
                View full history
              </button>
            </header>
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse text-xs">
                <thead className="bg-light-surface-container-low dark:bg-dark-surface-container border-b border-light-outline-variant dark:border-dark-outline-variant text-light-on-surface-variant dark:text-dark-on-surface-variant">
                  <tr>
                    <th className="px-3 py-2 font-medium">Event Time</th>
                    <th className="px-3 py-2 font-medium">Domain</th>
                    <th className="px-3 py-2 font-medium">Entity</th>
                    <th className="px-3 py-2 font-medium text-right">Amount</th>
                    <th className="px-3 py-2 font-medium text-right">Score</th>
                    <th className="px-3 py-2 font-medium">Risk</th>
                    <th className="px-3 py-2 font-medium">Primary Reason</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-light-outline-variant dark:divide-dark-outline-variant">
                  {recentEvents.map((evt) => {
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
                        <td className="px-3 py-2 text-light-on-surface-variant dark:text-dark-on-surface-variant max-w-xs truncate">
                          {evt.top_reasons_json?.[0]?.detail ?? "—"}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </article>
        </>
      )}
    </div>
  );
}
