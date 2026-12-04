import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

import type { OfflineStatus } from "@/lib/contracts";

export function ExtensionStatus({status}:{status:OfflineStatus}) {
  return <Card><CardHeader><CardTitle>Offline learning and integrity</CardTitle></CardHeader>
    <CardContent className="space-y-3 text-sm">
      <p>Configuration is not proof of activation or acceptance.</p>
      <div>{Object.entries(status.configured).map(([name,on])=>
        <p key={name}>{name.replaceAll("_"," ")}: {on?"configured on":"off"}</p>)}</div>
      <p>{status.active_learning_model?"Active model reported by backend":"No active learning model"}</p>
      <p>{status.automatic_anchor_worker?"Automatic worker reported by backend":"No automatic anchor worker"}</p>
      {status.model_records.length===0?<p>No persisted model records.</p>:
        status.model_records.map(m=><div key={m.family+":"+m.version} className="border rounded p-2">
          <b>{m.family} v{m.version} — {m.status}</b>
          <p className="text-xs break-all">Artifact digest: {m.sha256}</p>
        </div>)}
      {status.audit_batches.length===0?<p>No persisted anchor batch for this incident.</p>:
        status.audit_batches.map(b=><div key={b.batch_id} className="border rounded p-2">
          <b>Audit sequence {b.first_seq}–{b.last_seq}: {b.status}</b>
          <p>Stored verification: {b.verification_status??"not verified"}</p>
          {b.tx_hash&&<p className="text-xs break-all">Recorded transaction: {b.tx_hash}</p>}
          {b.block_number!==null&&<p>Chain {b.chain_id}, block {b.block_number}</p>}
        </div>)}
      {status.truncated&&<p>Limited to 100 records per section.</p>}
      <p>Stored receipts do not authorize recovery or establish correctness of a decision.</p>
    </CardContent></Card>;
}
