import type { DomainMetadata } from "../types/api";
import { MaturityBadge } from "./RiskBadge";

export function DomainTabs({
  domains,
  value,
  onChange,
  includeAll = true,
  className = "",
}: {
  domains: DomainMetadata[];
  value: string;
  onChange: (domainId: string) => void;
  includeAll?: boolean;
  className?: string;
}) {
  const tabs: Array<{ id: string; label: string; maturity?: DomainMetadata["maturity"] }> = [];
  if (includeAll) {
    tabs.push({ id: "all", label: "All Domains" });
  }
  for (const dom of domains) {
    tabs.push({ id: dom.domain_id, label: dom.display_name, maturity: dom.maturity });
  }

  return (
    <div
      className={`flex items-center gap-5 overflow-x-auto ${className}`}
      role="tablist"
      aria-label="Fraud domain filter"
    >
      {tabs.map((tab) => {
        const selected = value === tab.id;
        return (
          <button
            key={tab.id}
            type="button"
            role="tab"
            aria-selected={selected}
            onClick={() => onChange(tab.id)}
            className={`h-full py-3 inline-flex items-center gap-1.5 border-b-2 text-xs font-medium whitespace-nowrap transition-colors ${
              selected
                ? "border-accent text-light-on-surface dark:text-dark-on-surface"
                : "border-transparent text-light-on-surface-variant dark:text-dark-on-surface-variant hover:text-light-on-surface dark:hover:text-dark-on-surface"
            }`}
          >
            <span>{tab.label}</span>
            {tab.maturity && tab.maturity !== "production" && (
              <MaturityBadge maturity={tab.maturity} />
            )}
          </button>
        );
      })}
    </div>
  );
}
