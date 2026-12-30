import { FormEvent, useEffect, useState } from "react";
import { ShieldCheck, Zap } from "lucide-react";
import { useOutletContext } from "react-router-dom";
import type { AppShellOutletContext } from "../components/AppShell";
import { DomainTabs } from "../components/DomainTabs";
import { MaturityBadge, RiskBadge } from "../components/RiskBadge";
import { ErrorBanner, LoadingCards } from "../components/StateViews";
import { useAuth } from "../context/AuthContext";
import { apiFetch, formatCurrency, formatScoreValue } from "../lib/api";
import type { DomainFieldSpec, DomainMetadata, FraudEvent } from "../types/api";

const GENUINE_PRESETS: Record<string, Record<string, string | number | boolean>> = {
  card: {
    cc_num: "4532015112830366",
    trans_date_trans_time: "2026-12-30T14:22:00Z",
    amt: 38.45,
    category: "grocery_pos",
    channel: "pos",
    merchant: "Local Grocery Market",
    city: "Chicago",
    state: "IL",
    customer_age: 38,
    lat: 41.8781,
    long: -87.6298,
    merch_lat: 41.885,
    merch_long: -87.632,
  },
  bank_transfer: {
    origin_account: "C2048109211",
    event_time: "2026-12-30T11:15:00Z",
    amount: 245.0,
    transfer_type: "PAYMENT",
    oldbalance_org: 12450.0,
    dest_account: "M849102210",
    oldbalance_dest: 18500.0,
    location: "Austin, US",
  },
  account_takeover: {
    user_id: "remote.worker@fintech.io",
    timestamp: "2026-12-30T14:30:00Z",
    country: "United States",
    device_type: "Desktop",
    operating_system: "Windows",
    browser: "Chrome",
    login_success: true,
    failed_attempts: 0,
    vpn_used: true,
    new_device: false,
  },
};

function buildDefaults(meta: DomainMetadata, preset?: Record<string, unknown>) {
  const out: Record<string, string | number | boolean> = {};
  for (const field of meta.fields) {
    if (preset && preset[field.name] !== undefined) {
      out[field.name] = preset[field.name] as string | number | boolean;
    } else if (field.default !== null && field.default !== undefined) {
      out[field.name] = field.default;
    } else if (field.example !== null && field.example !== undefined && field.required) {
      out[field.name] = field.example;
    } else if (field.field_type === "boolean") {
      out[field.name] = false;
    } else {
      out[field.name] = "";
    }
  }
  return out;
}

function buildPayloadFromValues(
  fields: DomainFieldSpec[],
  values: Record<string, string | number | boolean>
): Record<string, unknown> {
  const payload: Record<string, unknown> = {};
  for (const f of fields) {
    const val = values[f.name];
    if (val === "" || val === undefined || val === null) continue;
    if (f.field_type === "number" || f.field_type === "integer") {
      const parsed = Number(val);
      if (!Number.isNaN(parsed)) payload[f.name] = parsed;
    } else if (f.field_type === "boolean") {
      payload[f.name] = Boolean(val);
    } else {
      payload[f.name] = String(val);
    }
  }
  return payload;
}

