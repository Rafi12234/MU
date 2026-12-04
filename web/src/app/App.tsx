import { useEffect } from "react";
import { Route, Routes, useLocation } from "react-router-dom";
import { DashboardPage } from "@/features/dashboard/DashboardPage";
import { OperationsOverview, ServiceMap } from "@/features/overview/OperationsOverview";
import { IncidentsPage } from "@/features/incidents/IncidentsPage";
import { RecoveryPage } from "@/features/recovery/RecoveryPage";
import { AppShell } from "./AppShell";
import { PlaceholderPage } from "@/features/overview/PlaceholderPage";

export function App() {
  const location = useLocation();

  useEffect(() => {
    if (!navigator.userAgent.includes("jsdom")) {
      window.scrollTo?.({ top: 0, left: 0, behavior: "auto" });
    }
  }, [location.pathname]);

  return (
    <AppShell>
      <Routes>
        <Route path="/" element={<OperationsOverview />} />
        <Route path="/dashboard" element={<DashboardPage />} />
        <Route path="/topology" element={<ServiceMap />} />
        <Route path="/incidents" element={<IncidentsPage />} />
        <Route path="/incidents/:id" element={<IncidentsPage />} />
        <Route path="/plans" element={<RecoveryPage />} />
        <Route path="/plans/:id" element={<RecoveryPage />} />
        <Route
          path="/agent"
          element={
            <PlaceholderPage
              title="Agent Control"
              description="L0-L3 autonomy controls, kill switch, and step-by-step trajectory replay."
            />
          }
        />
        <Route path="/verification" element={<RecoveryPage verification />} />
        <Route path="/verification/:id" element={<RecoveryPage verification />} />
        <Route
          path="/scenario-lab"
          element={
            <PlaceholderPage
              title="Scenario Lab"
              description="Replay Scenarios A-R and advanced variants."
            />
          }
        />
        <Route
          path="/health"
          element={
            <PlaceholderPage
              title="Platform Health"
              description="Self-observability SLO, dead-man's switch, and 3 mandatory alerts."
            />
          }
        />
        <Route
          path="/learning-audit"
          element={
            <PlaceholderPage
              title="Learning & Audit"
              description="Calibration metrics, operator corrections, PIR, and JSONL audit export."
            />
          }
        />
        <Route
          path="/notifications"
          element={
            <PlaceholderPage
              title="Notifications"
              description="In-app transactional outbox notifications and P2 Telegram test trigger."
            />
          }
        />
        <Route
          path="/extensions"
          element={
            <PlaceholderPage
              title="Extensions (E01-E05)"
              description="Digital Twin, Checkpoints, RL, Federated Learning, and Besu QBFT."
            />
          }
        />
      </Routes>
    </AppShell>
  );
}
