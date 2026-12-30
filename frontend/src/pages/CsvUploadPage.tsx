import { ChangeEvent, useEffect, useState } from "react";
import { Download, UploadCloud } from "lucide-react";
import { useOutletContext } from "react-router-dom";
import type { AppShellOutletContext } from "../components/AppShell";
import { DomainTabs } from "../components/DomainTabs";
import { RiskBadge } from "../components/RiskBadge";
import { EmptyState, ErrorBanner } from "../components/StateViews";
import { useAuth } from "../context/AuthContext";
import {
  apiFetch,
  downloadAuthenticatedCsv,
  formatScoreValue,
} from "../lib/api";
import type { UploadBatchResponse } from "../types/api";

const CANONICAL_OPTIONS: Record<string, string[]> = {
  card: [
    "cc_num",
    "trans_date_trans_time",
    "amt",
    "category",
    "channel",
    "merchant",
    "city",
    "state",
    "customer_age",
    "lat",
    "long",
    "merch_lat",
    "merch_long",
  ],
  bank_transfer: [
    "origin_account",
    "event_time",
    "step",
    "amount",
    "transfer_type",
    "oldbalance_org",
    "dest_account",
    "oldbalance_dest",
    "location",
  ],
  account_takeover: [
    "user_id",
    "timestamp",
    "country",
    "device_type",
    "operating_system",
    "browser",
    "login_success",
    "failed_attempts",
    "vpn_used",
    "new_device",
  ],
};

function parseCsvHeaderPreview(text: string): { headers: string[]; sampleRow: Record<string, string> } {
  const lines = text.split(/\r?\n/).filter((l) => l.trim().length > 0);
  if (lines.length === 0) return { headers: [], sampleRow: {} };
  const splitCsvLine = (line: string) =>
    line.split(",").map((cell) => cell.trim().replace(/^"|"$/g, ""));
  const headers = splitCsvLine(lines[0]);
  const sampleVals = lines.length > 1 ? splitCsvLine(lines[1]) : [];
  const sampleRow: Record<string, string> = {};
  headers.forEach((h, i) => {
    sampleRow[h] = sampleVals[i] ?? "";
  });
  return { headers, sampleRow };
}

