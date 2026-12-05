import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { App } from "@/app/App";
import { ThemeProvider } from "@/app/theme-provider";
import { apiClient } from "@/lib/api-client";
import { MOCK_INCIDENTS, mockIncidentDetail } from "@/lib/mock-data";

vi.mock("@/lib/api-client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api-client")>();
  return { ...actual, USE_MOCKS: false };
});
vi.mock("@/lib/auth-context", () => ({
  useAuth: () => ({ role: "platform_engineer", actorId: "platform-demo",
    token: "fixture-test-token", permissions: ["agent:control", "plan:write"],
    switching: false, error: null, switchRole: vi.fn() }),
}));

function open(path: string) {
  const client = new QueryClient({defaultOptions:{queries:{retry:false}}});
  render(<QueryClientProvider client={client}><ThemeProvider><MemoryRouter initialEntries={[path]}><App/></MemoryRouter></ThemeProvider></QueryClientProvider>);
}
beforeEach(()=>{
  vi.spyOn(apiClient,"getAgentControl").mockResolvedValue({version:5, default_autonomy_level:"L0", kill_switch_active:true});
});
afterEach(()=>{cleanup();vi.restoreAllMocks();});

test("connected shell preserves real kill status and Telegram test action",async()=>{
  vi.spyOn(apiClient,"getNotifications").mockResolvedValue([{id:"n1",kind:"incident_detected",state:"SENT",channel:"telegram",attempts:2,recipient_alias:"TEAM-LEDGER",event_id:"evt1",created_at:"2026-12-05T00:00:00Z"}]);
  const send=vi.spyOn(apiClient,"testNotification").mockResolvedValue({event_id:"evt2"});
  open("/notifications");
  expect(await screen.findByText("KILL SWITCH ACTIVE (L0)")).toBeInTheDocument();
  expect(await screen.findByText(/Recipient: TEAM-LEDGER/)).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button",{name:"Send Telegram TEST"}));
  await waitFor(()=>expect(send).toHaveBeenCalledTimes(1));
  expect(await screen.findByText(/Test request recorded/)).toBeInTheDocument();
});

test("connected scenario lab still calls replay API only after explicit confirmation",async()=>{
  vi.spyOn(apiClient,"getScenarios").mockResolvedValue({scenarios:["A"],quarantined:["Q","R"]});
  vi.spyOn(apiClient,"getRuns").mockResolvedValue([]);
  const replay=vi.spyOn(apiClient,"replayScenario").mockResolvedValue({run_id:"demo-verified",created:true,incident_ids:[],mode:"fixture",telemetry_replay:null,unknown_ids:[],evaluation_gap:"No eligible observations"});
  open("/scenario-lab");
  const submit=await screen.findByRole("button",{name:"Replay scenario"});
  expect(submit).toBeDisabled();
  fireEvent.change(screen.getByLabelText("Run identifier"),{target:{value:"demo-verified"}});
  fireEvent.click(screen.getByLabelText(/I confirm this is an isolated/));
  await waitFor(()=>expect(submit).toBeEnabled());
  fireEvent.click(submit);
  await waitFor(()=>expect(replay).toHaveBeenCalledWith(expect.objectContaining({run_id:"demo-verified",scenario:"A"})));
  expect(await screen.findByText(/Do not interpret no incident as healthy/)).toBeInTheDocument();
});

test("extensions route loads persisted evidence without exposing mutation buttons",async()=>{
  vi.spyOn(apiClient,"getIncidents").mockResolvedValue(MOCK_INCIDENTS);
  vi.spyOn(apiClient,"getExtensionEvidence").mockResolvedValue({
    twin_enabled:true,synthesis_enabled:false,checkpoints_enabled:true,advisory_only:true,truncated:false,withheld_reports:0,
    twin_reports:[],checkpoint_steps:[],progressive_candidates:[{revision_id:"r1",route:"a",target:"x"},{revision_id:"r2",route:"b",target:"y"}],
    offline_status:{configured:{federated:true},active_learning_model:false,automatic_anchor_worker:false,model_records:[],audit_batches:[],truncated:false},
  });
  open("/extensions");
  const select=await screen.findByRole("combobox",{name:"Extension incident"});
  fireEvent.change(select,{target:{value:MOCK_INCIDENTS[0].id}});
  expect(await screen.findByText("No active learning model")).toBeInTheDocument();
  expect(screen.queryByRole("button",{name:"Propose scoped progressive plan"})).not.toBeInTheDocument();
});

