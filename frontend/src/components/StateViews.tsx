import { AlertTriangle, Inbox, RefreshCw } from "lucide-react";

export function LoadingCards({ count = 4 }: { count?: number }) {
  return (
    <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
      {Array.from({ length: count }).map((_, idx) => (
        <div
          key={idx}
          className="h-24 p-4 rounded bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant animate-pulse flex flex-col justify-between"
        >
          <div className="h-3 w-24 rounded bg-light-surface-container dark:bg-dark-surface-container-high" />
          <div className="h-7 w-28 rounded bg-light-surface-container dark:bg-dark-surface-container-high" />
        </div>
      ))}
    </div>
  );
}

export function LoadingTableRows({ rows = 6, cols = 6 }: { rows?: number; cols?: number }) {
  return (
    <div className="w-full rounded bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant overflow-hidden">
      <div className="divide-y divide-light-outline-variant dark:divide-dark-outline-variant">
        {Array.from({ length: rows }).map((_, rIdx) => (
          <div key={rIdx} className="px-3 py-3 grid gap-3 animate-pulse" style={{ gridTemplateColumns: `repeat(${cols}, minmax(0, 1fr))` }}>
            {Array.from({ length: cols }).map((__, cIdx) => (
              <div key={cIdx} className="h-3.5 rounded bg-light-surface-container dark:bg-dark-surface-container-high" />
            ))}
          </div>
        ))}
      </div>
    </div>
  );
}

export function EmptyState({
  title,
  description,
  actionLabel,
  onAction,
}: {
  title: string;
  description: string;
  actionLabel?: string;
  onAction?: () => void;
}) {
  return (
    <div className="p-8 rounded bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant flex flex-col items-center justify-center text-center gap-2">
      <div className="w-9 h-9 rounded-sm bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant flex items-center justify-center text-light-on-surface-variant dark:text-dark-on-surface-variant">
        <Inbox className="w-4 h-4" />
      </div>
      <h3 className="text-sm font-semibold text-light-on-surface dark:text-dark-on-surface">{title}</h3>
      <p className="text-xs text-light-on-surface-variant dark:text-dark-on-surface-variant max-w-md">{description}</p>
      {actionLabel && onAction && (
        <button
          type="button"
          onClick={onAction}
          className="mt-2 px-3 py-1.5 rounded-sm bg-light-surface-container-low dark:bg-dark-surface-container text-light-on-surface dark:text-dark-on-surface border border-light-outline-variant dark:border-dark-outline-variant text-xs font-medium hover:bg-light-surface-container dark:hover:bg-dark-surface-container-high"
        >
          {actionLabel}
        </button>
      )}
    </div>
  );
}

export function ErrorBanner({
  message,
  onRetry,
}: {
  message: string;
  onRetry?: () => void;
}) {
  return (
    <div
      role="alert"
      className="px-4 py-3 rounded bg-light-block-container/60 dark:bg-dark-block-container/50 border border-light-block/40 dark:border-dark-block/40 flex flex-wrap items-center justify-between gap-3"
    >
      <div className="flex items-center gap-2 text-xs text-light-on-block-container dark:text-dark-on-block-container">
        <AlertTriangle className="w-4 h-4 shrink-0" />
        <span>{message}</span>
      </div>
      {onRetry && (
        <button
          type="button"
          onClick={onRetry}
          className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-xs bg-light-surface-container-lowest dark:bg-dark-surface-container text-light-on-surface dark:text-dark-on-surface border border-light-outline-variant dark:border-dark-outline-variant text-xs font-medium hover:opacity-90"
        >
          <RefreshCw className="w-3.5 h-3.5" />
          <span>Retry</span>
        </button>
      )}
    </div>
  );
}
