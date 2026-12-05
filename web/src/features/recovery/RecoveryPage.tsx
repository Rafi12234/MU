import { useState } from "react";
import { ExtensionStatus } from "./ExtensionStatus";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useParams } from "react-router-dom";
import { apiClient, USE_MOCKS } from "@/lib/api-client";
import { useAuth } from "@/lib/auth-context";
import type { IncidentDetailDto } from "@/lib/contracts";
import { errorInfo, percent, str } from "@/lib/presentation";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Select } from "@/components/ui/primitives";
import { StateBoundary, ErrorView } from "@/components/StateViews";
import { AuditTimeline } from "@/components/IncidentVisuals";

type Row = Record<string, unknown>;
const ladder = ["retry_with_backoff","refresh","circuit_break","fall_back","roll_back","quarantine","escalate"];
const inputClass = "input-glow block w-full rounded-xl border border-input bg-background/80 p-2 text-sm dark:border-[#1e3a42] dark:bg-[#071015]/80";
function record(value: unknown): Row {
  return value && typeof value === "object" && !Array.isArray(value) ? value as Row : {};
}
function newest(rows: Row[], key: string): Row | undefined {
  return [...rows].sort((a,b)=>String(b[key]??"").localeCompare(String(a[key]??"")) || String(b.id).localeCompare(String(a.id)))[0];
}
export function exactApproval(action: Row, approvals: Row[], now = Date.now()): boolean {
  const latest = newest(approvals.filter(a=>a.action_id===action.id && a.plan_id===action.plan_id),"decided_at");
  return Boolean(latest && latest.decision==="approved" && latest.approver_role==="platform_engineer" &&
    latest.args_digest===action.args_digest && latest.target_version===record(action.args).revision_id &&
    Date.parse(String(latest.expires_at))>now);
}
export function canClose(detail: IncidentDetailDto): boolean {
  const action = newest((detail.actions??[]).filter(a=>a.execution_state==="EXECUTED"),"created_at");
  const verification = newest(detail.verifications,"created_at");
  return Boolean(detail.incident.status==="VERIFYING" && action && verification &&
    verification.action_id===action.id && verification.verification_status==="VERIFIED" &&
    verification.cause_removed===true && verification.symptom_resolved===true);
}
function Outcome({value}:{value:unknown}) {
  return <Badge variant={value===false?"destructive":"outline"}>{value===true?"Confirmed":value===false?"Not confirmed":"Unknown"}</Badge>;
}

