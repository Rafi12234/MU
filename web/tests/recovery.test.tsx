import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, test } from "vitest";
import { AppProviders } from "@/app/providers";
import { App } from "@/app/App";
import { canClose, exactApproval } from "@/features/recovery/RecoveryPage";
import { mockIncidentDetail } from "@/lib/mock-data";

afterEach(()=>{cleanup();window.history.replaceState({}, "", "/");});
test("mock recovery cannot propose or close", async ()=>{
  window.history.replaceState({}, "", "/plans/INC-001");
  render(<AppProviders><App/></AppProviders>);
  expect(await screen.findByText("Recovery ladder")).toBeInTheDocument();
  expect(screen.getByText("Propose scoped rollback")).toBeDisabled();
  fireEvent.click(screen.getByRole("link",{name:"Verification",exact:true}));
  fireEvent.click(await screen.findByRole("link",{name:"INC-001"}));
  expect(await screen.findByText("Close verified incident")).toBeDisabled();
});
test("approval must match digest revision and be unexpired",()=>{
  const action={id:"a",plan_id:"p",args_digest:"digest",args:{revision_id:"r"}};
  const approval={action_id:"a",plan_id:"p",args_digest:"digest",target_version:"r",decision:"approved",approver_role:"platform_engineer",expires_at:"2026-12-05T01:00:00Z",decided_at:"2026-12-05T00:00:00Z"};
  const now=Date.parse("2026-12-05T00:30:00Z");
  expect(exactApproval(action,[approval],now)).toBe(true);
  expect(exactApproval(action,[{...approval,args_digest:"wrong"}],now)).toBe(false);
  expect(exactApproval(action,[approval],Date.parse("2026-12-05T02:00:00Z"))).toBe(false);
  expect(exactApproval(action,[approval,{...approval,decision:"rejected",decided_at:"2026-12-05T00:10:00Z"}],now)).toBe(false);
});
test("closure requires newest exact action and both verified dimensions",()=>{
  const detail=mockIncidentDetail("INC-001")!;
  detail.incident={...detail.incident,status:"VERIFYING"};
  detail.actions=[{id:"a",execution_state:"EXECUTED",created_at:"2026-12-05T00:00:00Z"}];
  detail.verifications=[{id:"v",action_id:"a",verification_status:"VERIFIED",cause_removed:true,symptom_resolved:true,created_at:"2026-12-05T00:02:00Z"}];
  expect(canClose(detail)).toBe(true);
  detail.verifications[0]={...detail.verifications[0],symptom_resolved:false};
  expect(canClose(detail)).toBe(false);
});
