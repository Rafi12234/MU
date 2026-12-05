import { useEffect } from "react";
import { Route, Routes, useLocation } from "react-router-dom";
import { DashboardPage } from "@/features/dashboard/DashboardPage";
import { GuidedFlowPage } from "@/features/flow/GuidedFlowPage";
import { OperationsOverview, ServiceMap } from "@/features/overview/OperationsOverview";
import { IncidentsPage } from "@/features/incidents/IncidentsPage";
import { RecoveryPage } from "@/features/recovery/RecoveryPage";
import { AgentControlPage, PlatformHealthPage } from "@/features/agent/AgentControlPage";
import { AppShell } from "./AppShell";
import { LearningAudit } from "@/features/operations/OperationsPages";
import { ScenarioLab, NotificationsPage, ExtensionsPage } from "@/features/scenario/ScenarioPages";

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
        <Route path="/" element={<GuidedFlowPage />} />
        <Route path="/flow" element={<GuidedFlowPage />} />
        <Route path="/overview" element={<OperationsOverview />} />
        <Route path="/dashboard" element={<DashboardPage />} />
        <Route path="/topology" element={<ServiceMap />} />
        <Route path="/incidents" element={<IncidentsPage />} />
        <Route path="/incidents/:id" element={<IncidentsPage />} />
        <Route path="/plans" element={<RecoveryPage />} />
        <Route path="/plans/:id" element={<RecoveryPage />} />
        <Route path="/agent" element={<AgentControlPage />} />
        <Route path="/verification" element={<RecoveryPage verification />} />
        <Route path="/verification/:id" element={<RecoveryPage verification />} />
        <Route path="/scenario-lab" element={<ScenarioLab />} />
        <Route path="/health" element={<PlatformHealthPage />} />
        <Route path="/learning-audit" element={<LearningAudit />} />
        <Route path="/notifications" element={<NotificationsPage />} />
        <Route path="/extensions" element={<ExtensionsPage />} />
      </Routes>
    </AppShell>
  );
}