test("connected health preserves independently reported alerts and queue state",async()=>{
  vi.spyOn(apiClient,"getHealthLive").mockResolvedValue({status:"alive",instance_id:"api-1"});
  vi.spyOn(apiClient,"getHealthReady").mockResolvedValue({status:"ready",instance_id:"api-1",postgres:true,worker:true,worker_required:false});
  vi.spyOn(apiClient,"getPlatformHealth").mockResolvedValue({database:true,worker_alive:1,queue_depth:3,queue_age:7,prometheus_reachable:true,rules:[{name:"MuWorkerStall",state:"firing"}],recorded_alerts:[]});
  open("/health");
  expect(await screen.findByText("MuWorkerStall")).toBeInTheDocument();
  expect(screen.getByText("firing")).toBeInTheDocument();
  expect(screen.getByText("Queue depth")).toBeInTheDocument();
});

test("connected recovery links converge on the numbered incident workflow",async()=>{
  const detail=mockIncidentDetail("INC-001")!;
  detail.incident={...detail.incident,status:"ATTRIBUTING",decision_state:"UNCONFIRMED",autonomy_level:"L1"};
  detail.attribution=null;
  detail.actions=[];
  detail.plans=[];
  detail.approvals=[];
  detail.verifications=[];
  vi.spyOn(apiClient,"getIncident").mockResolvedValue(detail);
  vi.spyOn(apiClient,"getRevisions").mockResolvedValue({revisions:[],sources_searched:[]});
  vi.spyOn(apiClient,"getEvidence").mockResolvedValue([]);
  vi.spyOn(apiClient,"getServices").mockResolvedValue([]);
  vi.spyOn(apiClient,"getRuns").mockResolvedValue([]);
  vi.spyOn(apiClient,"getExtensionEvidence").mockResolvedValue({
    twin_enabled:false,synthesis_enabled:false,checkpoints_enabled:false,advisory_only:true,truncated:false,withheld_reports:0,
    twin_reports:[],checkpoint_steps:[],progressive_candidates:[],
    offline_status:{configured:{},active_learning_model:false,automatic_anchor_worker:false,model_records:[],audit_batches:[],truncated:false},
  });
  const execute=vi.spyOn(apiClient,"executeAction");
  open("/plans/INC-001");
  expect(await screen.findByText("Incident recovery workspace")).toBeInTheDocument();
  expect(screen.getByText("Find and confirm the root cause").closest("details")).toHaveAttribute("open");
  expect(screen.getByText("Propose recovery solution").closest("details")).not.toHaveAttribute("open");
  expect(screen.getByText("Test solution in Digital Twin")).toBeInTheDocument();
  expect(screen.getByText("Review and approve the exact action")).toBeInTheDocument();
  expect(screen.getByText("Execute the approved recovery")).toBeInTheDocument();
  expect(screen.getByText("Verify actual recovery")).toBeInTheDocument();
  expect(screen.getByText("Finish and close incident")).toBeInTheDocument();
  expect(screen.getByText("Incident audit history").closest("details")).not.toHaveAttribute("open");
  expect(screen.getByText("Propose scoped rollback")).toBeDisabled();
  expect(execute).not.toHaveBeenCalled();
});

test("failed incident refresh retains the confirmed root cause and blocks writes until recovery",async()=>{
  const detail=mockIncidentDetail("INC-001")!;
  detail.incident={...detail.incident,status:"ATTRIBUTED",decision_state:"CONFIRMED",autonomy_level:"L2"};
  detail.actions=[];
  detail.plans=[];
  const read=vi.spyOn(apiClient,"getIncident").mockResolvedValueOnce(detail).mockRejectedValueOnce(new TypeError("Failed to fetch")).mockResolvedValue(detail);
  open("/incidents/INC-001");
  expect(await screen.findByText("Incident recovery workspace")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button",{name:"Refresh incident"}));
  expect(await screen.findByText("Could not refresh incident. Your last recorded results are preserved.")).toBeInTheDocument();
  expect(screen.getByText("Recorded root cause")).toBeInTheDocument();
  expect(screen.getByText("Propose scoped rollback")).toBeDisabled();
  fireEvent.click(screen.getByRole("button",{name:"Refresh incident"}));
  await waitFor(()=>expect(screen.queryByText("Could not refresh incident. Your last recorded results are preserved.")).not.toBeInTheDocument());
  expect(screen.getByText("Propose scoped rollback")).toBeEnabled();
  expect(read).toHaveBeenCalledTimes(3);
});
