import { useCallback, useEffect, useState } from "react";
import { Bar, Line } from "react-chartjs-2";
import { CheckCircle2, Info } from "lucide-react";
import { DomainTabs } from "../components/DomainTabs";
import { MaturityBadge } from "../components/RiskBadge";
import { ErrorBanner, LoadingCards, LoadingTableRows } from "../components/StateViews";
import { useAuth } from "../context/AuthContext";
import { useTheme } from "../context/ThemeContext";
import { apiFetch, formatCurrency, formatPercent, formatUtcTime } from "../lib/api";
import { getChartPalette } from "../lib/charts";
import type { CalibrationBin, ConfusionMatrix, MlModelRun, ModelsResponse } from "../types/api";

function ConfusionMatrixCard({ title, cm }: { title: string; cm: ConfusionMatrix }) {
  return (
    <div className="p-3 rounded bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant flex flex-col gap-2">
      <div className="text-xs font-medium text-light-on-surface dark:text-dark-on-surface">{title}</div>
      <div className="grid grid-cols-2 gap-2 text-xs font-mono tabular-nums">
        <div className="p-2 rounded-xs bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant">
          <div className="text-[10px] text-light-on-surface-variant dark:text-dark-on-surface-variant">TN (Genuine Cleared)</div>
          <div className="text-sm font-semibold">{cm.tn.toLocaleString()}</div>
        </div>
        <div className="p-2 rounded-xs bg-light-review-container/40 dark:bg-dark-review-container/40 border border-light-review/30">
          <div className="text-[10px] text-light-on-review-container dark:text-dark-on-review-container">FP (False Alarm)</div>
          <div className="text-sm font-semibold">{cm.fp.toLocaleString()}</div>
        </div>
        <div className="p-2 rounded-xs bg-light-block-container/40 dark:bg-dark-block-container/40 border border-light-block/30">
          <div className="text-[10px] text-light-on-block-container dark:text-dark-on-block-container">FN (Missed Fraud)</div>
          <div className="text-sm font-semibold">{cm.fn.toLocaleString()}</div>
        </div>
        <div className="p-2 rounded-xs bg-light-legitimate-container/40 dark:bg-dark-legitimate-container/40 border border-light-legitimate/30">
          <div className="text-[10px] text-light-on-legitimate-container dark:text-dark-on-legitimate-container">TP (Fraud Caught)</div>
          <div className="text-sm font-semibold">{cm.tp.toLocaleString()}</div>
        </div>
      </div>
    </div>
  );
}

