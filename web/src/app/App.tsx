import { Route, Routes } from "react-router-dom";
import { OperationsOverview, ServiceMap } from "@/features/overview/OperationsOverview";
import { IncidentsPage } from "@/features/incidents/IncidentsPage";
import { RecoveryPage } from "@/features/recovery/RecoveryPage";
import { AgentControl, PlatformHealth, LearningAudit } from "@/features/operations/OperationsPages";
import { AppShell } from "./AppShell";
import { PlaceholderPage } from "@/features/overview/PlaceholderPage";

export function App() {
  return (
    <AppShell>
      <Routes>
        <Route path="/" element={<OperationsOverview />} />
        <Route path="/topology" element={<ServiceMap />} />
        <Route path="/incidents" element={<IncidentsPage />} />
        <Route path="/incidents/:id" element={<IncidentsPage />} />
        <Route path="/plans" element={<RecoveryPage />} />
        <Route path="/plans/:id" element={<RecoveryPage />} />
        <Route path="/agent" element={<AgentControl />} />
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
        <Route path="/health" element={<PlatformHealth />} />
        <Route path="/learning-audit" element={<LearningAudit />} />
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
