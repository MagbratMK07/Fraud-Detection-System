import { useCallback, useEffect, useRef, useState } from "react";
import { Pause, Play, RotateCcw, StepForward } from "lucide-react";
import { useOutletContext } from "react-router-dom";
import type { AppShellOutletContext } from "../components/AppShell";
import { MaturityBadge, RiskBadge } from "../components/RiskBadge";
import { EmptyState, ErrorBanner, LoadingTableRows } from "../components/StateViews";
import { useAuth } from "../context/AuthContext";
import {
  apiFetch,
  domainDisplayName,
  formatCurrency,
  formatScoreValue,
  formatUtcTime,
} from "../lib/api";
import type { FraudEvent, LiveFeedTickResponse, ReplayDomainInfo } from "../types/api";

const SPEEDS = [
  { label: "0.5x", intervalMs: 3200 },
  { label: "1x", intervalMs: 1800 },
  { label: "2x", intervalMs: 1000 },
  { label: "5x", intervalMs: 500 },
  { label: "10x", intervalMs: 250 },
];

export function LiveMonitorPage() {
  const { token, activeDomain } = useAuth();
  const { inspectEvent, refreshPendingAlerts } = useOutletContext<AppShellOutletContext>();

  const [replayDomains, setReplayDomains] = useState<ReplayDomainInfo[]>([]);
  const [selectedDomain, setSelectedDomain] = useState<string>("card");
  const [running, setRunning] = useState(false);
  const [speedIdx, setSpeedIdx] = useState(1);
  const [batchSize, setBatchSize] = useState(3);
  const [offset, setOffset] = useState(0);
  const [riskFilter, setRiskFilter] = useState<"all" | "flagged" | "block">("all");
  const [streamEvents, setStreamEvents] = useState<FraudEvent[]>([]);
  const [loadingInfo, setLoadingInfo] = useState(true);
  const [tickBusy, setTickBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const offsetRef = useRef(offset);
  offsetRef.current = offset;

  useEffect(() => {
    if (activeDomain !== "all") {
      setSelectedDomain(activeDomain);
      setOffset(0);
    }
  }, [activeDomain]);

  useEffect(() => {
    if (!token) return;
    setLoadingInfo(true);
    apiFetch<{ domains: ReplayDomainInfo[] }>("/api/v1/live-feed/replay-info", { token })
      .then((res) => setReplayDomains(res.domains))
      .catch((err) => setError(err instanceof Error ? err.message : "Unable to load replay info."))
      .finally(() => setLoadingInfo(false));
  }, [token]);

  const executeTick = useCallback(async () => {
    if (!token || tickBusy) return;
    setTickBusy(true);
    setError(null);
    try {
      const res = await apiFetch<LiveFeedTickResponse>("/api/v1/live-feed/tick", {
        method: "POST",
        token,
        body: JSON.stringify({
          fraud_domain: selectedDomain,
          batch_size: batchSize,
          offset: offsetRef.current,
        }),
      });
      setOffset(res.next_offset);
      setStreamEvents((prev) => [...res.events.slice().reverse(), ...prev].slice(0, 100));
      refreshPendingAlerts();
    } catch (err) {
      setRunning(false);
      setError(err instanceof Error ? err.message : "Replay tick failed.");
    } finally {
      setTickBusy(false);
    }
  }, [token, tickBusy, selectedDomain, batchSize, refreshPendingAlerts]);

  useEffect(() => {
    if (!running) return;
    const ms = SPEEDS[speedIdx]?.intervalMs ?? 1800;
    const id = setInterval(() => {
      executeTick();
    }, ms);
    return () => clearInterval(id);
  }, [running, speedIdx, executeTick]);

  const selectedInfo = replayDomains.find((d) => d.fraud_domain === selectedDomain);
  const filteredRows = streamEvents.filter((evt) => {
    if (riskFilter === "flagged") return evt.risk_level === "Review" || evt.risk_level === "Block";
    if (riskFilter === "block") return evt.risk_level === "Block";
    return true;
  });

  return (
    <div className="flex flex-col gap-4">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2.5 flex-wrap">
          <h1 className="text-lg font-semibold tracking-tight text-light-on-surface dark:text-dark-on-surface">
            Live Stream Monitor
          </h1>
          <span className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-xs border border-light-outline-variant dark:border-dark-outline-variant bg-light-surface-container-low dark:bg-dark-surface-container text-xs font-mono">
            <span
              className={`w-2 h-2 rounded-full ${
                running ? "bg-light-legitimate dark:bg-dark-legitimate animate-pulse" : "bg-light-outline dark:bg-dark-outline"
              }`}
            />
            <span>{running ? "Replaying Holdout Stream" : "Paused"}</span>
          </span>
        </div>
        {selectedInfo && (
          <div className="flex items-center gap-2 text-xs font-mono text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums">
            <MaturityBadge maturity={selectedInfo.maturity} />
            <span>
              Cursor {offset} / {selectedInfo.total_rows.toLocaleString()} holdout events
            </span>
          </div>
        )}
      </div>

      {/* Controls Bar */}
      <section className="p-3 rounded bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-3">
          <label className="flex items-center gap-2 text-xs">
            <span className="text-light-on-surface-variant dark:text-dark-on-surface-variant font-medium">
              Stream Domain:
            </span>
            <select
              value={selectedDomain}
              onChange={(e) => {
                setRunning(false);
                setSelectedDomain(e.target.value);
                setOffset(0);
              }}
              className="px-2.5 py-1.5 rounded-sm bg-light-surface-container-low dark:bg-dark-surface-container text-light-on-surface dark:text-dark-on-surface border border-light-outline-variant dark:border-dark-outline-variant text-xs focus:border-accent focus:outline-none"
            >
              {replayDomains.map((d) => (
                <option key={d.fraud_domain} value={d.fraud_domain}>
                  {d.display_name} ({d.total_rows} rows)
                </option>
              ))}
            </select>
          </label>

          <label className="flex items-center gap-1.5 text-xs">
            <span className="text-light-on-surface-variant dark:text-dark-on-surface-variant">Events/tick:</span>
            <select
              value={batchSize}
              onChange={(e) => setBatchSize(Number(e.target.value))}
              className="px-2 py-1 rounded-sm bg-light-surface-container-low dark:bg-dark-surface-container text-light-on-surface dark:text-dark-on-surface border border-light-outline-variant dark:border-dark-outline-variant font-mono text-xs"
            >
              <option value={1}>1</option>
              <option value={3}>3</option>
              <option value={5}>5</option>
              <option value={10}>10</option>
            </select>
          </label>

          <div className="flex items-center gap-1 pl-2 border-l border-light-outline-variant dark:border-dark-outline-variant">
            {(["all", "flagged", "block"] as const).map((f) => (
              <button
                key={f}
                type="button"
                onClick={() => setRiskFilter(f)}
                className={`px-2 py-1 rounded-xs text-xs font-medium ${
                  riskFilter === f
                    ? "bg-light-surface-container-high dark:bg-dark-surface-container-high text-light-on-surface dark:text-dark-on-surface"
                    : "text-light-on-surface-variant dark:text-dark-on-surface-variant hover:text-light-on-surface dark:hover:text-dark-on-surface"
                }`}
              >
                {f === "all" ? "All Events" : f === "flagged" ? "Flagged Only" : "Block Only"}
              </button>
            ))}
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => setRunning(true)}
            disabled={running || loadingInfo}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-sm bg-accent text-on-accent text-xs font-medium hover:opacity-90 disabled:opacity-50"
          >
            <Play className="w-3.5 h-3.5" />
            <span>Start</span>
          </button>

          <button
            type="button"
            onClick={() => setRunning(false)}
            disabled={!running}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-sm bg-light-surface-container-low dark:bg-dark-surface-container text-light-on-surface dark:text-dark-on-surface border border-light-outline-variant dark:border-dark-outline-variant text-xs font-medium disabled:opacity-50"
          >
            <Pause className="w-3.5 h-3.5" />
            <span>Pause</span>
          </button>

          <button
            type="button"
            onClick={executeTick}
            disabled={tickBusy || loadingInfo}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-sm bg-light-surface-container-low dark:bg-dark-surface-container text-light-on-surface dark:text-dark-on-surface border border-light-outline-variant dark:border-dark-outline-variant text-xs font-medium disabled:opacity-50"
          >
            <StepForward className="w-3.5 h-3.5" />
            <span>Step Tick</span>
          </button>

          <button
            type="button"
            onClick={() => {
              setRunning(false);
              setOffset(0);
              setStreamEvents([]);
            }}
            className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-sm bg-light-surface-container-low dark:bg-dark-surface-container text-light-on-surface-variant dark:text-dark-on-surface-variant border border-light-outline-variant dark:border-dark-outline-variant text-xs"
          >
            <RotateCcw className="w-3.5 h-3.5" />
            <span>Reset</span>
          </button>

          <div className="flex items-center gap-1 pl-2 border-l border-light-outline-variant dark:border-dark-outline-variant">
            {SPEEDS.map((sp, i) => (
              <button
                key={sp.label}
                type="button"
                onClick={() => setSpeedIdx(i)}
                className={`px-2 py-1 rounded-xs font-mono text-[11px] ${
                  speedIdx === i
                    ? "bg-light-surface-container-high dark:bg-dark-surface-container-high text-light-on-surface dark:text-dark-on-surface border border-light-outline-variant dark:border-dark-outline-variant"
                    : "text-light-on-surface-variant dark:text-dark-on-surface-variant"
                }`}
              >
                {sp.label}
              </button>
            ))}
          </div>
        </div>
      </section>

      {error && <ErrorBanner message={error} onRetry={executeTick} />}

      {loadingInfo ? (
        <LoadingTableRows rows={6} cols={6} />
      ) : filteredRows.length === 0 ? (
        <EmptyState
          title="No replay events streamed yet"
          description="Click Start for continuous simulated holdout playback, or Step Tick to score the next batch immediately through ScoringService."
          actionLabel="Score First Tick"
          onAction={executeTick}
        />
      ) : (
        <div className="rounded bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant overflow-x-auto">
          <table className="w-full text-left border-collapse text-xs">
            <thead className="bg-light-surface-container-low dark:bg-dark-surface-container border-b border-light-outline-variant dark:border-dark-outline-variant text-light-on-surface-variant dark:text-dark-on-surface-variant">
              <tr>
                <th className="px-3 py-2 font-medium">Event Time</th>
                <th className="px-3 py-2 font-medium">Domain</th>
                <th className="px-3 py-2 font-medium">Masked Entity</th>
                <th className="px-3 py-2 font-medium">Channel / Loc</th>
                <th className="px-3 py-2 font-medium text-right">Amount</th>
                <th className="px-3 py-2 font-medium text-right">Score</th>
                <th className="px-3 py-2 font-medium">Verdict</th>
                <th className="px-3 py-2 font-medium">Top Explanation</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-light-outline-variant dark:divide-dark-outline-variant">
              {filteredRows.map((evt) => {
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
                    <td className="px-3 py-2 truncate max-w-[170px]">
                      {evt.channel || "—"} {evt.location ? `· ${evt.location}` : ""}
                    </td>
                    <td className="px-3 py-2 font-mono text-right tabular-nums whitespace-nowrap">
                      {evt.amount !== null ? formatCurrency(evt.amount, evt.currency ?? "USD") : "—"}
                    </td>
                    <td className="px-3 py-2 font-mono text-right tabular-nums whitespace-nowrap">
                      {sc.primary}
                    </td>
                    <td className="px-3 py-2 whitespace-nowrap">
                      <RiskBadge level={evt.risk_level} />
                    </td>
                    <td className="px-3 py-2 text-light-on-surface-variant dark:text-dark-on-surface-variant truncate max-w-xs">
                      {evt.top_reasons_json?.[0]?.detail ?? "—"}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