export function ModelPerformancePage() {
  const { token, domains, activeDomain } = useAuth();
  const { theme } = useTheme();

  const [selectedDomain, setSelectedDomain] = useState("card");
  const [data, setData] = useState<ModelsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (activeDomain !== "all") setSelectedDomain(activeDomain);
  }, [activeDomain]);

  const loadModels = useCallback(async () => {
    if (!token) return;
    setLoading(true);
    setError(null);
    try {
      const res = await apiFetch<ModelsResponse>("/api/v1/models", { token });
      setData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load model metrics.");
    } finally {
      setLoading(false);
    }
  }, [token]);

  useEffect(() => {
    loadModels();
  }, [loadModels]);

  const palette = getChartPalette(theme);
  const activeMl: MlModelRun | undefined = data?.ml_models.find(
    (m) => m.fraud_domain === selectedDomain && m.is_active
  );
  const activeRules = data?.rules_domains.find((r) => r.fraud_domain === selectedDomain);

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2.5 flex-wrap">
          <h1 className="text-lg font-semibold tracking-tight text-light-on-surface dark:text-dark-on-surface">
            Model Performance &amp; Calibration
          </h1>
          {activeMl && <MaturityBadge maturity={activeMl.maturity} />}
          {activeRules && <MaturityBadge maturity={activeRules.maturity} />}
        </div>
        {activeMl && (
          <span className="font-mono text-xs text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums">
            {activeMl.version} · Train {activeMl.train_rows.toLocaleString()} / Val{" "}
            {activeMl.val_rows.toLocaleString()} / Test {activeMl.test_rows.toLocaleString()} ·{" "}
            {formatUtcTime(activeMl.trained_at)}
          </span>
        )}
      </div>

      <div className="px-3 rounded bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant">
        <DomainTabs
          domains={domains}
          value={selectedDomain}
          onChange={setSelectedDomain}
          includeAll={false}
        />
      </div>

      {error && <ErrorBanner message={error} onRetry={loadModels} />}

      {loading ? (
        <>
          <LoadingCards count={4} />
          <LoadingTableRows rows={5} cols={6} />
        </>
      ) : activeRules ? (
        /* Account Takeover Rules-Only View */
        <div className="flex flex-col gap-4">
          <div className="p-4 rounded bg-light-primary-container/50 dark:bg-dark-primary-container/40 border border-accent/30 flex items-start gap-3 text-xs">
            <Info className="w-4 h-4 text-accent shrink-0 mt-0.5" />
            <div className="flex flex-col gap-1">
              <strong className="text-light-on-surface dark:text-dark-on-surface">
                Rules-Only Engine (No ML Model) · Labelled as &ldquo;{activeRules.score_label || "rule score"}&rdquo;
              </strong>
              <p className="text-light-on-surface-variant dark:text-dark-on-surface-variant">
                {activeRules.rationale}
              </p>
              <p className="font-mono text-light-on-surface dark:text-dark-on-surface">
                Formula: {activeRules.additive_formula} · Review &ge; {activeRules.review_threshold} · Block &ge; {activeRules.block_threshold}
              </p>
            </div>
          </div>

          <section className="grid grid-cols-1 sm:grid-cols-3 gap-4">
            <article className="p-4 rounded bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant">
              <div className="text-xs text-light-on-surface-variant dark:text-dark-on-surface-variant">Scoring Mode</div>
              <div className="mt-1 font-mono text-lg font-semibold">Rules Only ({activeRules.version})</div>
            </article>
            <article className="p-4 rounded bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant">
              <div className="text-xs text-light-on-surface-variant dark:text-dark-on-surface-variant">Events Screened in DB</div>
              <div className="mt-1 font-mono text-lg font-semibold tabular-nums">{activeRules.scored_events}</div>
            </article>
            <article className="p-4 rounded bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant">
              <div className="text-xs text-light-on-surface-variant dark:text-dark-on-surface-variant">Flagged Events in DB</div>
              <div className="mt-1 font-mono text-lg font-semibold tabular-nums">{activeRules.flagged_events}</div>
            </article>
          </section>

          <article className="p-4 rounded bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant flex flex-col gap-3">
            <h2 className="text-sm font-semibold">Additive Rule Score Weights</h2>
            <div className="overflow-x-auto border border-light-outline-variant dark:border-dark-outline-variant rounded">
              <table className="w-full text-left border-collapse text-xs">
                <thead className="bg-light-surface-container-low dark:bg-dark-surface-container border-b border-light-outline-variant dark:border-dark-outline-variant">
                  <tr>
                    <th className="px-3 py-2 font-medium">Rule ID</th>
                    <th className="px-3 py-2 font-medium">Trigger Condition</th>
                    <th className="px-3 py-2 font-medium text-right">Additive Weight</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-light-outline-variant dark:divide-dark-outline-variant">
                  {(activeRules.rule_weights ?? []).map((rw) => (
                    <tr key={rw.rule_id}>
                      <td className="px-3 py-2 font-mono">{rw.rule_id}</td>
                      <td className="px-3 py-2">{rw.condition}</td>
                      <td className="px-3 py-2 font-mono text-right tabular-nums">+{rw.weight}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </article>
        </div>
      ) : activeMl ? (
        /* ML Model View (card / bank_transfer) */
        (() => {
          const tm = activeMl.test_metrics_json;
          const vt = activeMl.val_thresholds;
          const valBins: CalibrationBin[] =
            activeMl.val_calibration.validation_eval_comparison?.[
              activeMl.val_calibration.selected_method
            ]?.bins ?? [];
          const calReport = activeMl.test_calibration.calibrated;
          const uncalReport = activeMl.test_calibration.uncalibrated;

          const compChartData = {
            labels: activeMl.comparison_json.map((c) => c.label),
            datasets: [
              {
                label: "Val-Fit PR-AUC",
                data: activeMl.comparison_json.map((c) => c.pr_auc),
                backgroundColor: palette.accent,
              },
              {
                label: "Val-Fit F1",
                data: activeMl.comparison_json.map((c) => c.f1),
                backgroundColor: palette.legitimate,
              },
            ],
          };

          const calBinsToPlot = calReport?.bins?.length ? calReport.bins : valBins;
          const calChartData = {
            labels: calBinsToPlot.map((b) => `${b.bin_low.toFixed(1)}-${b.bin_high.toFixed(1)}`),
            datasets: [
              {
                label: "Calibrated Empirical Rate",
                data: calBinsToPlot.map((b) => b.empirical_rate),
                borderColor: palette.accent,
                backgroundColor: palette.accent,
                tension: 0.2,
              },
              {
                label: "Perfect Calibration (Mean Pred)",
                data: calBinsToPlot.map((b) => b.mean_pred),
                borderColor: palette.text,
                borderDash: [4, 4],
                tension: 0,
              },
            ],
          };

          const ablation = activeMl.config_json?.ablation_without_drain as
            | Record<string, Record<string, unknown>>
            | undefined;
          const sampling = activeMl.config_json?.sampling_methodology as
            | Record<string, unknown>
            | undefined;
          const errorSummary = activeMl.error_analysis;

          return (
            <div className="flex flex-col gap-4">
              {/* Top Metrics Strip */}
              <section className="grid grid-cols-2 sm:grid-cols-4 gap-3">
                <article className="p-4 rounded bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant">
                  <div className="text-xs text-light-on-surface-variant dark:text-dark-on-surface-variant">
                    Holdout Test PR-AUC
                  </div>
                  <div className="mt-1 font-mono text-2xl font-semibold tabular-nums">
                    {tm.pr_auc.toFixed(4)}
                  </div>
                  <div className="font-mono text-[11px] text-light-on-surface-variant dark:text-dark-on-surface-variant">
                    Val PR-AUC {vt.pr_auc.toFixed(4)} · ROC-AUC {tm.roc_auc.toFixed(4)}
                  </div>
                </article>

                <article className="p-4 rounded bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant">
                  <div className="text-xs text-light-on-surface-variant dark:text-dark-on-surface-variant">
                    Block Tier (&ge; {tm.block_threshold.toFixed(2)})
                  </div>
                  <div className="mt-1 font-mono text-2xl font-semibold tabular-nums">
                    P {formatPercent(tm.block_tier.precision, 1)}
                  </div>
                  <div className="font-mono text-[11px] text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums">
                    Recall {formatPercent(tm.block_tier.recall, 1)} · {tm.block_tier.daily_alert_volume}/day
                  </div>
                </article>

                <article className="p-4 rounded bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant">
                  <div className="text-xs text-light-on-surface-variant dark:text-dark-on-surface-variant">
                    Flagged (&ge; Review {tm.review_threshold.toFixed(2)})
                  </div>
                  <div className="mt-1 font-mono text-2xl font-semibold tabular-nums">
                    R {formatPercent(tm.flagged_tier.recall, 1)}
                  </div>
                  <div className="font-mono text-[11px] text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums">
                    P {formatPercent(tm.flagged_tier.precision, 1)} · {tm.flagged_tier.daily_alert_volume}/day
                  </div>
                </article>

                <article className="p-4 rounded bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant">
                  <div className="text-xs text-light-on-surface-variant dark:text-dark-on-surface-variant">
                    Fraud Value Caught (Test)
                  </div>
                  <div className="mt-1 font-mono text-2xl font-semibold tabular-nums">
                    {formatPercent(activeMl.test_money_impact.fraud_value_caught_flagged_share, 2)}
                  </div>
                  <div className="font-mono text-[11px] text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums">
                    Gen flagged: {formatCurrency(activeMl.test_money_impact.genuine_value_wrongly_flagged_total)} (
                    {formatPercent(activeMl.test_money_impact.genuine_value_wrongly_flagged_share, 3)})
                  </div>
                </article>
              </section>

              {/* Charts Row */}
              <section className="grid grid-cols-1 lg:grid-cols-12 gap-4">
                <article className="lg:col-span-6 p-4 rounded bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant flex flex-col gap-3">
                  <div>
                    <h2 className="text-sm font-semibold">Candidate Model Comparison (Val-Fit)</h2>
                    <p className="text-xs text-light-on-surface-variant dark:text-dark-on-surface-variant">
                      Winner selected strictly by validation PR-AUC and F1
                    </p>
                  </div>
                  <div className="h-56">
                    <Bar
                      data={compChartData}
                      options={{
                        responsive: true,
                        maintainAspectRatio: false,
                        plugins: {
                          legend: { labels: { color: palette.text, boxWidth: 10, font: { size: 11 } } },
                        },
                        scales: {
                          x: { ticks: { color: palette.text, font: { size: 10 } }, grid: { display: false } },
                          y: {
                            min: 0,
                            max: 1.0,
                            ticks: { color: palette.text, font: { size: 10 } },
                            grid: { color: palette.grid },
                          },
                        },
                      }}
                    />
                  </div>
                </article>

                <article className="lg:col-span-6 p-4 rounded bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant flex flex-col gap-3">
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <h2 className="text-sm font-semibold">
                        Probability Calibration ({activeMl.test_calibration.method})
                      </h2>
                      <p className="text-xs text-light-on-surface-variant dark:text-dark-on-surface-variant">
                        Test Brier: {uncalReport.brier_score} &rarr; {calReport.brier_score} · ~80% bucket:{" "}
                        {calReport.near_80_bucket.empirical_rate !== null
                          ? formatPercent(calReport.near_80_bucket.empirical_rate, 1)
                          : "—"}
                      </p>
                    </div>
                  </div>
                  <div className="h-56">
                    <Line
                      data={calChartData}
                      options={{
                        responsive: true,
                        maintainAspectRatio: false,
                        plugins: {
                          legend: { labels: { color: palette.text, boxWidth: 10, font: { size: 11 } } },
                        },
                        scales: {
                          x: { ticks: { color: palette.text, font: { size: 10 } }, grid: { color: palette.grid } },
                          y: {
                            min: 0,
                            max: 1.0,
                            ticks: { color: palette.text, font: { size: 10 } },
                            grid: { color: palette.grid },
                          },
                        },
                      }}
                    />
                  </div>
                </article>
              </section>

              {/* Confusion Matrices & Comparison Table */}
              <section className="grid grid-cols-1 lg:grid-cols-12 gap-4">
                <article className="lg:col-span-5 p-4 rounded bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant flex flex-col gap-3">
                  <h2 className="text-sm font-semibold">Holdout Confusion Matrices</h2>
                  <ConfusionMatrixCard
                    title={`Block Tier (>= ${tm.block_threshold.toFixed(2)})`}
                    cm={tm.block_tier.confusion_matrix}
                  />
                  <ConfusionMatrixCard
                    title={`Flagged Tier (>= Review ${tm.review_threshold.toFixed(2)})`}
                    cm={tm.flagged_tier.confusion_matrix}
                  />
                </article>

                <article className="lg:col-span-7 p-4 rounded bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant flex flex-col gap-3">
                  <h2 className="text-sm font-semibold">Top Feature Importances &amp; Candidate Metrics</h2>
                  <div className="overflow-x-auto border border-light-outline-variant dark:border-dark-outline-variant rounded">
                    <table className="w-full text-left border-collapse text-xs">
                      <thead className="bg-light-surface-container-low dark:bg-dark-surface-container border-b border-light-outline-variant dark:border-dark-outline-variant">
                        <tr>
                          <th className="px-2.5 py-1.5 font-medium">Architecture</th>
                          <th className="px-2.5 py-1.5 font-medium text-right">PR-AUC</th>
                          <th className="px-2.5 py-1.5 font-medium text-right">Precision</th>
                          <th className="px-2.5 py-1.5 font-medium text-right">Recall</th>
                          <th className="px-2.5 py-1.5 font-medium text-right">F1</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-light-outline-variant dark:divide-dark-outline-variant">
                        {activeMl.comparison_json.map((row) => (
                          <tr
                            key={row.label}
                            className={row.is_winner ? "bg-light-primary-container/40 dark:bg-dark-surface-container-high" : ""}
                          >
                            <td className="px-2.5 py-1.5 flex items-center gap-1.5">
                              <span>{row.label}</span>
                              {row.is_winner && <CheckCircle2 className="w-3.5 h-3.5 text-accent" />}
                            </td>
                            <td className="px-2.5 py-1.5 font-mono text-right tabular-nums">{row.pr_auc.toFixed(4)}</td>
                            <td className="px-2.5 py-1.5 font-mono text-right tabular-nums">{row.precision.toFixed(4)}</td>
                            <td className="px-2.5 py-1.5 font-mono text-right tabular-nums">{row.recall.toFixed(4)}</td>
                            <td className="px-2.5 py-1.5 font-mono text-right tabular-nums">{row.f1.toFixed(4)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>

                  <div className="grid grid-cols-2 gap-2 pt-1">
                    {activeMl.feature_importance_json.slice(0, 8).map((fi) => (
                      <div key={fi.feature} className="flex flex-col gap-1 text-xs">
                        <div className="flex justify-between font-mono">
                          <span>{fi.feature}</span>
                          <span className="tabular-nums">{(fi.importance * 100).toFixed(1)}%</span>
                        </div>
                        <div className="h-1.5 rounded-full bg-light-surface-container dark:bg-dark-surface-container-high overflow-hidden">
                          <div className="h-full bg-accent" style={{ width: `${Math.min(100, fi.importance * 100 * 2)}%` }} />
                        </div>
                      </div>
                    ))}
                  </div>
                </article>
              </section>

              {/* Card Error Summary OR PaySim Ablation */}
              {errorSummary && errorSummary.missed_fraud_fn && (
                <article className="p-4 rounded bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
                  <div>
                    <h3 className="text-sm font-semibold text-light-block dark:text-dark-block">
                      Missed Fraud (FN below Review {tm.review_threshold.toFixed(2)})
                    </h3>
                    <p className="mt-1 font-mono tabular-nums">
                      Count: {String(errorSummary.missed_fraud_fn.count)} · Value:{" "}
                      {formatCurrency(Number(errorSummary.missed_fraud_fn.total_amount))} · Median:{" "}
                      {formatCurrency(Number(errorSummary.missed_fraud_fn.median_amount))}
                    </p>
                    <p className="mt-1 text-light-on-surface-variant dark:text-dark-on-surface-variant">
                      Zero 1h velocity share: {formatPercent(Number(errorSummary.missed_fraud_fn.zero_1h_velocity_share), 1)} · Night share:{" "}
                      {formatPercent(Number(errorSummary.missed_fraud_fn.night_share), 1)}
                    </p>
                  </div>
                  {errorSummary.false_alarm_flagged_fp && (
                    <div>
                      <h3 className="text-sm font-semibold text-light-review dark:text-dark-review">
                        False Alarms (FP &ge; Review {tm.review_threshold.toFixed(2)})
                      </h3>
                      <p className="mt-1 font-mono tabular-nums">
                        Count: {String(errorSummary.false_alarm_flagged_fp.count)} · Value:{" "}
                        {formatCurrency(Number(errorSummary.false_alarm_flagged_fp.total_amount))} · Median:{" "}
                        {formatCurrency(Number(errorSummary.false_alarm_flagged_fp.median_amount))}
                      </p>
                      <p className="mt-1 text-light-on-surface-variant dark:text-dark-on-surface-variant">
                        Night share: {formatPercent(Number(errorSummary.false_alarm_flagged_fp.night_share), 1)} · Zero 1h velocity:{" "}
                        {formatPercent(Number(errorSummary.false_alarm_flagged_fp.zero_1h_velocity_share), 1)}
                      </p>
                    </div>
                  )}
                </article>
              )}

              {ablation && sampling && (
                <article className="p-4 rounded bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant flex flex-col gap-3 text-xs">
                  <h2 className="text-sm font-semibold">
                    PaySim Sampling &amp; Validation Drain Signal Ablation
                  </h2>
                  <p className="font-mono text-light-on-surface-variant dark:text-dark-on-surface-variant">
                    Window: {String(sampling.train_window)} | Val: {String(sampling.val_window)} | Test: {String(sampling.test_window)}
                  </p>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                    {Object.entries(ablation).map(([k, v]) => (
                      <div
                        key={k}
                        className="p-3 rounded-sm bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant"
                      >
                        <div className="font-mono font-semibold">{k}</div>
                        <div className="mt-1 font-mono tabular-nums">
                          Val-Eval PR-AUC: {Number(v.pr_auc).toFixed(4)} · F1: {Number(v.f1).toFixed(4)} (P{" "}
                          {Number(v.precision).toFixed(4)}, R {Number(v.recall).toFixed(4)})
                        </div>
                      </div>
                    ))}
                  </div>
                </article>
              )}
            </div>
          );
        })()
      ) : null}
    </div>
  );
}