export function CheckTransactionPage() {
  const { token, domains, activeDomain } = useAuth();
  const { refreshPendingAlerts } = useOutletContext<AppShellOutletContext>();

  const [selectedDomain, setSelectedDomain] = useState<string>("card");
  const [formValues, setFormValues] = useState<Record<string, string | number | boolean>>({});
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<FraudEvent | null>(null);

  useEffect(() => {
    if (activeDomain !== "all") {
      setSelectedDomain(activeDomain);
    }
  }, [activeDomain]);

  const domainMeta = domains.find((d) => d.domain_id === selectedDomain) ?? domains[0];

  useEffect(() => {
    if (!domainMeta) return;
    setFormValues(buildDefaults(domainMeta));
    setResult(null);
    setError(null);
  }, [domainMeta?.domain_id]);

  const handleLoadSample = (kind: "risky" | "genuine") => {
    if (!domainMeta) return;
    if (kind === "genuine") {
      setFormValues(buildDefaults(domainMeta, GENUINE_PRESETS[domainMeta.domain_id]));
    } else {
      const riskyPreset: Record<string, unknown> = {};
      for (const f of domainMeta.fields) {
        if (f.example !== null && f.example !== undefined) {
          riskyPreset[f.name] = f.example;
        }
      }
      setFormValues(buildDefaults(domainMeta, riskyPreset));
    }
    setError(null);
  };

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!token || !domainMeta) return;
    setSubmitting(true);
    setError(null);
    try {
      const payload = buildPayloadFromValues(domainMeta.fields, formValues);
      const scored = await apiFetch<FraudEvent>("/api/v1/score/manual", {
        method: "POST",
        token,
        body: JSON.stringify({ fraud_domain: domainMeta.domain_id, payload }),
      });
      setResult(scored);
      refreshPendingAlerts();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to score event.");
    } finally {
      setSubmitting(false);
    }
  };

  if (!domainMeta) {
    return <LoadingCards count={2} />;
  }

  const isRulesOnly = domainMeta.scoring_mode === "rules_only";

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2.5 flex-wrap">
          <h1 className="text-lg font-semibold tracking-tight text-light-on-surface dark:text-dark-on-surface">
            Manual Event Scoring
          </h1>
          <MaturityBadge maturity={domainMeta.maturity} />
        </div>
        <span className="font-mono text-xs text-light-on-surface-variant dark:text-dark-on-surface-variant">
          Active Model: {domainMeta.active_model_version || "Rules Engine"} · Rev &ge;{" "}
          {domainMeta.review_threshold.toFixed(2)} / Blk &ge; {domainMeta.block_threshold.toFixed(2)}
        </span>
      </div>

      {/* Domain Tabs */}
      <div className="px-3 rounded bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant">
        <DomainTabs
          domains={domains}
          value={domainMeta.domain_id}
          onChange={setSelectedDomain}
          includeAll={false}
        />
      </div>

      {error && <ErrorBanner message={error} />}

      <section className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-start">
        {/* Form Card */}
        <article className="lg:col-span-7 p-4 rounded bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant flex flex-col gap-4">
          <header className="pb-3 border-b border-light-outline-variant dark:border-dark-outline-variant flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-sm font-semibold text-light-on-surface dark:text-dark-on-surface">
                {domainMeta.display_name} Input Payload
              </h2>
              <p className="text-xs text-light-on-surface-variant dark:text-dark-on-surface-variant">
                {domainMeta.description}
              </p>
            </div>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => handleLoadSample("genuine")}
                className="px-2.5 py-1.5 rounded-sm bg-light-surface-container-low dark:bg-dark-surface-container text-light-on-surface dark:text-dark-on-surface border border-light-outline-variant dark:border-dark-outline-variant text-xs font-medium hover:bg-light-surface-container dark:hover:bg-dark-surface-container-high"
              >
                Load Genuine Sample
              </button>
              <button
                type="button"
                onClick={() => handleLoadSample("risky")}
                className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-sm bg-light-surface-container-low dark:bg-dark-surface-container text-light-on-surface dark:text-dark-on-surface border border-light-outline-variant dark:border-dark-outline-variant text-xs font-medium hover:bg-light-surface-container dark:hover:bg-dark-surface-container-high"
              >
                <Zap className="w-3.5 h-3.5" />
                <span>Load Risky Sample</span>
              </button>
            </div>
          </header>

          <form onSubmit={handleSubmit} className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
            {domainMeta.fields.map((field) => {
              const val = formValues[field.name] ?? "";
              if (field.field_type === "boolean") {
                return (
                  <label
                    key={field.name}
                    className="flex items-center justify-between px-3 py-2 rounded-sm bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant cursor-pointer"
                  >
                    <span className="text-xs font-medium text-light-on-surface dark:text-dark-on-surface">
                      {field.label}
                    </span>
                    <input
                      type="checkbox"
                      checked={Boolean(val)}
                      onChange={(e) =>
                        setFormValues((prev) => ({ ...prev, [field.name]: e.target.checked }))
                      }
                      className="rounded accent-accent"
                    />
                  </label>
                );
              }

              return (
                <label
                  key={field.name}
                  className={`flex flex-col gap-1 ${field.sensitive ? "sm:col-span-2" : ""}`}
                >
                  <span className="text-xs font-medium text-light-on-surface dark:text-dark-on-surface">
                    {field.label}{" "}
                    {field.required && (
                      <span className="text-light-block dark:text-dark-block">*</span>
                    )}
                  </span>
                  {field.field_type === "select" ? (
                    <select
                      value={String(val)}
                      onChange={(e) =>
                        setFormValues((prev) => ({ ...prev, [field.name]: e.target.value }))
                      }
                      required={field.required}
                      className="w-full px-3 py-1.5 rounded-sm bg-light-surface-container-lowest dark:bg-dark-surface-container text-xs text-light-on-surface dark:text-dark-on-surface border border-light-outline-variant dark:border-dark-outline-variant focus:border-accent focus:outline-none"
                    >
                      {field.options.map((opt) => (
                        <option key={opt} value={opt}>
                          {opt}
                        </option>
                      ))}
                    </select>
                  ) : (
                    <input
                      type={
                        field.field_type === "number" || field.field_type === "integer"
                          ? "number"
                          : "text"
                      }
                      step={field.field_type === "number" ? "any" : field.field_type === "integer" ? "1" : undefined}
                      value={String(val)}
                      onChange={(e) =>
                        setFormValues((prev) => ({ ...prev, [field.name]: e.target.value }))
                      }
                      required={field.required}
                      className="w-full px-3 py-1.5 rounded-sm bg-light-surface-container-lowest dark:bg-dark-surface-container font-mono text-xs text-light-on-surface dark:text-dark-on-surface border border-light-outline-variant dark:border-dark-outline-variant focus:border-accent focus:outline-none"
                    />
                  )}
                  {field.description && (
                    <span className="text-[11px] text-light-on-surface-variant dark:text-dark-on-surface-variant">
                      {field.description}
                    </span>
                  )}
                </label>
              );
            })}

            <div className="sm:col-span-2 pt-3 border-t border-light-outline-variant dark:border-dark-outline-variant flex justify-end">
              <button
                type="submit"
                disabled={submitting}
                className="inline-flex items-center gap-2 px-4 py-2 rounded-sm bg-accent text-on-accent text-xs font-medium hover:opacity-90 disabled:opacity-50"
              >
                <ShieldCheck className="w-4 h-4" />
                <span>{submitting ? "Scoring Event..." : "Score Event"}</span>
              </button>
            </div>
          </form>
        </article>

        {/* Verdict Panel */}
        <article className="lg:col-span-5 p-4 rounded bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant flex flex-col gap-4">
          {!result ? (
            <div className="py-12 text-center flex flex-col items-center gap-2">
              <ShieldCheck className="w-6 h-6 text-light-on-surface-variant dark:text-dark-on-surface-variant" />
              <h3 className="text-sm font-semibold text-light-on-surface dark:text-dark-on-surface">
                Ready to Score Event
              </h3>
              <p className="text-xs text-light-on-surface-variant dark:text-dark-on-surface-variant max-w-xs">
                Submit the form to score through the unified ScoringService, compute strictly-prior
                velocity history, and inspect the top 3 SHAP or rule explanations.
              </p>
            </div>
          ) : (
            <>
              <header className="pb-3 border-b border-light-outline-variant dark:border-dark-outline-variant flex items-start justify-between gap-3">
                <div>
                  <div className="flex items-center gap-2">
                    <RiskBadge level={result.risk_level} />
                    <span className="font-mono text-xs text-light-on-surface-variant dark:text-dark-on-surface-variant">
                      EVT-{result.id}
                    </span>
                  </div>
                  <div className="mt-1.5 font-mono text-xs text-light-on-surface dark:text-dark-on-surface">
                    Masked Entity: {result.entity_masked}
                  </div>
                  {result.amount !== null && (
                    <div className="font-mono text-xs text-light-on-surface-variant dark:text-dark-on-surface-variant">
                      Amount: {formatCurrency(result.amount, result.currency ?? "USD")}
                    </div>
                  )}
                </div>

                <div className="text-right">
                  <div className="text-[11px] font-medium text-light-on-surface-variant dark:text-dark-on-surface-variant">
                    {isRulesOnly ? "Rule Score" : "Fraud Probability"}
                  </div>
                  <div className="font-mono text-2xl font-semibold tabular-nums">
                    {formatScoreValue(result.fraud_probability, result.fraud_domain).primary}
                  </div>
                  <div className="font-mono text-[11px] text-light-on-surface-variant dark:text-dark-on-surface-variant">
                    {result.model_version}
                  </div>
                </div>
              </header>

              {isRulesOnly && (
                <div className="px-3 py-2 rounded-xs bg-light-primary-container/60 dark:bg-dark-primary-container/50 border border-accent/30 text-xs">
                  <strong>Rule Score:</strong> Additive sum of triggered weights capped at 1.00 (solo VPN = 0.15, below Review 0.25).
                </div>
              )}

              <div className="flex flex-col gap-2">
                <h3 className="text-xs font-semibold uppercase tracking-wide text-light-on-surface-variant dark:text-dark-on-surface-variant">
                  Top {result.top_reasons_json.length} Reasons
                </h3>
                {result.top_reasons_json.map((r, i) => {
                  const isUp = r.direction === "increases_risk";
                  return (
                    <div
                      key={`${r.feature}-${i}`}
                      className="px-3 py-2 rounded-xs bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant flex items-center justify-between gap-2 text-xs"
                    >
                      <span className="font-mono truncate">{r.detail}</span>
                      <span
                        className={`font-mono text-[11px] shrink-0 ${
                          isUp
                            ? "text-light-block dark:text-dark-block"
                            : "text-light-legitimate dark:text-dark-legitimate"
                        }`}
                      >
                        {isUp ? "Raises Risk" : "Lowers Risk"}
                      </span>
                    </div>
                  );
                })}
              </div>

              <div className="flex flex-col gap-1.5">
                <h3 className="text-xs font-semibold uppercase tracking-wide text-light-on-surface-variant dark:text-dark-on-surface-variant">
                  Triggered Rules ({result.triggered_rules_json.length})
                </h3>
                {result.triggered_rules_json.length === 0 ? (
                  <p className="text-xs text-light-on-surface-variant dark:text-dark-on-surface-variant">
                    None triggered.
                  </p>
                ) : (
                  result.triggered_rules_json.map((rule) => (
                    <div
                      key={rule.rule_id}
                      className="px-3 py-1.5 rounded-xs bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant flex items-center justify-between gap-2 text-xs"
                    >
                      <span>{rule.label}</span>
                      <span className="font-mono text-light-review dark:text-dark-review tabular-nums">
                        +{rule.risk_boost.toFixed(2)}
                      </span>
                    </div>
                  ))
                )}
              </div>
            </>
          )}
        </article>
      </section>
    </div>
  );
}
