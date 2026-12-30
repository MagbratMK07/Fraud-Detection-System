import { FormEvent, useCallback, useEffect, useState } from "react";
import { Lock, Save, UserPlus } from "lucide-react";
import { ErrorBanner, LoadingTableRows } from "../components/StateViews";
import { useAuth } from "../context/AuthContext";
import { apiFetch, domainDisplayName, formatUtcTime } from "../lib/api";
import type { AuditLogEntry, DomainSetting, PaginatedAuditLogs, User } from "../types/api";

export function SettingsPage() {
  const { token, user, refreshDomains } = useAuth();
  const isAdmin = user?.role === "admin";

  const [settingsRows, setSettingsRows] = useState<DomainSetting[]>([]);
  const [users, setUsers] = useState<User[]>([]);
  const [auditLogs, setAuditLogs] = useState<AuditLogEntry[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [saveNotice, setSaveNotice] = useState<string | null>(null);

  const [newUsername, setNewUsername] = useState("");
  const [newEmail, setNewEmail] = useState("");
  const [newFullName, setNewFullName] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [newRole, setNewRole] = useState<"analyst" | "admin">("analyst");
  const [creatingUser, setCreatingUser] = useState(false);

  const loadAll = useCallback(async () => {
    if (!token) return;
    setLoading(true);
    setError(null);
    try {
      const thresh = await apiFetch<DomainSetting[]>("/api/v1/settings/thresholds", { token });
      setSettingsRows(thresh);
      if (isAdmin) {
        const [uRes, logsRes] = await Promise.all([
          apiFetch<User[]>("/api/v1/users", { token }),
          apiFetch<PaginatedAuditLogs>("/api/v1/audit-logs?limit=25", { token }),
        ]);
        setUsers(uRes);
        setAuditLogs(logsRes.items);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load settings.");
    } finally {
      setLoading(false);
    }
  }, [token, isAdmin]);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  const updateRowField = (
    domain: string,
    field: "review_threshold" | "block_threshold" | "rule_weight",
    value: number
  ) => {
    setSettingsRows((prev) =>
      prev.map((row) => (row.fraud_domain === domain ? { ...row, [field]: value } : row))
    );
  };

  const saveDomainThreshold = async (row: DomainSetting) => {
    if (!token || !isAdmin) return;
    setError(null);
    setSaveNotice(null);
    if (row.review_threshold >= row.block_threshold) {
      setError(`Invalid thresholds for ${row.fraud_domain}: Review must be less than Block.`);
      return;
    }
    try {
      const updated = await apiFetch<DomainSetting>(
        `/api/v1/settings/thresholds/${row.fraud_domain}`,
        {
          method: "PUT",
          token,
          body: JSON.stringify({
            review_threshold: row.review_threshold,
            block_threshold: row.block_threshold,
            rule_weight: row.rule_weight,
          }),
        }
      );
      setSettingsRows((prev) =>
        prev.map((item) => (item.fraud_domain === updated.fraud_domain ? updated : item))
      );
      setSaveNotice(`Saved thresholds for ${domainDisplayName(updated.fraud_domain)}.`);
      await refreshDomains();
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save thresholds.");
    }
  };

  const toggleUserActive = async (target: User) => {
    if (!token || !isAdmin) return;
    setError(null);
    try {
      await apiFetch<User>(`/api/v1/users/${target.id}`, {
        method: "PATCH",
        token,
        body: JSON.stringify({ is_active: !target.is_active }),
      });
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to update user.");
    }
  };

  const handleCreateUser = async (e: FormEvent) => {
    e.preventDefault();
    if (!token || !isAdmin) return;
    setCreatingUser(true);
    setError(null);
    setSaveNotice(null);
    try {
      await apiFetch<User>("/api/v1/auth/register", {
        method: "POST",
        token,
        body: JSON.stringify({
          username: newUsername.trim(),
          email: newEmail.trim(),
          full_name: newFullName.trim(),
          password: newPassword,
          role: newRole,
        }),
      });
      setNewUsername("");
      setNewEmail("");
      setNewFullName("");
      setNewPassword("");
      setSaveNotice("New user created and recorded in audit log.");
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create user.");
    } finally {
      setCreatingUser(false);
    }
  };

  return (
    <div className="flex flex-col gap-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2.5">
          <h1 className="text-lg font-semibold tracking-tight text-light-on-surface dark:text-dark-on-surface">
            Risk Thresholds &amp; Administration
          </h1>
          <span className="px-2 py-0.5 rounded-xs border border-accent/30 bg-light-primary-container dark:bg-dark-primary-container text-light-on-primary-container dark:text-dark-on-primary-container text-[11px] font-medium">
            {isAdmin ? "Admin Controls Active" : "Analyst Read-Only"}
          </span>
        </div>
        {saveNotice && (
          <span className="font-mono text-xs text-light-legitimate dark:text-dark-legitimate">
            {saveNotice}
          </span>
        )}
      </div>

      {!isAdmin && (
        <div className="px-4 py-3 rounded bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant flex items-center gap-2.5 text-xs text-light-on-surface-variant dark:text-dark-on-surface-variant">
          <Lock className="w-4 h-4 shrink-0" />
          <span>
            Signed in as <strong>analyst</strong>. Threshold configuration updates, user
            management, and audit logs require <strong>admin</strong> privileges enforced on the server.
          </span>
        </div>
      )}

      {error && <ErrorBanner message={error} onRetry={loadAll} />}

      {loading ? (
        <LoadingTableRows rows={4} cols={5} />
      ) : (
        <>
          {/* Risk Thresholds */}
          <article className="p-4 rounded bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant flex flex-col gap-3">
            <div>
              <h2 className="text-sm font-semibold">Per-Domain Risk Cutoffs &amp; Rule Weights</h2>
              <p className="text-xs text-light-on-surface-variant dark:text-dark-on-surface-variant">
                Validated Card defaults: Review 0.30 / Block 0.75 (rule_weight 0.00). Changes take effect immediately on live scoring.
              </p>
            </div>
            <div className="overflow-x-auto border border-light-outline-variant dark:border-dark-outline-variant rounded">
              <table className="w-full text-left border-collapse text-xs">
                <thead className="bg-light-surface-container-low dark:bg-dark-surface-container border-b border-light-outline-variant dark:border-dark-outline-variant">
                  <tr>
                    <th className="px-3 py-2 font-medium">Fraud Domain</th>
                    <th className="px-3 py-2 font-medium">Review Cutoff</th>
                    <th className="px-3 py-2 font-medium">Block Cutoff</th>
                    <th className="px-3 py-2 font-medium">Rule Weight</th>
                    <th className="px-3 py-2 font-medium">Active Version</th>
                    {isAdmin && <th className="px-3 py-2 font-medium text-right">Action</th>}
                  </tr>
                </thead>
                <tbody className="divide-y divide-light-outline-variant dark:divide-dark-outline-variant">
                  {settingsRows.map((row) => (
                    <tr key={row.fraud_domain}>
                      <td className="px-3 py-2 font-medium">{domainDisplayName(row.fraud_domain)}</td>
                      <td className="px-3 py-2">
                        <input
                          type="number"
                          step="0.05"
                          min="0.01"
                          max="0.98"
                          disabled={!isAdmin}
                          value={row.review_threshold}
                          onChange={(e) =>
                            updateRowField(row.fraud_domain, "review_threshold", Number(e.target.value))
                          }
                          className="w-20 px-2 py-1 rounded-xs bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant font-mono tabular-nums disabled:opacity-60"
                        />
                      </td>
                      <td className="px-3 py-2">
                        <input
                          type="number"
                          step="0.05"
                          min="0.02"
                          max="0.99"
                          disabled={!isAdmin}
                          value={row.block_threshold}
                          onChange={(e) =>
                            updateRowField(row.fraud_domain, "block_threshold", Number(e.target.value))
                          }
                          className="w-20 px-2 py-1 rounded-xs bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant font-mono tabular-nums disabled:opacity-60"
                        />
                      </td>
                      <td className="px-3 py-2">
                        <input
                          type="number"
                          step="0.05"
                          min="0"
                          max="1"
                          disabled={!isAdmin}
                          value={row.rule_weight}
                          onChange={(e) =>
                            updateRowField(row.fraud_domain, "rule_weight", Number(e.target.value))
                          }
                          className="w-20 px-2 py-1 rounded-xs bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant font-mono tabular-nums disabled:opacity-60"
                        />
                      </td>
                      <td className="px-3 py-2 font-mono text-light-on-surface-variant dark:text-dark-on-surface-variant">
                        {row.active_model_version || "—"}
                      </td>
                      {isAdmin && (
                        <td className="px-3 py-2 text-right">
                          <button
                            type="button"
                            onClick={() => saveDomainThreshold(row)}
                            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-xs bg-accent text-on-accent text-xs font-medium hover:opacity-90"
                          >
                            <Save className="w-3.5 h-3.5" />
                            <span>Save</span>
                          </button>
                        </td>
                      )}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </article>

          {isAdmin && (
            <section className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-start">
              {/* Users Table + Create User */}
              <article className="lg:col-span-6 p-4 rounded bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant flex flex-col gap-4">
                <h2 className="text-sm font-semibold">Operator Accounts ({users.length})</h2>
                <div className="overflow-x-auto border border-light-outline-variant dark:border-dark-outline-variant rounded">
                  <table className="w-full text-left border-collapse text-xs">
                    <thead className="bg-light-surface-container-low dark:bg-dark-surface-container border-b border-light-outline-variant dark:border-dark-outline-variant">
                      <tr>
                        <th className="px-2.5 py-1.5 font-medium">Username</th>
                        <th className="px-2.5 py-1.5 font-medium">Role</th>
                        <th className="px-2.5 py-1.5 font-medium">Status</th>
                        <th className="px-2.5 py-1.5 font-medium text-right">Toggle</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-light-outline-variant dark:divide-dark-outline-variant">
                      {users.map((u) => (
                        <tr key={u.id}>
                          <td className="px-2.5 py-1.5 font-mono">{u.username}</td>
                          <td className="px-2.5 py-1.5 font-mono">{u.role}</td>
                          <td className="px-2.5 py-1.5">
                            <span
                              className={
                                u.is_active
                                  ? "text-light-legitimate dark:text-dark-legitimate"
                                  : "text-light-block dark:text-dark-block"
                              }
                            >
                              {u.is_active ? "Active" : "Disabled"}
                            </span>
                          </td>
                          <td className="px-2.5 py-1.5 text-right">
                            <button
                              type="button"
                              disabled={u.id === user?.id}
                              onClick={() => toggleUserActive(u)}
                              className="px-2 py-0.5 rounded-xs border border-light-outline-variant dark:border-dark-outline-variant text-[11px] disabled:opacity-40"
                            >
                              {u.is_active ? "Disable" : "Enable"}
                            </button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>

                <form
                  onSubmit={handleCreateUser}
                  className="pt-3 border-t border-light-outline-variant dark:border-dark-outline-variant grid grid-cols-1 sm:grid-cols-2 gap-2.5 text-xs"
                >
                  <input
                    type="text"
                    required
                    placeholder="Username (min 3 chars)"
                    value={newUsername}
                    onChange={(e) => setNewUsername(e.target.value)}
                    className="px-2.5 py-1.5 rounded-xs bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant"
                  />
                  <input
                    type="email"
                    required
                    placeholder="Email address"
                    value={newEmail}
                    onChange={(e) => setNewEmail(e.target.value)}
                    className="px-2.5 py-1.5 rounded-xs bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant"
                  />
                  <input
                    type="text"
                    required
                    placeholder="Full name"
                    value={newFullName}
                    onChange={(e) => setNewFullName(e.target.value)}
                    className="px-2.5 py-1.5 rounded-xs bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant"
                  />
                  <input
                    type="password"
                    required
                    minLength={8}
                    placeholder="Password (min 8 chars)"
                    value={newPassword}
                    onChange={(e) => setNewPassword(e.target.value)}
                    className="px-2.5 py-1.5 rounded-xs bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant"
                  />
                  <select
                    value={newRole}
                    onChange={(e) => setNewRole(e.target.value as "analyst" | "admin")}
                    className="px-2.5 py-1.5 rounded-xs bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant"
                  >
                    <option value="analyst">Analyst</option>
                    <option value="admin">Admin</option>
                  </select>
                  <button
                    type="submit"
                    disabled={creatingUser}
                    className="inline-flex items-center justify-center gap-1.5 px-3 py-1.5 rounded-xs bg-accent text-on-accent font-medium hover:opacity-90 disabled:opacity-50"
                  >
                    <UserPlus className="w-3.5 h-3.5" />
                    <span>{creatingUser ? "Creating..." : "Create User"}</span>
                  </button>
                </form>
              </article>

              {/* Audit Logs */}
              <article className="lg:col-span-6 p-4 rounded bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant flex flex-col gap-3">
                <h2 className="text-sm font-semibold">Recent Security &amp; Decision Audit Trail</h2>
                <div className="max-h-96 overflow-y-auto border border-light-outline-variant dark:border-dark-outline-variant rounded">
                  <table className="w-full text-left border-collapse text-xs">
                    <thead className="bg-light-surface-container-low dark:bg-dark-surface-container border-b border-light-outline-variant dark:border-dark-outline-variant">
                      <tr>
                        <th className="px-2.5 py-1.5 font-medium">Time (UTC)</th>
                        <th className="px-2.5 py-1.5 font-medium">Actor</th>
                        <th className="px-2.5 py-1.5 font-medium">Action</th>
                        <th className="px-2.5 py-1.5 font-medium">Target</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-light-outline-variant dark:divide-dark-outline-variant">
                      {auditLogs.map((log) => (
                        <tr key={log.id}>
                          <td className="px-2.5 py-1.5 font-mono text-[11px] text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums">
                            {formatUtcTime(log.created_at)}
                          </td>
                          <td className="px-2.5 py-1.5 font-mono">{log.actor_username}</td>
                          <td className="px-2.5 py-1.5 font-mono">{log.action}</td>
                          <td className="px-2.5 py-1.5 font-mono text-light-on-surface-variant dark:text-dark-on-surface-variant">
                            {log.fraud_domain ? `${log.fraud_domain}:` : ""}
                            {log.target_id || "—"}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </article>
            </section>
          )}
        </>
      )}
    </div>
  );
}
