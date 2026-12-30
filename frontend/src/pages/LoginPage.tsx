import { FormEvent, useState } from "react";
import { ArrowRight, Eye, EyeOff, Info, Lock, Moon, Shield, Sun } from "lucide-react";
import { useAuth } from "../context/AuthContext";
import { useTheme } from "../context/ThemeContext";
import { ApiError } from "../lib/api";

export function LoginPage() {
  const { login, sessionNotice, clearSessionNotice } = useAuth();
  const { theme, toggleTheme } = useTheme();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    clearSessionNotice();
    if (!username.trim() || !password) {
      setError("Enter both username and password.");
      return;
    }
    setSubmitting(true);
    setError(null);
    try {
      await login(username.trim(), password);
    } catch (err) {
      if (err instanceof ApiError && err.status === 429) {
        setError(err.message);
      } else if (err instanceof ApiError && err.status === 401) {
        setError("Invalid username or password.");
      } else {
        setError(err instanceof Error ? err.message : "Unable to connect to authentication server.");
      }
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen flex flex-col justify-between p-6 bg-light-background dark:bg-dark-background text-light-on-background dark:text-dark-on-background">
      {/* Top Bar */}
      <header className="flex items-center justify-between gap-4">
        <div className="flex items-center gap-2.5">
          <div className="w-8 h-8 rounded-sm bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant flex items-center justify-center">
            <Shield className="w-4 h-4 text-accent" />
          </div>
          <div className="flex items-baseline gap-2">
            <span className="text-[15px] font-semibold tracking-tight text-light-on-surface dark:text-dark-on-surface">
              FraudShield
            </span>
            <span className="text-xs text-light-on-surface-variant dark:text-dark-on-surface-variant">
              Risk Operations Console
            </span>
          </div>
        </div>

        <div className="flex items-center gap-2.5">
          <span
            role="status"
            className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-xs bg-light-surface-container-low dark:bg-dark-surface-container text-light-on-surface-variant dark:text-dark-on-surface-variant border border-light-outline-variant dark:border-dark-outline-variant text-xs font-medium"
          >
            <span className="w-1.5 h-1.5 rounded-full bg-light-review dark:bg-dark-review" />
            <span>Simulated Data</span>
          </span>
          <button
            type="button"
            onClick={toggleTheme}
            aria-label="Toggle dark and light theme"
            className="inline-flex items-center justify-center w-9 h-9 rounded-sm bg-light-surface-container-lowest dark:bg-dark-surface-container text-light-on-surface-variant dark:text-dark-on-surface-variant border border-light-outline-variant dark:border-dark-outline-variant hover:text-light-on-surface dark:hover:text-dark-on-surface"
          >
            {theme === "dark" ? <Sun className="w-4 h-4" /> : <Moon className="w-4 h-4" />}
          </button>
        </div>
      </header>

      {/* Sign In Card */}
      <main className="flex-1 flex items-center justify-center py-8">
        <article className="w-full max-w-md p-7 rounded-lg bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant shadow-sm flex flex-col gap-5">
          <header className="flex flex-col gap-1">
            <h1 className="text-xl font-semibold tracking-tight text-light-on-surface dark:text-dark-on-surface">
              Sign in to FraudShield
            </h1>
            <p className="text-xs text-light-on-surface-variant dark:text-dark-on-surface-variant">
              Internal multi-domain fraud screening and analyst triage console.
            </p>
          </header>

          {sessionNotice && !error && (
            <div
              role="status"
              className="px-3 py-2 rounded-xs bg-light-review-container/60 dark:bg-dark-review-container/50 border border-light-review/30 dark:border-dark-review/30 text-xs text-light-on-review-container dark:text-dark-on-review-container"
            >
              {sessionNotice}
            </div>
          )}

          {error && (
            <div
              role="alert"
              className="px-3 py-2 rounded-xs bg-light-block-container/60 dark:bg-dark-block-container/50 border border-light-block/40 dark:border-dark-block/40 text-xs text-light-on-block-container dark:text-dark-on-block-container"
            >
              {error}
            </div>
          )}

          <form onSubmit={handleSubmit} className="flex flex-col gap-4">
            <label className="flex flex-col gap-1.5">
              <span className="text-xs font-medium text-light-on-surface dark:text-dark-on-surface">
                Username
              </span>
              <input
                type="text"
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                placeholder="Enter username"
                autoComplete="username"
                required
                className="w-full px-3 py-2 rounded-sm bg-light-surface-container-lowest dark:bg-dark-surface-container text-sm text-light-on-surface dark:text-dark-on-surface border border-light-outline-variant dark:border-dark-outline-variant placeholder:text-light-on-surface-variant dark:placeholder:text-dark-on-surface-variant focus:border-accent focus:outline-none"
              />
            </label>

            <label className="flex flex-col gap-1.5">
              <span className="text-xs font-medium text-light-on-surface dark:text-dark-on-surface">
                Password
              </span>
              <div className="relative flex items-center">
                <Lock className="w-4 h-4 text-light-on-surface-variant dark:text-dark-on-surface-variant absolute left-3 pointer-events-none" />
                <input
                  type={showPassword ? "text" : "password"}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="Enter password"
                  autoComplete="current-password"
                  required
                  className="w-full pl-9 pr-10 py-2 rounded-sm bg-light-surface-container-lowest dark:bg-dark-surface-container text-sm text-light-on-surface dark:text-dark-on-surface border border-light-outline-variant dark:border-dark-outline-variant placeholder:text-light-on-surface-variant dark:placeholder:text-dark-on-surface-variant focus:border-accent focus:outline-none"
                />
                <button
                  type="button"
                  onClick={() => setShowPassword((s) => !s)}
                  aria-label={showPassword ? "Hide password" : "Show password"}
                  className="absolute right-2.5 text-light-on-surface-variant dark:text-dark-on-surface-variant hover:text-light-on-surface dark:hover:text-dark-on-surface"
                >
                  {showPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                </button>
              </div>
            </label>

            <button
              type="submit"
              disabled={submitting}
              className="w-full inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-sm bg-accent text-on-accent text-xs font-medium hover:opacity-90 disabled:opacity-60"
            >
              <span>{submitting ? "Signing in..." : "Sign in to Console"}</span>
              <ArrowRight className="w-4 h-4" />
            </button>
          </form>

          <footer className="pt-4 border-t border-light-outline-variant dark:border-dark-outline-variant flex items-start gap-2">
            <Info className="w-4 h-4 text-light-on-surface-variant dark:text-dark-on-surface-variant shrink-0 mt-0.5" />
            <p className="text-xs text-light-on-surface-variant dark:text-dark-on-surface-variant">
              <strong className="font-medium text-light-on-surface dark:text-dark-on-surface">
                Running on Simulated Data:
              </strong>{" "}
              All card transactions, transfers, login anomalies, and scores use local synthetic evaluation datasets.
            </p>
          </footer>
        </article>
      </main>

      <footer className="text-center text-xs text-light-on-surface-variant dark:text-dark-on-surface-variant">
        FraudShield Prototype · Role-Based Access &amp; Audit Logging Enabled
      </footer>
    </div>
  );
}
