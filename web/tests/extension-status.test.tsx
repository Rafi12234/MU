import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, test } from "vitest";
import { ExtensionStatus } from "@/features/recovery/ExtensionStatus";

afterEach(cleanup);
test("offline flags and pending receipts do not imply activation or proof",()=>{
  render(<ExtensionStatus status={{
    configured:{rl:true,federation:false,blockchain_anchors:true},
    active_learning_model:false,automatic_anchor_worker:false,model_records:[],
    audit_batches:[{batch_id:"test",status:"PENDING",chain_id:17777,tx_hash:null,
      block_number:null,first_seq:1,last_seq:2,verification_status:null}],truncated:false,
  }}/>);
  expect(screen.getByText("rl: configured on")).toBeInTheDocument();
  expect(screen.getByText("No active learning model")).toBeInTheDocument();
  expect(screen.getByText("No automatic anchor worker")).toBeInTheDocument();
  expect(screen.getByText(/Audit sequence 1.*2: PENDING/)).toBeInTheDocument();
  expect(screen.getByText("Stored verification: not verified")).toBeInTheDocument();
  expect(screen.queryByText(/Recorded transaction:/)).not.toBeInTheDocument();
});