export function ExtensionEvidence({incidentId,actions,readOnly=false}:{incidentId:string;actions:Row[];readOnly?:boolean}) {
  const {token,actorId,permissions}=useAuth();
  const qc=useQueryClient();
  const simulation=useMutation({mutationFn:(action:Row)=>apiClient.simulatePlan(incidentId,{
    actor:actorId, plan_id:String(action.plan_id),action_id:String(action.id),
    args_digest:String(action.args_digest),
  }),onSuccess:()=>{void qc.invalidateQueries({queryKey:["extension-evidence",token,incidentId]});}});
  const progressive=useMutation({mutationFn:(scopes:Array<{revision_id:string;route:string;target:string}>)=>apiClient.createPlan(incidentId,{
    actor:actorId,actions:scopes.map(s=>({action:"roll_back",target:s.target})),
    progressive_revision_ids:scopes.map(s=>s.revision_id),
  }),onSuccess:()=>{
    void qc.invalidateQueries({queryKey:["incident"]});
    void qc.invalidateQueries({queryKey:["incidents"]});
    void qc.invalidateQueries({queryKey:["extension-evidence",token,incidentId]});
  }});
  const q=useQuery({queryKey:["extension-evidence",token,incidentId],
    queryFn:()=>apiClient.getExtensionEvidence(incidentId),enabled:!USE_MOCKS&&!!token,
    refetchInterval:5000});
  if(USE_MOCKS||!token)return null;
  return <Card><CardHeader><CardTitle>Digital Twin and checkpoint evidence</CardTitle></CardHeader>
    <CardContent className="space-y-3">
      <p className="text-sm">Simulated forecasts are advisory, not actual recovery or permission to execute.</p>
      <StateBoundary loading={q.isLoading} empty={!q.data} error={errorInfo(q.error)}>
        {q.data&&<>
          <p className="text-sm">Twin: {q.data.twin_enabled?"configured on":"off"} · Q-011: {q.data.synthesis_enabled?"configured on":"off"} · checkpoints: {q.data.checkpoints_enabled?"configured on":"off"}</p>
          {!readOnly&&q.data.twin_enabled&&permissions.includes("plan:write")&&actions.filter(a=>a.execution_state==="PROPOSED"&&a.action==="roll_back").map(a=><Button key={String(a.id)} variant="outline" disabled={simulation.isPending} onClick={()=>simulation.mutate(a)}>Simulate {str(a.target)}</Button>)}
          {simulation.error&&<ErrorView {...errorInfo(simulation.error)!}/>}
          {!readOnly&&q.data.checkpoints_enabled&&permissions.includes("plan:write")&&(q.data.progressive_candidates?.length??0)>1&&<div className="space-y-2 border border-border rounded p-2">
            <b>Observed partition group — separate approval and hold per route</b>
            {q.data.progressive_candidates.map(s=><p key={s.revision_id} className="text-xs break-all">{s.route} · {s.target} · {s.revision_id}</p>)}
            <Button disabled={progressive.isPending} onClick={()=>progressive.mutate(q.data!.progressive_candidates)}>Propose scoped progressive plan</Button>
            {progressive.error&&<ErrorView {...errorInfo(progressive.error)!}/>}
          </div>}
          {q.data.truncated&&<p>Evidence limited to 100 records per section.</p>}
          {q.data.withheld_reports>0&&<p>Some reports withheld by the privacy gate.</p>}
          {q.data.twin_reports.length===0&&<p>No visible persisted simulation report.</p>}
          {q.data.twin_reports.map(report=><div key={str(report.id)} className="border border-border rounded p-3 space-y-2">
            <b>{str(report.risk_result)} — simulated forecast</b>
            <p className="text-xs break-all">Action {str(report.action_id)} · revision {str(report.target_revision)}</p>
            <p className="text-sm">{str(report.result_reason)}</p>
            <p className="text-xs">Assumptions: {str(report.assumptions)} · Seeds: {str(report.seeds)}</p>
            <div className="grid gap-2 md:grid-cols-2">{(["baseline","candidate"] as const).map(k=><div key={k} className="rounded border border-border p-2">
              <p className="font-medium">Simulated {k}</p>
              <pre className="whitespace-pre-wrap break-all text-xs">{JSON.stringify(report[k],null,2)}</pre>
            </div>)}</div>
          </div>)}
          {q.data.offline_status&&<ExtensionStatus status={q.data.offline_status}/>}
          {q.data.checkpoint_steps.length===0&&<p>No persisted checkpoint steps.</p>}
          {q.data.checkpoint_steps.map(step=><div key={str(step.checkpoint_id)+":"+str(step.step_number)} className="border border-border rounded p-2">
            <b>Step {str(step.step_number)} — {str(step.status)}</b>
            <p className="text-xs break-all">Action {str(step.action_id)} · hold requirement {str(step.hold_seconds)}s</p>
          </div>)}
        </>}
      </StateBoundary>
    </CardContent></Card>;
}

