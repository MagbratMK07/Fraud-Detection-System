import type { AnalystStatus, DomainMaturity, RiskLevel } from "../types/api";

export function RiskBadge({ level }: { level: RiskLevel }) {
  const styles: Record<RiskLevel, string> = {
    Legitimate:
      "bg-light-legitimate-container dark:bg-dark-legitimate-container text-light-on-legitimate-container dark:text-dark-on-legitimate-container border-light-legitimate/30 dark:border-dark-legitimate/30",
    Review:
      "bg-light-review-container dark:bg-dark-review-container text-light-on-review-container dark:text-dark-on-review-container border-light-review/30 dark:border-dark-review/30",
    Block:
      "bg-light-block-container dark:bg-dark-block-container text-light-on-block-container dark:text-dark-on-block-container border-light-block/30 dark:border-dark-block/30",
  };
  const dotStyles: Record<RiskLevel, string> = {
    Legitimate: "bg-light-legitimate dark:bg-dark-legitimate",
    Review: "bg-light-review dark:bg-dark-review",
    Block: "bg-light-block dark:bg-dark-block",
  };

  return (
    <span
      className={`inline-flex items-center gap-1.5 px-2 py-0.5 rounded-xs border font-label text-xs font-medium whitespace-nowrap ${styles[level]}`}
    >
      <span className={`w-1.5 h-1.5 rounded-full ${dotStyles[level]}`} />
      <span>{level}</span>
    </span>
  );
}

export function MaturityBadge({ maturity }: { maturity: DomainMaturity }) {
  const config: Record<DomainMaturity, { text: string; cls: string }> = {
    production: {
      text: "Production",
      cls: "bg-light-surface-container-low dark:bg-dark-surface-container text-light-on-surface dark:text-dark-on-surface border-light-outline-variant dark:border-dark-outline-variant",
    },
    experimental: {
      text: "Experimental",
      cls: "bg-light-review-container/70 dark:bg-dark-review-container/60 text-light-on-review-container dark:text-dark-on-review-container border-light-review/30 dark:border-dark-review/30",
    },
    rules_only: {
      text: "Rules Only",
      cls: "bg-light-primary-container dark:bg-dark-primary-container text-light-on-primary-container dark:text-dark-on-primary-container border-accent/30",
    },
    hidden: {
      text: "Hidden",
      cls: "bg-light-surface-container-low dark:bg-dark-surface-container text-light-on-surface-variant dark:text-dark-on-surface-variant border-light-outline-variant dark:border-dark-outline-variant",
    },
  };
  const item = config[maturity];
  return (
    <span
      className={`inline-flex items-center px-1.5 py-0.5 rounded-xs border font-mono text-[11px] font-medium whitespace-nowrap ${item.cls}`}
    >
      {item.text}
    </span>
  );
}

export function AnalystDecisionBadge({ status }: { status: AnalystStatus | string }) {
  if (status === "confirmed_fraud") {
    return (
      <span className="inline-flex items-center px-2 py-0.5 rounded-xs border border-light-block/30 dark:border-dark-block/30 bg-light-block-container/60 dark:bg-dark-block-container/50 text-light-on-block-container dark:text-dark-on-block-container font-label text-xs font-medium whitespace-nowrap">
        Confirmed Fraud
      </span>
    );
  }
  if (status === "marked_safe") {
    return (
      <span className="inline-flex items-center px-2 py-0.5 rounded-xs border border-light-legitimate/30 dark:border-dark-legitimate/30 bg-light-legitimate-container/60 dark:bg-dark-legitimate-container/50 text-light-on-legitimate-container dark:text-dark-on-legitimate-container font-label text-xs font-medium whitespace-nowrap">
        Marked Safe
      </span>
    );
  }
  return (
    <span className="inline-flex items-center px-2 py-0.5 rounded-xs border border-light-outline-variant dark:border-dark-outline-variant bg-light-surface-container-low dark:bg-dark-surface-container text-light-on-surface-variant dark:text-dark-on-surface-variant font-label text-xs font-medium whitespace-nowrap">
      Unreviewed
    </span>
  );
}
