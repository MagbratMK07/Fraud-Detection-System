const API_BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined) ?? "";

export class ApiError extends Error {
  status: number;
  detail: unknown;

  constructor(status: number, message: string, detail?: unknown) {
    super(message);
    this.status = status;
    this.detail = detail;
  }
}

let unauthorizedHandler: ((reason?: string) => void) | null = null;

export function setUnauthorizedHandler(fn: ((reason?: string) => void) | null): void {
  unauthorizedHandler = fn;
}

function extractErrorMessage(body: unknown, status: number): string {
  if (!body || typeof body !== "object") {
    return `Request failed with HTTP ${status}`;
  }
  const obj = body as Record<string, unknown>;
  if (typeof obj.detail === "string") {
    return obj.detail;
  }
  if (obj.detail && typeof obj.detail === "object") {
    const det = obj.detail as Record<string, unknown>;
    if (typeof det.message === "string") {
      const missing = Array.isArray(det.missing_columns)
        ? ` (${det.missing_columns.join("; ")})`
        : "";
      return `${det.message}${missing}`;
    }
  }
  if (Array.isArray(obj.detail) && obj.detail.length > 0) {
    const first = obj.detail[0] as Record<string, unknown>;
    if (typeof first.msg === "string") {
      return first.msg;
    }
  }
  return `Request failed with HTTP ${status}`;
}

export async function apiFetch<T>(
  path: string,
  options: RequestInit & { token?: string | null; skipAuthRedirect?: boolean } = {}
): Promise<T> {
  const { token, skipAuthRedirect, headers, ...rest } = options;
  const mergedHeaders = new Headers(headers);
  if (token) {
    mergedHeaders.set("Authorization", `Bearer ${token}`);
  }
  if (!(rest.body instanceof FormData) && rest.body && !mergedHeaders.has("Content-Type")) {
    mergedHeaders.set("Content-Type", "application/json");
  }

  const response = await fetch(`${API_BASE}${path}`, {
    ...rest,
    headers: mergedHeaders,
  });

  const text = await response.text();
  let parsed: unknown = null;
  if (text) {
    try {
      parsed = JSON.parse(text);
    } catch {
      parsed = text;
    }
  }

  if (!response.ok) {
    const msg = extractErrorMessage(parsed, response.status);
    if (response.status === 401 && !skipAuthRedirect && unauthorizedHandler) {
      unauthorizedHandler(msg);
    }
    throw new ApiError(response.status, msg, parsed);
  }

  return parsed as T;
}

export async function downloadAuthenticatedCsv(
  path: string,
  filename: string,
  token: string | null
): Promise<void> {
  const headers = new Headers();
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  const response = await fetch(`${API_BASE}${path}`, { headers });
  if (!response.ok) {
    if (response.status === 401 && unauthorizedHandler) {
      unauthorizedHandler("Session expired. Please sign in again.");
    }
    throw new ApiError(response.status, `CSV download failed (HTTP ${response.status})`);
  }
  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}

export function formatCurrency(amount: number | null | undefined, currency = "USD"): string {
  if (amount === null || amount === undefined || Number.isNaN(amount)) {
    return "—";
  }
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: currency || "USD",
    maximumFractionDigits: 2,
  }).format(amount);
}

export function formatPercent(value: number | null | undefined, digits = 2): string {
  if (value === null || value === undefined || Number.isNaN(value)) {
    return "—";
  }
  return `${(value * 100).toFixed(digits)}%`;
}

export function formatScoreValue(
  score: number,
  domainId: string
): { primary: string; caption: string } {
  if (domainId === "account_takeover") {
    return {
      primary: score.toFixed(2),
      caption: "Rule Score",
    };
  }
  return {
    primary: `${(score * 100).toFixed(1)}%`,
    caption: `p=${score.toFixed(3)}`,
  };
}

export function formatUtcTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) return iso;
  return dt.toISOString().replace("T", " ").slice(0, 19);
}

export function domainDisplayName(domainId: string): string {
  switch (domainId) {
    case "card":
      return "Payment & Card";
    case "bank_transfer":
      return "Bank Transfer (Experimental)";
    case "account_takeover":
      return "Account Takeover (Rules)";
    default:
      return domainId;
  }
}