export function CsvUploadPage() {
  const { token, domains, activeDomain } = useAuth();
  const { inspectEvent, refreshPendingAlerts } = useOutletContext<AppShellOutletContext>();

  const [selectedDomain, setSelectedDomain] = useState("card");
  const [file, setFile] = useState<File | null>(null);
  const [headers, setHeaders] = useState<string[]>([]);
  const [sampleRow, setSampleRow] = useState<Record<string, string>>({});
  const [mapping, setMapping] = useState<Record<string, string>>({});
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [batchResult, setBatchResult] = useState<UploadBatchResponse | null>(null);

  useEffect(() => {
    if (activeDomain !== "all") setSelectedDomain(activeDomain);
  }, [activeDomain]);

  const handleFileChange = async (e: ChangeEvent<HTMLInputElement>) => {
    const picked = e.target.files?.[0];
    if (!picked) return;
    setFile(picked);
    setBatchResult(null);
    setError(null);
    try {
      const sliceText = await picked.slice(0, 8192).text();
      const parsed = parseCsvHeaderPreview(sliceText);
      setHeaders(parsed.headers);
      setSampleRow(parsed.sampleRow);

      const canonicals = CANONICAL_OPTIONS[selectedDomain] ?? [];
      const autoMap: Record<string, string> = {};
      for (const col of parsed.headers) {
        if (canonicals.includes(col)) {
          autoMap[col] = col;
        }
      }
      setMapping(autoMap);
    } catch {
      setHeaders([]);
    }
  };

  const handleUpload = async () => {
    if (!token || !file) return;
    setUploading(true);
    setError(null);

    const activeMap: Record<string, string> = {};
    for (const [csvCol, canonical] of Object.entries(mapping)) {
      if (canonical && canonical !== csvCol) {
        activeMap[canonical] = csvCol;
      }
    }

    const form = new FormData();
    form.append("fraud_domain", selectedDomain);
    if (Object.keys(activeMap).length > 0) {
      form.append("column_mapping", JSON.stringify(activeMap));
    }
    form.append("file", file);

    try {
      const res = await apiFetch<UploadBatchResponse>("/api/v1/score/upload", {
        method: "POST",
        token,
        body: form,
      });
      setBatchResult(res);
      refreshPendingAlerts();
    } catch (err) {
      setError(err instanceof Error ? err.message : "CSV upload failed.");
    } finally {
      setUploading(false);
    }
  };

  const canonicalFields = CANONICAL_OPTIONS[selectedDomain] ?? [];

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-lg font-semibold tracking-tight text-light-on-surface dark:text-dark-on-surface">
          Batch CSV Upload &amp; Validation
        </h1>
        <span className="font-mono text-xs text-light-on-surface-variant dark:text-dark-on-surface-variant">
          Max 10,000 rows · 25 MB · UTF-8
        </span>
      </div>

      <div className="px-3 rounded bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant">
        <DomainTabs
          domains={domains}
          value={selectedDomain}
          onChange={(d) => {
            setSelectedDomain(d);
            setMapping({});
          }}
          includeAll={false}
        />
      </div>

      {error && <ErrorBanner message={error} />}

      <section className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-start">
        {/* Upload + Column Mapper */}
        <div className="lg:col-span-6 flex flex-col gap-4">
          <label className="p-6 rounded bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-dashed border-light-outline dark:border-dark-outline flex flex-col items-center justify-center text-center gap-2 cursor-pointer hover:border-accent">
            <UploadCloud className="w-7 h-7 text-accent" />
            <span className="text-sm font-medium text-light-on-surface dark:text-dark-on-surface">
              {file ? file.name : "Choose a CSV file to inspect headers and score"}
            </span>
            <span className="font-mono text-xs text-light-on-surface-variant dark:text-dark-on-surface-variant">
              {file
                ? `${(file.size / 1024).toFixed(1)} KB · ${headers.length} columns detected`
                : "Click to browse .csv file"}
            </span>
            <input type="file" accept=".csv,text/csv" onChange={handleFileChange} className="hidden" />
          </label>

          {headers.length > 0 && (
            <article className="p-4 rounded bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant flex flex-col gap-3">
              <div className="flex items-center justify-between">
                <h2 className="text-sm font-semibold text-light-on-surface dark:text-dark-on-surface">
                  Column Mapping (Optional Override)
                </h2>
                <button
                  type="button"
                  disabled={uploading || !file}
                  onClick={handleUpload}
                  className="px-3.5 py-1.5 rounded-sm bg-accent text-on-accent text-xs font-medium hover:opacity-90 disabled:opacity-50"
                >
                  {uploading ? "Scoring Batch..." : "Validate & Score CSV"}
                </button>
              </div>

              <div className="overflow-x-auto border border-light-outline-variant dark:border-dark-outline-variant rounded">
                <table className="w-full text-left border-collapse text-xs">
                  <thead className="bg-light-surface-container-low dark:bg-dark-surface-container border-b border-light-outline-variant dark:border-dark-outline-variant">
                    <tr>
                      <th className="px-3 py-1.5 font-medium">CSV Header</th>
                      <th className="px-3 py-1.5 font-medium">Map To Field</th>
                      <th className="px-3 py-1.5 font-medium">Row 1 Sample</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-light-outline-variant dark:divide-dark-outline-variant">
                    {headers.map((col) => (
                      <tr key={col}>
                        <td className="px-3 py-1.5 font-mono">{col}</td>
                        <td className="px-3 py-1.5">
                          <select
                            aria-label={`Map ${col}`}
                            value={mapping[col] ?? ""}
                            onChange={(e) =>
                              setMapping((prev) => ({ ...prev, [col]: e.target.value }))
                            }
                            className="w-full px-2 py-1 rounded-xs bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant font-mono text-[11px]"
                          >
                            <option value="">Keep original ({col})</option>
                            {canonicalFields.map((cf) => (
                              <option key={cf} value={cf}>
                                {cf}
                              </option>
                            ))}
                          </select>
                        </td>
                        <td className="px-3 py-1.5 font-mono text-light-on-surface-variant dark:text-dark-on-surface-variant truncate max-w-[140px]">
                          {sampleRow[col] || "—"}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </article>
          )}
        </div>

        {/* Batch Results & Row Errors */}
        <div className="lg:col-span-6 flex flex-col gap-4">
          {!batchResult ? (
            <EmptyState
              title="No batch scored yet"
              description="Select a CSV file, verify optional header mappings, and click Validate & Score CSV to see row validation errors, risk counts, and downloadable masked results."
            />
          ) : (
            <article className="p-4 rounded bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant flex flex-col gap-4">
              <header className="flex flex-wrap items-center justify-between gap-2 pb-3 border-b border-light-outline-variant dark:border-dark-outline-variant">
                <div>
                  <h2 className="text-sm font-semibold text-light-on-surface dark:text-dark-on-surface">
                    Batch #{batchResult.batch.id} Summary
                  </h2>
                  <p className="font-mono text-xs text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums">
                    {batchResult.batch.processed_rows} scored · {batchResult.batch.error_rows} row errors · avg score{" "}
                    {Number(batchResult.batch.summary_json.avg_fraud_probability ?? 0).toFixed(3)}
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() =>
                    downloadAuthenticatedCsv(
                      batchResult.download_url,
                      `fraudshield_batch_${batchResult.batch.id}.csv`,
                      token
                    )
                  }
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-sm bg-light-surface-container-low dark:bg-dark-surface-container text-light-on-surface dark:text-dark-on-surface border border-light-outline-variant dark:border-dark-outline-variant text-xs font-medium hover:bg-light-surface-container dark:hover:bg-dark-surface-container-high"
                >
                  <Download className="w-3.5 h-3.5" />
                  <span>Download Scored CSV</span>
                </button>
              </header>

              {/* Verdict Counts */}
              <div className="grid grid-cols-3 gap-2 text-xs">
                <div className="p-2.5 rounded-xs bg-light-legitimate-container/40 dark:bg-dark-legitimate-container/40 border border-light-legitimate/30 dark:border-dark-legitimate/30">
                  <div className="text-light-on-legitimate-container dark:text-dark-on-legitimate-container">Legitimate</div>
                  <div className="font-mono text-base font-semibold tabular-nums">
                    {batchResult.batch.summary_json.Legitimate ?? 0}
                  </div>
                </div>
                <div className="p-2.5 rounded-xs bg-light-review-container/40 dark:bg-dark-review-container/40 border border-light-review/30 dark:border-dark-review/30">
                  <div className="text-light-on-review-container dark:text-dark-on-review-container">Review</div>
                  <div className="font-mono text-base font-semibold tabular-nums">
                    {batchResult.batch.summary_json.Review ?? 0}
                  </div>
                </div>
                <div className="p-2.5 rounded-xs bg-light-block-container/40 dark:bg-dark-block-container/40 border border-light-block/30 dark:border-dark-block/30">
                  <div className="text-light-on-block-container dark:text-dark-on-block-container">Block</div>
                  <div className="font-mono text-base font-semibold tabular-nums">
                    {batchResult.batch.summary_json.Block ?? 0}
                  </div>
                </div>
              </div>

              {batchResult.batch.errors_json.length > 0 && (
                <div className="flex flex-col gap-1.5">
                  <h3 className="text-xs font-semibold text-light-block dark:text-dark-block">
                    Row Validation Errors ({batchResult.batch.errors_json.length})
                  </h3>
                  <div className="max-h-36 overflow-y-auto rounded border border-light-block/30 dark:border-dark-block/30 divide-y divide-light-outline-variant dark:divide-dark-outline-variant text-xs">
                    {batchResult.batch.errors_json.map((err) => (
                      <div key={err.row} className="px-2.5 py-1.5 flex gap-2">
                        <span className="font-mono text-light-block dark:text-dark-block shrink-0">
                          Row {err.row}:
                        </span>
                        <span className="text-light-on-surface-variant dark:text-dark-on-surface-variant">
                          {err.error}
                        </span>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {batchResult.events_preview.length > 0 && (
                <div className="overflow-x-auto border border-light-outline-variant dark:border-dark-outline-variant rounded">
                  <table className="w-full text-left border-collapse text-xs">
                    <thead className="bg-light-surface-container-low dark:bg-dark-surface-container border-b border-light-outline-variant dark:border-dark-outline-variant">
                      <tr>
                        <th className="px-2.5 py-1.5 font-medium">Masked Entity</th>
                        <th className="px-2.5 py-1.5 font-medium text-right">Score</th>
                        <th className="px-2.5 py-1.5 font-medium">Risk</th>
                        <th className="px-2.5 py-1.5 font-medium">Top Reason</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-light-outline-variant dark:divide-dark-outline-variant">
                      {batchResult.events_preview.map((evt) => (
                        <tr
                          key={evt.id}
                          onClick={() => inspectEvent(evt)}
                          className="cursor-pointer hover:bg-light-surface-container-low dark:hover:bg-dark-surface-container"
                        >
                          <td className="px-2.5 py-1.5 font-mono">{evt.entity_masked}</td>
                          <td className="px-2.5 py-1.5 font-mono text-right tabular-nums">
                            {formatScoreValue(evt.fraud_probability, evt.fraud_domain).primary}
                          </td>
                          <td className="px-2.5 py-1.5">
                            <RiskBadge level={evt.risk_level} />
                          </td>
                          <td className="px-2.5 py-1.5 truncate max-w-[180px] text-light-on-surface-variant dark:text-dark-on-surface-variant">
                            {evt.top_reasons_json?.[0]?.detail ?? "—"}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </article>
          )}
        </div>
      </section>
    </div>
  );
}