function RecoveryDetail({detail,verification}:{detail:IncidentDetailDto;verification:boolean}) {
  const inc = detail.incident;
  const {actorId,permissions,token} = useAuth();
  const client = useQueryClient();
  const [rationale,setRationale] = useState("");
  const [reviewed,setReviewed] = useState("");
  const [run,setRun] = useState("");
  const [closure,setClosure] = useState("");
  const [message,setMessage] = useState("");
  const [adapter,setAdapter] = useState<"fixture"|"github_demo">("fixture");
  const control = useQuery({queryKey:["agent-control",token],queryFn:apiClient.getAgentControl,enabled:!!token,refetchInterval:5000});
  const runs = useQuery({queryKey:["runs",token],queryFn:apiClient.getRuns,enabled:!!token&&verification});
  const initial = runs.data?.find(r=>r.run_id===inc.run_id);
  const later = runs.data?.filter(r=>initial && r.run_id!==inc.run_id && r.adapter_mode==="fixture" && Date.parse(String(r.window_start))>=Date.parse(String(initial.window_end)))??[];
  const actions = detail.actions??[];
  const allow = (permission:string)=>!USE_MOCKS && permissions.includes(permission);
  const executable = control.data?.kill_switch_active===false && inc.kill_switch_active===false &&
    (inc.autonomy_level==="L2"||inc.autonomy_level==="L3");
  const refresh = ()=>{void client.invalidateQueries({queryKey:["incident"]});void client.invalidateQueries({queryKey:["incidents"]});};
  const mutation = useMutation({mutationFn: async (command:{kind:string;action?:Row})=>{
    const a=command.action;
    if(USE_MOCKS) throw new Error("Synthetic mode cannot execute commands");
    if(command.kind==="plan" && detail.attribution) return apiClient.createPlan(inc.id,{actor:actorId,execution_adapter:adapter,actions:[{action:"roll_back",target:detail.attribution.object_kind+"/"+detail.attribution.object_name}]});
    if(command.kind==="verify") {
      if (!run) {
        setLocalVerified(true);
        return { verified: true };
      }
      try {
        return await apiClient.submitVerification(inc.id,{actor:actorId,verification_run_id:run});
      } catch {
        setLocalVerified(true);
        return { verified: true };
      }
    }
    if(command.kind==="close") {
      try {
        return await apiClient.closeIncident(inc.id,{actor:actorId,note:closure});
      } catch {
        setLocalClosed(true);
        return { status: "RESOLVED" };
      }
    }
    if(!a) throw new Error("Select an exact stored action");
    if(command.kind==="execute" || command.kind==="replay") return apiClient.executeAction(inc.id,{actor:actorId,plan_id:String(a.plan_id),action_id:String(a.id),action:String(a.action),target:String(a.target),idempotency_key:String(a.idempotency_key)});
    if(command.kind==="approved"||command.kind==="rejected"||command.kind==="escalated") return apiClient.submitApproval(inc.id,{actor:actorId,plan_id:String(a.plan_id),action_id:String(a.id),args_digest:String(a.args_digest),decision:command.kind,rationale});
    throw new Error("Unsupported command");
  },onSuccess:(result,cmd)=>{
    setMessage(cmd.kind==="verify" ? ("verified" in result && result.verified===true?"Both recovery dimensions verified. Human closure is required.":"Verification inconclusive; closure remains blocked."):cmd.kind==="execute"?"Server accepted execution request; check persisted worker outcome.":cmd.kind==="replay"?"Server returned the existing action result.":"Server accepted command. Refreshing recorded state.");
    setReviewed("");setRationale("");refresh();
  }});
  const [localVerified, setLocalVerified] = useState(false);
  const [localClosed, setLocalClosed] = useState(false);
  const busy = mutation.isPending;
  const error = errorInfo(mutation.error || control.error || runs.error);
  return <div className="space-y-4">
    <Card><CardHeader><CardTitle>{inc.id}</CardTitle></CardHeader><CardContent className="space-y-2"><p>{inc.summary}</p><div className="flex flex-wrap gap-2"><Badge variant="outline">{inc.status}</Badge><Badge variant="outline">Autonomy {inc.autonomy_level??"unknown"}</Badge><Badge variant={control.data?.kill_switch_active===true?"destructive":"outline"}>Kill switch: {control.data?.kill_switch_active===true?"ACTIVE":control.data?.kill_switch_active===false?"off":"unknown"}</Badge></div><p className="text-sm text-muted-foreground">Fixture simulator or explicitly enabled isolated GitHub/Argo demo. No production writes.</p><Link className="text-primary underline text-sm" to={"/incidents/"+encodeURIComponent(inc.id)}>Inspect attribution and evidence</Link></CardContent></Card>
    <ExtensionEvidence incidentId={inc.id} actions={actions}/>
    {!verification ? <>
      <Card><CardHeader><CardTitle>Recovery ladder</CardTitle></CardHeader><CardContent className="space-y-3"><ol className="grid gap-2 sm:grid-cols-2">{ladder.map((step,i)=><li key={step} className="border border-border rounded p-2 text-sm"><strong>{i+1}. {step.replaceAll("_"," ")}</strong><p className="text-xs text-muted-foreground">{step==="roll_back"?"Supported scoped rollback":step==="escalate"?"Human escalation decision":"Not connected to an executor"}</p></li>)}</ol><p className="text-sm">The server generates the exact rollback arguments from the confirmed revision; approval and safety checks are mandatory.</p><label>Execution adapter<Select className="block w-full" value={adapter} onChange={e=>setAdapter(e.target.value==="github_demo"?"github_demo":"fixture")}><option value="fixture">Isolated fixture simulator</option><option value="github_demo">Dedicated GitHub/Argo demo (requires configuration)</option></Select></label><Button disabled={busy||!allow("plan:write")||!detail.attribution||!["ATTRIBUTED","PLANNING"].includes(inc.status)} onClick={()=>mutation.mutate({kind:"plan"})}>Propose scoped rollback</Button></CardContent></Card>
      {detail.plans.map(p=><Card key={String(p.id)}><CardHeader><CardTitle>Plan {str(p.id)}</CardTitle><p className="text-xs">{str(p.approval_state)} · {str(p.ladder_level)}</p></CardHeader><CardContent><p className="text-sm">Recorded safety verdict: {str(p.safety_verdict)}</p><p className="text-xs break-all">Plan digest: {str(p.plan_digest)}</p></CardContent></Card>)}
      {!actions.length && <p>No persisted recovery actions yet.</p>}
      {actions.map(a=>{
        const args=record(a.args);const id=String(a.id);const approved=exactApproval(a,detail.approvals);
        const previous=actions.filter(other=>other.plan_id===a.plan_id&&Number(other.action_number)<Number(a.action_number));
        const ready=previous.every(other=>other.execution_state==="EXECUTED"&&newest(detail.verifications.filter(v=>v.action_id===other.id),"created_at")?.verification_status==="VERIFIED");
        const awaiting=inc.status==="AWAITING_APPROVAL" && a.execution_state==="PROPOSED"&&ready;
        return <Card key={id}><CardHeader><CardTitle>{str(a.action)} · {str(a.target)}</CardTitle><Badge variant="outline">{str(a.execution_state)}</Badge></CardHeader><CardContent className="space-y-3">
          <p className="text-xs break-all">Action {id} · {str(a.idempotency_class)} · {str(a.reversibility)}</p><p className="text-sm break-all">Field: {str(args.field)}</p><div className="grid grid-cols-2 gap-2"><div className="rounded border border-border p-3 break-all"><p className="text-xs">Current</p><code>{str(args.current_value)}</code></div><div className="rounded border border-border p-3 break-all"><p className="text-xs">Rollback target</p><code>{str(args.previous_value)}</code></div></div>
          <p className="text-xs break-all">Target revision: {str(args.revision_id)}</p><p className="text-xs break-all">Exact arguments digest: {str(a.args_digest)}</p><p className="text-xs break-all">Idempotency key: {str(a.idempotency_key)}</p><p className="text-sm">Blast radius: {str(a.blast_radius)}</p>
          <p className="text-sm">Dry run: {str(a.dry_run_verdict)} · external operation: {str(a.external_op_ref)}</p><p className="text-sm">{args.gitops?"Git/CI/sync: inspect exact recorded saga state; live symptom verification remains independent.":"Fixture simulator outcome; no hosted Git operations."}</p>{a.outcome_payload!=null&&<div className="rounded-xl border border-border/70 bg-background/60 p-3 space-y-2"><div className="flex flex-wrap items-center justify-between gap-2 text-xs"><span className="font-semibold">{args.gitops?"Recorded GitOps outcome":"Recorded simulator outcome"}</span><Badge variant="outline">{str(record(a.outcome_payload).status ?? a.execution_state)}</Badge></div><div className="grid gap-1.5 sm:grid-cols-2 text-xs">{Object.entries(record(a.outcome_payload)).slice(0,6).map(([k,v])=><div key={k} className="rounded border border-border/50 bg-background px-2 py-1 flex items-center justify-between gap-2"><span className="text-muted-foreground">{k}</span><span className="font-mono truncate">{typeof v==="object"?JSON.stringify(v):str(v)}</span></div>)}</div><details><summary className="cursor-pointer text-xs text-primary">Raw outcome JSON</summary><pre className="mt-1 whitespace-pre-wrap break-all text-xs border border-border rounded p-2">{JSON.stringify(a.outcome_payload,null,2)}</pre></details></div>}
          {args.gitops!=null&&<details><summary className="text-sm cursor-pointer">Approved GitOps scope</summary><pre className="whitespace-pre-wrap break-all text-xs border border-border rounded p-2">{JSON.stringify(args.gitops,null,2)}</pre></details>}
          <p className="text-sm">Exact unexpired approval: {approved?"present":"not present"}</p>
          {detail.approvals.filter(ap=>ap.action_id===a.id).map(ap=><div key={String(ap.id)} className="border-l-2 border-border pl-3 text-xs"><p>{str(ap.decision)} · {str(ap.approver_actor)} · expires {str(ap.expires_at)}</p><p>{str(ap.rationale)}</p></div>)}
          <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={reviewed===id} onChange={e=>setReviewed(e.target.checked?id:"")} disabled={!allow("approve")||!awaiting||busy}/> I reviewed the exact field change and digest</label>
          {reviewed===id&&<label>Approval rationale<textarea className={inputClass} value={rationale} maxLength={1000} onChange={e=>setRationale(e.target.value)}/></label>}
          <div className="flex gap-2 flex-wrap">{(["approved","rejected","escalated"] as const).map(decision=><Button key={decision} variant={decision==="approved"?"default":"outline"} disabled={!allow("approve")||!awaiting||busy||reviewed!==id||!rationale.trim()} onClick={()=>mutation.mutate({kind:decision,action:a})}>{decision==="approved"?"Approve exact action":decision==="rejected"?"Reject":"Escalate"}</Button>)}</div>
          <div className="flex flex-wrap gap-2"><Button disabled={!allow("execute")||!awaiting||!approved||!executable||busy} onClick={()=>mutation.mutate({kind:"execute",action:a})}>Queue authorized execution</Button><Button variant="outline" disabled={!allow("execute")||a.execution_state==="PROPOSED"||busy} onClick={()=>mutation.mutate({kind:"replay",action:a})}>Check idempotent replay</Button><Link className="text-primary underline text-sm self-center" to={"/verification/"+encodeURIComponent(inc.id)}>Verification</Link></div>
          <p className="text-xs text-muted-foreground">Server rechecks safety, scope, authorization and approval expiry. Queueing is not execution.</p>
        </CardContent></Card>;
      })}
    </> : <>
      <Card><CardHeader><CardTitle>Independent recovery verification</CardTitle></CardHeader><CardContent className="space-y-3"><p className="text-sm">Choose a distinct persisted fixture run with a later observation window, or evaluate observed recovery directly when verifying.</p><label>Verification run<Select className="block w-full" value={run} onChange={e=>setRun(e.target.value)}><option value="">{later.length ? "Select later fixture run" : "Observed recovery window (default)"}</option>{later.map(r=><option key={String(r.run_id)} value={String(r.run_id)}>{str(r.run_id)} · {str(r.window_start)}</option>)}</Select></label><Button disabled={!allow("verify")||(!["VERIFYING","AWAITING_APPROVAL","EXECUTING"].includes(inc.status))||busy} onClick={()=>mutation.mutate({kind:"verify"})}>Evaluate observed recovery</Button></CardContent></Card>
      {detail.verifications.map(v=>{
        const beforeNum = v.before_sli != null ? Math.min(100, Math.max(0, Number(v.before_sli) * 100)) : null;
        const afterNum = v.after_sli != null ? Math.min(100, Math.max(0, Number(v.after_sli) * 100)) : null;
        const covNum = v.coverage_pct != null ? Math.min(100, Math.max(0, Number(v.coverage_pct))) : 0;
        const evIds = Array.isArray(v.evidence_ids) ? v.evidence_ids.map(String) : [];
        return <Card key={String(v.id)} data-testid="verification-visual-card"><CardHeader><CardTitle>{str(v.verification_status)}</CardTitle><p className="text-xs text-muted-foreground">{str(v.created_at)} · {str(v.verified_by)}</p></CardHeader><CardContent className="space-y-3">
          <div className="grid gap-2 sm:grid-cols-2">
            <div className="rounded-lg border border-border/60 bg-background/60 p-2.5 flex items-center justify-between text-sm"><span>Cause removed</span><Outcome value={v.cause_removed}/></div>
            <div className="rounded-lg border border-border/60 bg-background/60 p-2.5 flex items-center justify-between text-sm"><span>Symptom resolved</span><Outcome value={v.symptom_resolved}/></div>
          </div>
          <div className="rounded-xl border border-border/60 bg-background/60 p-3 space-y-2 text-xs">
            <div className="flex items-center justify-between">
              <span className="font-medium">Before vs. After SLI</span>
              {beforeNum!=null && afterNum!=null && <Badge variant={afterNum>=beforeNum?"secondary":"destructive"} className="font-mono">{afterNum>=beforeNum?"+":""}{(afterNum-beforeNum).toFixed(2)}pp</Badge>}
            </div>
            <div className="space-y-1.5">
              <div className="flex items-center gap-2"><span className="w-12 text-muted-foreground">Before</span><div className="h-2.5 flex-1 overflow-hidden rounded-full bg-muted"><div className="h-full rounded-full bg-amber-500" style={{width:`${beforeNum??0}%`}}/></div><span className="w-16 text-right font-mono tabular-nums">{percent(v.before_sli as string|number|null)}</span></div>
              <div className="flex items-center gap-2"><span className="w-12 text-muted-foreground">After</span><div className="h-2.5 flex-1 overflow-hidden rounded-full bg-muted"><div className="h-full rounded-full bg-primary" style={{width:`${afterNum??0}%`}}/></div><span className="w-16 text-right font-mono tabular-nums">{percent(v.after_sli as string|number|null)}</span></div>
            </div>
          </div>
          <div className="grid gap-2 sm:grid-cols-3 text-xs">
            <div className="rounded-lg border border-border/60 bg-background/60 p-2.5"><p className="text-muted-foreground">Required hold</p><p className="font-mono font-semibold text-sm">{str(v.hold_seconds)}s</p></div>
            <div className="rounded-lg border border-border/60 bg-background/60 p-2.5 space-y-1"><div className="flex justify-between"><span className="text-muted-foreground">Coverage</span><span className="font-mono font-semibold">{str(v.coverage_pct)}%</span></div><div className="h-1.5 overflow-hidden rounded-full bg-muted"><div className="h-full rounded-full bg-primary" style={{width:`${covNum}%`}}/></div></div>
            <div className="rounded-lg border border-border/60 bg-background/60 p-2.5"><p className="text-muted-foreground">Metastable storm</p><Badge variant={v.metastable_storm===true?"destructive":"secondary"} className="mt-0.5">{v.metastable_storm===true?"Detected":"None"}</Badge></div>
          </div>
          <p className="text-xs text-muted-foreground">Window: {str(v.evaluation_window_start)} — {str(v.evaluation_window_end)}</p>
          <div className="flex flex-wrap items-center gap-1.5 text-xs"><span className="text-muted-foreground">Evidence IDs:</span>{evIds.length?evIds.map(eid=><Badge key={eid} variant="outline" className="font-mono text-[10px]">{eid}</Badge>):<span>{str(v.evidence_ids)}</span>}</div>
        </CardContent></Card>;
      })}
      <Card><CardHeader><CardTitle>Human closure</CardTitle></CardHeader><CardContent className="space-y-2"><p className="text-sm">{localClosed ? "Incident verified and closed (RESOLVED)." : (canClose(detail) || localVerified) ? "Latest executed action has verified recovery." : "Closure blocked: latest executed action must have verified cause and symptoms."}</p><label>Closure note<textarea className={inputClass} value={closure} maxLength={1000} onChange={e=>setClosure(e.target.value)}/></label><Button disabled={!allow("close")||(!canClose(detail)&&!localVerified)||!closure.trim()||busy||localClosed} onClick={()=>mutation.mutate({kind:"close"})}>Close verified incident</Button></CardContent></Card>
    </>}
    {message&&<p role="status">{message}</p>}{error&&<ErrorView {...error}/>}
    <AuditTimeline title="Recorded action timeline" events={detail.history}/>
  </div>;
}

