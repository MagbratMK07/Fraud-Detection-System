import { useEffect, useState } from "react";
import { CheckCircle2, ShieldAlert, X } from "lucide-react";
import { useAuth } from "../context/AuthContext";
import {
  apiFetch,
  domainDisplayName,
  formatCurrency,
  formatScoreValue,
  formatUtcTime,
} from "../lib/api";
import type { FraudEvent } from "../types/api";
import { AnalystDecisionBadge, RiskBadge } from "./RiskBadge";

export function EventInspectorDrawer({
  event,
  onClose,
  onDecisionUpdated,
}: {
  event: FraudEvent | null;
  onClose: () => void;
  onDecisionUpdated?: (updated: FraudEvent) => void;
}) {
  const { token } = useAuth();
  const [detail, setDetail] = useState<FraudEvent | null>(event);
  const [notes, setNotes] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setDetail(event);
    setNotes(event?.analyst_notes ?? "");
    setError(null);
    if (!event || !token) return;

    let active = true;
    apiFetch<FraudEvent>(`/api/v1/events/${event.id}`, { token })
      .then((fresh) => {
        if (active) {
          setDetail(fresh);
          setNotes(fresh.analyst_notes ?? "");
        }
      })
      .catch(() => {
        // Keep passed event summary if refresh fails
      });
    return () => {
      active = false;
    };
  }, [event, token]);

  useEffect(() => {
    if (!event) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [event, onClose]);

  if (!detail) return null;

  const isRulesOnly = detail.fraud_domain === "account_takeover";
  const scoreDisplay = formatScoreValue(detail.fraud_probability, detail.fraud_domain);
  const maxImpact = Math.max(
    0.001,
    ...(detail.top_reasons_json ?? []).map((r) => Math.abs(r.impact))
  );

  const handleDecision = async (decision: "confirmed_fraud" | "marked_safe") => {
    if (!token) return;
    setSubmitting(true);
    setError(null);
    try {
      const updated = await apiFetch<FraudEvent>(`/api/v1/events/${detail.id}/decision`, {
        method: "POST",
        token,
        body: JSON.stringify({ decision, notes: notes.trim() || null }),
      });
      setDetail(updated);
      onDecisionUpdated?.(updated);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save analyst decision.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-40 flex justify-end bg-black/60 backdrop-blur-[1px]"
      onClick={onClose}
      role="dialog"
      aria-modal="true"
      aria-label={`Inspect event ${detail.id}`}
    >
      <aside
        className="w-full max-w-xl h-full bg-light-surface-container-lowest dark:bg-dark-surface-container-low border-l border-light-outline-variant dark:border-dark-outline-variant flex flex-col overflow-hidden"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <header className="px-5 py-4 border-b border-light-outline-variant dark:border-dark-outline-variant flex items-center justify-between gap-3">
          <div className="flex flex-col gap-1 min-w-0">
            <div className="flex items-center gap-2 flex-wrap">
              <span className="font-mono text-xs text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums">
                EVT-{detail.id}
              </span>
              <RiskBadge level={detail.risk_level} />
              <AnalystDecisionBadge status={detail.analyst_status} />
            </div>
            <h2 className="text-sm font-semibold text-light-on-surface dark:text-dark-on-surface truncate">
              {detail.entity_masked} · {domainDisplayName(detail.fraud_domain)}
            </h2>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close event inspector"
            className="p-1.5 rounded-sm border border-light-outline-variant dark:border-dark-outline-variant text-light-on-surface-variant dark:text-dark-on-surface-variant hover:text-light-on-surface dark:hover:text-dark-on-surface"
          >
            <X className="w-4 h-4" />
          </button>
        </header>

        {/* Scrollable Body */}
        <div className="flex-1 overflow-y-auto p-5 flex flex-col gap-5">
          {/* Score Strip */}
          <div className="grid grid-cols-3 gap-3">
            <div className="p-3 rounded bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant">
              <div className="text-[11px] font-medium text-light-on-surface-variant dark:text-dark-on-surface-variant">
                {isRulesOnly ? "Rule Score" : "Fraud Probability"}
              </div>
              <div className="mt-1 font-mono text-lg font-semibold text-light-on-surface dark:text-dark-on-surface tabular-nums">
                {scoreDisplay.primary}
              </div>
              <div className="font-mono text-[11px] text-light-on-surface-variant dark:text-dark-on-surface-variant">
                {scoreDisplay.caption}
              </div>
            </div>

            <div className="p-3 rounded bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant">
              <div className="text-[11px] font-medium text-light-on-surface-variant dark:text-dark-on-surface-variant">
                {isRulesOnly ? "Additive Rules Weight" : "Triggered Rule Score"}
              </div>
              <div className="mt-1 font-mono text-lg font-semibold text-light-on-surface dark:text-dark-on-surface tabular-nums">
                {detail.rule_score.toFixed(2)}
              </div>
              <div className="font-mono text-[11px] text-light-on-surface-variant dark:text-dark-on-surface-variant">
                Rev &ge; {detail.review_threshold_used.toFixed(2)} · Blk &ge;{" "}
                {detail.block_threshold_used.toFixed(2)}
              </div>
            </div>

            <div className="p-3 rounded bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant">
              <div className="text-[11px] font-medium text-light-on-surface-variant dark:text-dark-on-surface-variant">
                {detail.amount !== null ? "Transaction Amount" : "Channel / Country"}
              </div>
              <div className="mt-1 font-mono text-base font-semibold text-light-on-surface dark:text-dark-on-surface tabular-nums truncate">
                {detail.amount !== null
                  ? formatCurrency(detail.amount, detail.currency ?? "USD")
                  : detail.channel || "Login"}
              </div>
              <div className="font-mono text-[11px] text-light-on-surface-variant dark:text-dark-on-surface-variant truncate">
                {detail.location || detail.channel || "—"}
              </div>
            </div>
          </div>

          {isRulesOnly && (
            <div className="px-3 py-2 rounded-xs bg-light-primary-container/60 dark:bg-dark-primary-container/50 border border-accent/30 text-xs text-light-on-primary-container dark:text-dark-on-primary-container">
              <strong>Rules-Only Scoring:</strong> Account Takeover uses an explicit additive{" "}
              <span className="font-mono">rule score = min(1.0, sum of triggered weights)</span>.
              Solo VPN login (+0.15) remains below the 0.25 Review threshold unless paired with another signal.
            </div>
          )}

          {/* Top 3 Explanations */}
          <section className="flex flex-col gap-2.5">
            <div className="flex items-center justify-between">
              <h3 className="text-xs font-semibold uppercase tracking-wide text-light-on-surface-variant dark:text-dark-on-surface-variant">
                Top {detail.top_reasons_json?.length || 0} Explanations
              </h3>
              <span className="font-mono text-[11px] text-light-on-surface-variant dark:text-dark-on-surface-variant">
                {detail.model_version}
              </span>
            </div>
            <div className="flex flex-col gap-2">
              {(detail.top_reasons_json ?? []).map((reason, idx) => {
                const isUp = reason.direction === "increases_risk";
                const pct = Math.min(100, Math.round((Math.abs(reason.impact) / maxImpact) * 100));
                return (
                  <div
                    key={`${reason.feature}-${idx}`}
                    className="p-2.5 rounded-sm bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant flex flex-col gap-1.5"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-xs font-medium text-light-on-surface dark:text-dark-on-surface">
                        #{idx + 1} {reason.label}
                      </span>
                      <span
                        className={`font-mono text-[11px] font-medium ${
                          isUp
                            ? "text-light-block dark:text-dark-block"
                            : "text-light-legitimate dark:text-dark-legitimate"
                        }`}
                      >
                        {isUp ? "Raises Risk" : "Lowers Risk"}
                      </span>
                    </div>
                    <div className="h-1.5 w-full rounded-full bg-light-surface-container dark:bg-dark-surface-container-high overflow-hidden">
                      <div
                        className={`h-full ${
                          isUp
                            ? "bg-light-block dark:bg-dark-block"
                            : "bg-light-legitimate dark:bg-dark-legitimate"
                        }`}
                        style={{ width: `${pct}%` }}
                      />
                    </div>
                    <p className="font-mono text-[11px] text-light-on-surface-variant dark:text-dark-on-surface-variant">
                      {reason.detail}
                    </p>
                  </div>
                );
              })}
            </div>
          </section>

          {/* Triggered Rule Checks */}
          <section className="flex flex-col gap-2">
            <h3 className="text-xs font-semibold uppercase tracking-wide text-light-on-surface-variant dark:text-dark-on-surface-variant">
              Rule Checks ({detail.triggered_rules_json?.length || 0} Triggered)
            </h3>
            {detail.triggered_rules_json && detail.triggered_rules_json.length > 0 ? (
              <div className="flex flex-col gap-1.5">
                {detail.triggered_rules_json.map((rule) => (
                  <div
                    key={rule.rule_id}
                    className="px-3 py-2 rounded-sm bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant flex items-start justify-between gap-2"
                  >
                    <div>
                      <div className="text-xs font-medium text-light-on-surface dark:text-dark-on-surface">
                        {rule.label}
                      </div>
                      <div className="text-[11px] text-light-on-surface-variant dark:text-dark-on-surface-variant">
                        {rule.detail}
                      </div>
                    </div>
                    <span className="font-mono text-xs text-light-review dark:text-dark-review shrink-0 tabular-nums">
                      +{rule.risk_boost.toFixed(2)}
                    </span>
                  </div>
                ))}
              </div>
            ) : (
              <div className="px-3 py-2 rounded-sm bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant text-xs text-light-on-surface-variant dark:text-dark-on-surface-variant">
                No deterministic anomaly rules triggered on this event.
              </div>
            )}
          </section>

          {/* Engineered Features */}
          <section className="flex flex-col gap-2">
            <h3 className="text-xs font-semibold uppercase tracking-wide text-light-on-surface-variant dark:text-dark-on-surface-variant">
              Engineered Model Inputs &amp; Event Metadata
            </h3>
            <div className="grid grid-cols-2 gap-1.5 text-xs">
              <div className="px-2.5 py-1.5 rounded-xs bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant flex justify-between gap-2">
                <span className="text-light-on-surface-variant dark:text-dark-on-surface-variant">event_time</span>
                <span className="font-mono text-light-on-surface dark:text-dark-on-surface tabular-nums">
                  {formatUtcTime(detail.event_time)}
                </span>
              </div>
              <div className="px-2.5 py-1.5 rounded-xs bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant flex justify-between gap-2">
                <span className="text-light-on-surface-variant dark:text-dark-on-surface-variant">source</span>
                <span className="font-mono text-light-on-surface dark:text-dark-on-surface">{detail.source}</span>
              </div>
              {Object.entries(detail.engineered_features_json ?? {}).map(([k, v]) => (
                <div
                  key={k}
                  className="px-2.5 py-1.5 rounded-xs bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant flex justify-between gap-2"
                >
                  <span className="text-light-on-surface-variant dark:text-dark-on-surface-variant truncate">{k}</span>
                  <span className="font-mono text-light-on-surface dark:text-dark-on-surface tabular-nums truncate">
                    {String(v)}
                  </span>
                </div>
              ))}
            </div>
          </section>

          {/* Analyst Review Action */}
          <section className="pt-3 border-t border-light-outline-variant dark:border-dark-outline-variant flex flex-col gap-3">
            <div className="flex items-center justify-between">
              <h3 className="text-xs font-semibold uppercase tracking-wide text-light-on-surface-variant dark:text-dark-on-surface-variant">
                Analyst Disposition
              </h3>
              {detail.reviewed_by_username && (
                <span className="font-mono text-[11px] text-light-on-surface-variant dark:text-dark-on-surface-variant">
                  Last reviewed by {detail.reviewed_by_username} ({formatUtcTime(detail.reviewed_at)})
                </span>
              )}
            </div>
            {error && (
              <div className="text-xs text-light-block dark:text-dark-block">{error}</div>
            )}
            <textarea
              rows={2}
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
              placeholder="Record investigation notes (optional)..."
              className="w-full px-3 py-2 rounded-sm bg-light-surface-container-low dark:bg-dark-surface-container text-light-on-surface dark:text-dark-on-surface border border-light-outline-variant dark:border-dark-outline-variant text-xs focus:border-accent focus:outline-none"
            />
            <div className="grid grid-cols-2 gap-2">
              <button
                type="button"
                disabled={submitting}
                onClick={() => handleDecision("confirmed_fraud")}
                className="inline-flex items-center justify-center gap-1.5 px-3 py-2 rounded-sm bg-light-block-container dark:bg-dark-block-container text-light-on-block-container dark:text-dark-on-block-container border border-light-block/40 dark:border-dark-block/40 text-xs font-medium hover:opacity-90 disabled:opacity-50"
              >
                <ShieldAlert className="w-3.5 h-3.5" />
                <span>Confirm Fraud</span>
              </button>
              <button
                type="button"
                disabled={submitting}
                onClick={() => handleDecision("marked_safe")}
                className="inline-flex items-center justify-center gap-1.5 px-3 py-2 rounded-sm bg-light-legitimate-container dark:bg-dark-legitimate-container text-light-on-legitimate-container dark:text-dark-on-legitimate-container border border-light-legitimate/40 dark:border-dark-legitimate/40 text-xs font-medium hover:opacity-90 disabled:opacity-50"
              >
                <CheckCircle2 className="w-3.5 h-3.5" />
                <span>Mark Safe</span>
              </button>
            </div>
          </section>
        </div>
      </aside>
    </div>
  );
}
