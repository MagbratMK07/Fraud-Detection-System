import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { AppShell } from "./components/AppShell";
import { LoadingCards } from "./components/StateViews";
import { AuthProvider, useAuth } from "./context/AuthContext";
import { ThemeProvider } from "./context/ThemeContext";
import { AlertsQueuePage } from "./pages/AlertsQueuePage";
import { CheckTransactionPage } from "./pages/CheckTransactionPage";
import { CsvUploadPage } from "./pages/CsvUploadPage";
import { DashboardPage } from "./pages/DashboardPage";
import { HistoryPage } from "./pages/HistoryPage";
import { LiveMonitorPage } from "./pages/LiveMonitorPage";
import { LoginPage } from "./pages/LoginPage";
import { ModelPerformancePage } from "./pages/ModelPerformancePage";
import { SettingsPage } from "./pages/SettingsPage";

function ProtectedRoutes() {
  const { token, user, initializing } = useAuth();

  if (initializing) {
    return (
      <div className="min-h-screen p-8 bg-light-background dark:bg-dark-background">
        <LoadingCards count={4} />
      </div>
    );
  }

  if (!token || !user) {
    return <LoginPage />;
  }

  return (
    <Routes>
      <Route element={<AppShell />}>
        <Route path="/" element={<DashboardPage />} />
        <Route path="/live-monitor" element={<LiveMonitorPage />} />
        <Route path="/alerts" element={<AlertsQueuePage />} />
        <Route path="/check" element={<CheckTransactionPage />} />
        <Route path="/upload" element={<CsvUploadPage />} />
        <Route path="/history" element={<HistoryPage />} />
        <Route path="/models" element={<ModelPerformancePage />} />
        <Route path="/settings" element={<SettingsPage />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  );
}

export function App() {
  return (
    <ThemeProvider>
      <AuthProvider>
        <BrowserRouter>
          <ProtectedRoutes />
        </BrowserRouter>
      </AuthProvider>
    </ThemeProvider>
  );
}

export default App;