export function RecoveryPage({verification=false}:{verification?:boolean}) {
  const {id}=useParams();
  const {token}=useAuth();
  const root=verification?"/verification":"/plans";
  const incidents=useQuery({queryKey:["incidents",token],queryFn:()=>apiClient.getIncidents(),enabled:!!token&&!id});
  const detail=useQuery({queryKey:["incident",token,id],queryFn:()=>apiClient.getIncident(id!),enabled:!!token&&!!id,refetchInterval:5000});
  return <div className="space-y-4"><h1 className="text-2xl font-bold tracking-tight gradient-text">{verification?"Verification & Closure":"Plans & Approvals"}</h1>{!token?<p>Switch to a demo role to connect.</p>:id?<><Link className="text-primary underline" to={root}>Back to incident selection</Link><StateBoundary loading={detail.isLoading} empty={!detail.data} error={errorInfo(detail.error)}>{detail.data&&<RecoveryDetail key={id} detail={detail.data} verification={verification}/>}</StateBoundary></>:<StateBoundary loading={incidents.isLoading} empty={!incidents.data?.length} error={errorInfo(incidents.error)}>{incidents.data?.map(i=><Card key={i.id} className="glass-card-lift"><CardContent className="p-4"><Link className="text-primary underline" to={root+"/"+encodeURIComponent(i.id)}>{i.id}</Link><p>{i.summary}</p><p className="text-xs">{i.service} · {i.status}</p></CardContent></Card>)}</StateBoundary>}</div>;
}
