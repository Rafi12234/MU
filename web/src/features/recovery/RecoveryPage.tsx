import { useState } from "react";
import { ExtensionStatus } from "./ExtensionStatus";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, Navigate, useParams } from "react-router-dom";
import { WorkflowStep, TechnicalDetails } from "@/components/WorkflowStep";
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
function SafetySummary({verdict}:{verdict:unknown}) {
  const raw=record(verdict).preflight;
  const checks=(Array.isArray(raw)?raw:[]).flatMap(item=>{
    const entries=record(item).decisions;
    return Array.isArray(entries)?entries.map(record):[];
  });
  if(!checks.length)return <p className="text-sm text-muted-foreground">No detailed preflight decisions recorded.</p>;
  const passed=checks.filter(check=>check.passed===true).length;
  return <div className="space-y-2 rounded-lg border border-border p-3">
    <p className="font-medium text-sm">Safety preflight: {passed} of {checks.length} checks passed</p>
    {checks.filter(check=>check.passed!==true).map((check,index)=><p key={index} className="text-sm text-amber-500">{str(check.guard_name).replaceAll("_"," ")} — {check.code==="APPROVAL_REQUIRED"?"Exact human approval is required.":str(check.message??check.detail??check.code)}</p>)}
    <p className="text-xs text-muted-foreground">Preflight is not execution authorization. Safety is checked again at dispatch.</p>
  </div>;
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

export function ExtensionEvidence({incidentId,actions,readOnly=false,guided=false}:{incidentId:string;actions:Row[];readOnly?:boolean;guided?:boolean}) {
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
    queryFn:()=>apiClient.getExtensionEvidence(incidentId),enabled:!USE_MOCKS&&!!token&&(!guided||actions.length>0),
    refetchInterval:15000});
  if(USE_MOCKS||!token||(guided&&!actions.length))return null;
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
          {q.data.offline_status&&(guided?<TechnicalDetails title="Offline learning and integrity"><ExtensionStatus status={q.data.offline_status}/></TechnicalDetails>:<ExtensionStatus status={q.data.offline_status}/>)}
          {q.data.checkpoint_steps.length===0&&<p>No persisted checkpoint steps.</p>}
          {q.data.checkpoint_steps.map(step=><div key={str(step.checkpoint_id)+":"+str(step.step_number)} className="border border-border rounded p-2">
            <b>Step {str(step.step_number)} — {str(step.status)}</b>
            <p className="text-xs break-all">Action {str(step.action_id)} · hold requirement {str(step.hold_seconds)}s</p>
          </div>)}
        </>}
      </StateBoundary>
    </CardContent></Card>;
}

export function RecoveryDetail({detail,verification,guided=false}:{detail:IncidentDetailDto;verification:boolean;guided?:boolean}) {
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
  const runs = useQuery({queryKey:["runs",token],queryFn:apiClient.getRuns,enabled:!!token&&(verification||(guided&&["VERIFYING","RESOLVED"].includes(inc.status)))});
  const initial = runs.data?.find(r=>r.run_id===inc.run_id);
  const later = runs.data?.filter(r=>initial && r.run_id!==inc.run_id && r.adapter_mode==="fixture" && Date.parse(String(r.window_start))>=Date.parse(String(initial.window_end)))??[];
  const actions = detail.actions??[];
  const extension = useQuery({queryKey:["extension-evidence",token,inc.id],queryFn:()=>apiClient.getExtensionEvidence(inc.id),enabled:guided&&!USE_MOCKS&&!!token&&(detail.actions?.length??0)>0,refetchInterval:15000});
  const [skippedAction,setSkippedAction] = useState("");
  const [policyReason,setPolicyReason] = useState("");
  const currentAction = actions.find(a=>a.execution_state==="PROPOSED");
  const selectedAction = currentAction ?? newest(actions,"created_at");
  const skipTwin = !!currentAction && skippedAction===String(currentAction.id);
  const reportPresent = !!selectedAction && !!extension.data?.twin_reports.some(report=>report.action_id===selectedAction.id);
  const attributed = !!detail.attribution && inc.decision_state==="CONFIRMED";
  const hasApproval = !!currentAction && exactApproval(currentAction,detail.approvals);
  const simulationPending = !!currentAction && !reportPresent && !skipTwin && !hasApproval;
  const planning = attributed && ["ATTRIBUTED","PLANNING"].includes(inc.status);
  const awaitingApproval = inc.status==="AWAITING_APPROVAL";
  const executing = inc.status==="EXECUTING";
  const verifying = inc.status==="VERIFYING";
  const resolved = inc.status==="RESOLVED";
  const policy = useMutation({mutationFn:()=>{if(!control.data||control.data.kill_switch_active!==false||!policyReason.trim())throw new Error("Current policy and reason required; use Agent Control for an active kill switch.");return apiClient.setAgentControl({actor:actorId,version:Number(control.data.version),default_autonomy_level:"L2",kill_switch_active:false,reason:policyReason.trim()});},onSuccess:()=>{void client.invalidateQueries({queryKey:["agent-control"]});setPolicyReason("");}});
  const allow = (permission:string)=>!USE_MOCKS && permissions.includes(permission);
  const executable = !control.isError && control.data?.kill_switch_active===false && inc.kill_switch_active===false &&
    (inc.autonomy_level==="L2"||inc.autonomy_level==="L3");
  const refresh = ()=>{void client.invalidateQueries({queryKey:["incident"]});void client.invalidateQueries({queryKey:["incidents"]});};
  const mutation = useMutation({mutationFn: async (command:{kind:string;action?:Row})=>{
    const a=command.action;
    if(USE_MOCKS) throw new Error("Synthetic mode cannot execute commands");
    if(command.kind==="plan" && detail.attribution) return apiClient.createPlan(inc.id,{actor:actorId,execution_adapter:adapter,actions:[{action:"roll_back",target:detail.attribution.object_kind+"/"+detail.attribution.object_name}]});
    if(command.kind==="verify") return apiClient.submitVerification(inc.id,{actor:actorId,verification_run_id:run});
    if(command.kind==="close") return apiClient.closeIncident(inc.id,{actor:actorId,note:closure});
    if(!a) throw new Error("Select an exact stored action");
    if(command.kind==="execute" || command.kind==="replay") return apiClient.executeAction(inc.id,{actor:actorId,plan_id:String(a.plan_id),action_id:String(a.id),action:String(a.action),target:String(a.target),idempotency_key:String(a.idempotency_key)});
    if(command.kind==="approved"||command.kind==="rejected"||command.kind==="escalated") return apiClient.submitApproval(inc.id,{actor:actorId,plan_id:String(a.plan_id),action_id:String(a.id),args_digest:String(a.args_digest),decision:command.kind,rationale});
    throw new Error("Unsupported command");
  },onSuccess:(result,cmd)=>{
    setMessage(cmd.kind==="verify" ? ("verified" in result && result.verified===true?"Both recovery dimensions verified. Human closure is required.":"Verification inconclusive; closure remains blocked."):cmd.kind==="execute"?"Server accepted execution request; check persisted worker outcome.":cmd.kind==="replay"?"Server returned the existing action result.":"Server accepted command. Refreshing recorded state.");
    setReviewed("");setRationale("");refresh();
  }});
  const busy = mutation.isPending;
  const error = errorInfo(mutation.error || control.error || runs.error);
  return <div className="space-y-4">
    {!guided&&<Card><CardHeader><CardTitle>{inc.id}</CardTitle></CardHeader><CardContent className="space-y-2"><p>{inc.summary}</p><div className="flex flex-wrap gap-2"><Badge variant="outline">{inc.status}</Badge><Badge variant="outline">Autonomy {inc.autonomy_level??"unknown"}</Badge><Badge variant={control.data?.kill_switch_active===true?"destructive":"outline"}>Kill switch: {control.data?.kill_switch_active===true?"ACTIVE":control.data?.kill_switch_active===false?"off":"unknown"}</Badge></div><p className="text-sm text-muted-foreground">Fixture simulator or explicitly enabled isolated GitHub/Argo demo. No production writes.</p><Link className="text-primary underline text-sm" to={"/incidents/"+encodeURIComponent(inc.id)}>Inspect attribution and evidence</Link></CardContent></Card>}
    {!guided&&<ExtensionEvidence incidentId={inc.id} actions={actions}/>}
    {(!verification||guided) && <>
      <WorkflowStep number={3} title="Propose recovery solution" active={!guided||planning} done={actions.length>0&&!planning} summary={actions.length?"Recorded recovery action exists":attributed?"Choose the isolated execution adapter":"Waiting for confirmed root cause"}>
      <Card><CardHeader><CardTitle>Recovery ladder</CardTitle></CardHeader><CardContent className="space-y-3"><TechnicalDetails title="Recovery ladder and supported actions"><ol className="grid gap-2 sm:grid-cols-2">{ladder.map((step,i)=><li key={step} className="border border-border rounded p-2 text-sm"><strong>{i+1}. {step.replaceAll("_"," ")}</strong><p className="text-xs text-muted-foreground">{step==="roll_back"?"Supported scoped rollback":step==="escalate"?"Human escalation decision":"Not connected to an executor"}</p></li>)}</ol></TechnicalDetails><p className="text-sm">The server generates the exact rollback arguments from the confirmed revision; approval and safety checks are mandatory.</p><label>Execution adapter<Select className="block w-full" value={adapter} onChange={e=>setAdapter(e.target.value==="github_demo"?"github_demo":"fixture")}><option value="fixture">Isolated fixture simulator</option><option value="github_demo">Dedicated GitHub/Argo demo (requires configuration)</option></Select></label><Button disabled={busy||!allow("plan:write")||!detail.attribution||!["ATTRIBUTED","PLANNING"].includes(inc.status)} onClick={()=>mutation.mutate({kind:"plan"})}>Propose scoped rollback</Button></CardContent></Card>
      {detail.plans.map(p=><Card key={String(p.id)}><CardHeader><CardTitle>Plan {str(p.id)}</CardTitle><p className="text-xs">{str(p.approval_state)} · {str(p.ladder_level)}</p></CardHeader><CardContent><SafetySummary verdict={p.safety_verdict}/><TechnicalDetails title="Safety decisions and plan digest"><pre className="whitespace-pre-wrap break-all text-xs">{JSON.stringify(p.safety_verdict,null,2)}</pre><p className="text-xs break-all">Plan digest: {str(p.plan_digest)}</p></TechnicalDetails></CardContent></Card>)}
      {!actions.length && <p className="text-sm text-muted-foreground">No persisted recovery actions yet.</p>}
      </WorkflowStep>
      {guided&&<WorkflowStep number={4} title="Test solution in Digital Twin" active={awaitingApproval&&simulationPending} done={reportPresent} summary={reportPresent?"Simulation report recorded (forecast only)":skipTwin?"Simulation skipped by operator":extension.data?.twin_enabled===false?"Digital Twin disabled in configuration":"Simulate the exact proposed action before approval"}>
        <ExtensionEvidence incidentId={inc.id} actions={actions} guided/>
        {currentAction&&!reportPresent&&extension.data?.twin_enabled===false&&<><p className="text-sm">Twin is optional and is currently disabled. Enable it in deployment configuration to test the solution, or explicitly continue without a simulation.</p><Button variant="outline" onClick={()=>setSkippedAction(String(currentAction.id))}>Continue without simulation</Button></>}
      </WorkflowStep>}
      <WorkflowStep number={5} title="Review and approve the exact action" active={!guided||(awaitingApproval&&!simulationPending&&!hasApproval)} done={hasApproval||executing||verifying||resolved} summary={hasApproval?"Valid exact approval recorded":awaitingApproval?"Review the exact field change and approval reason":"Waiting for recovery plan"}>
      {actions.map(a=>{
        const args=record(a.args);const id=String(a.id);const approved=exactApproval(a,detail.approvals);
        const previous=actions.filter(other=>other.plan_id===a.plan_id&&Number(other.action_number)<Number(a.action_number));
        const ready=previous.every(other=>other.execution_state==="EXECUTED"&&newest(detail.verifications.filter(v=>v.action_id===other.id),"created_at")?.verification_status==="VERIFIED");
        const awaiting=inc.status==="AWAITING_APPROVAL" && a.execution_state==="PROPOSED"&&ready;
        return <Card key={id}><CardHeader><CardTitle>{str(a.action)} · {str(a.target)}</CardTitle><Badge variant="outline">{str(a.execution_state)}</Badge></CardHeader><CardContent className="space-y-3">
          <p className="text-xs text-muted-foreground break-all">{str(a.idempotency_class)} · {str(a.reversibility)}</p><p className="text-sm break-all">Field: {str(args.field)}</p><div className="grid grid-cols-2 gap-2"><div className="rounded border border-border p-3 break-all"><p className="text-xs">Current</p><code>{str(args.current_value)}</code></div><div className="rounded border border-border p-3 break-all"><p className="text-xs">Rollback target</p><code>{str(args.previous_value)}</code></div></div>
          <TechnicalDetails title="Exact revision, digest and execution evidence"><p className="text-xs break-all">Action {id}</p><p className="text-xs break-all">Target revision: {str(args.revision_id)}</p><p className="text-xs break-all">Exact arguments digest: {str(a.args_digest)}</p><p className="text-xs break-all">Idempotency key: {str(a.idempotency_key)}</p><p className="text-sm">Blast radius: {str(a.blast_radius)}</p>
          <p className="text-sm">Dry run: {str(a.dry_run_verdict)} · external operation: {str(a.external_op_ref)}</p><p className="text-sm">{args.gitops?"Git/CI/sync: inspect exact recorded saga state; live symptom verification remains independent.":"Fixture simulator outcome; no hosted Git operations."}</p>{a.outcome_payload!=null&&<div className="rounded-xl border border-border/70 bg-background/60 p-3 space-y-2"><div className="flex flex-wrap items-center justify-between gap-2 text-xs"><span className="font-semibold">{args.gitops?"Recorded GitOps outcome":"Recorded simulator outcome"}</span><Badge variant="outline">{str(record(a.outcome_payload).status ?? a.execution_state)}</Badge></div><div className="grid gap-1.5 sm:grid-cols-2 text-xs">{Object.entries(record(a.outcome_payload)).slice(0,6).map(([k,v])=><div key={k} className="rounded border border-border/50 bg-background px-2 py-1 flex items-center justify-between gap-2"><span className="text-muted-foreground">{k}</span><span className="font-mono truncate">{typeof v==="object"?JSON.stringify(v):str(v)}</span></div>)}</div><details><summary className="cursor-pointer text-xs text-primary">Raw outcome JSON</summary><pre className="mt-1 whitespace-pre-wrap break-all text-xs border border-border rounded p-2">{JSON.stringify(a.outcome_payload,null,2)}</pre></details></div>}
          {args.gitops!=null&&<details><summary className="text-sm cursor-pointer">Approved GitOps scope</summary><pre className="whitespace-pre-wrap break-all text-xs border border-border rounded p-2">{JSON.stringify(args.gitops,null,2)}</pre></details>}
          </TechnicalDetails>
          <p className="text-sm">Exact unexpired approval: {approved?"present":"not present"}</p>
          {detail.approvals.filter(ap=>ap.action_id===a.id).map(ap=><div key={String(ap.id)} className="border-l-2 border-border pl-3 text-xs"><p>{str(ap.decision)} · {str(ap.approver_actor)} · expires {str(ap.expires_at)}</p><p>{str(ap.rationale)}</p></div>)}
          <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={reviewed===id} onChange={e=>setReviewed(e.target.checked?id:"")} disabled={!allow("approve")||!awaiting||busy}/> I reviewed the exact field change and digest</label>
          {reviewed===id&&<label>Approval rationale<textarea className={inputClass} value={rationale} maxLength={1000} onChange={e=>setRationale(e.target.value)}/></label>}
          <div className="flex gap-2 flex-wrap">{(["approved","rejected","escalated"] as const).map(decision=><Button key={decision} variant={decision==="approved"?"default":"outline"} disabled={!allow("approve")||!awaiting||busy||reviewed!==id||!rationale.trim()||(guided&&simulationPending&&decision==="approved")} onClick={()=>mutation.mutate({kind:decision,action:a})}>{decision==="approved"?"Approve exact action":decision==="rejected"?"Reject":"Escalate"}</Button>)}</div>
          {!guided&&<div className="flex flex-wrap gap-2"><Button disabled={!allow("execute")||!awaiting||!approved||!executable||busy} onClick={()=>mutation.mutate({kind:"execute",action:a})}>Queue authorized execution</Button><Button variant="outline" disabled={!allow("execute")||a.execution_state==="PROPOSED"||busy} onClick={()=>mutation.mutate({kind:"replay",action:a})}>Check idempotent replay</Button><Link className="text-primary underline text-sm self-center" to={"/verification/"+encodeURIComponent(inc.id)}>Verification</Link></div>}
          <p className="text-xs text-muted-foreground">Server rechecks safety, scope, authorization and approval expiry. Queueing is not execution.</p>
        </CardContent></Card>;
      })}
      </WorkflowStep>
      {guided&&<WorkflowStep number={6} title="Execute the approved recovery" active={executing||(awaitingApproval&&hasApproval)} done={verifying||resolved} summary={executing?"Worker execution in progress":verifying||resolved?"Execution recorded; verify recovery":hasApproval?"Check execution prerequisites":"Waiting for exact approval"}>
        <Card><CardContent className="space-y-3 pt-4">
          <p className="text-sm">Global autonomy: {str(control.data?.default_autonomy_level)} · Incident autonomy: {str(inc.autonomy_level)} · Global stop: {control.data?.kill_switch_active===false?"off":control.data?.kill_switch_active===true?"ACTIVE":"unknown"}</p>
          {control.data?.kill_switch_active===true&&<p className="text-sm text-destructive">Kill switch active. Execution is blocked. Review Agent Control explicitly.</p>}
          {inc.kill_switch_active===true&&<p className="text-sm text-destructive">Incident kill switch active. Execution is blocked.</p>}
          {inc.autonomy_level!=="L2"&&inc.autonomy_level!=="L3"&&<div className="rounded-lg border border-amber-500/40 p-3 text-sm"><p className="font-medium text-amber-500">Execution blocked: incident autonomy {str(inc.autonomy_level)}</p><p className="mt-1">The global default does not change an existing incident. The current API has no incident-level autonomy override. Start a new isolated run under L2 when you are ready.</p><Link to="/scenario-lab" className="text-primary underline">Start a new isolated run</Link></div>}
          {control.data?.kill_switch_active===false&&control.data.default_autonomy_level!=="L2"&&control.data.default_autonomy_level!=="L3"&&allow("agent:control")&&<><label>Reason to set L2 for future incidents<textarea className={inputClass} value={policyReason} onChange={e=>setPolicyReason(e.target.value)} maxLength={1000}/></label><Button variant="outline" disabled={!policyReason.trim()||policy.isPending} onClick={()=>policy.mutate()}>Set global default L2</Button></>}
          {policy.error&&<ErrorView {...errorInfo(policy.error)!}/>}
          {actions.map(a=>{const approved=exactApproval(a,detail.approvals);const previous=actions.filter(other=>other.plan_id===a.plan_id&&Number(other.action_number)<Number(a.action_number));const ready=previous.every(other=>other.execution_state==="EXECUTED"&&newest(detail.verifications.filter(v=>v.action_id===other.id),"created_at")?.verification_status==="VERIFIED");return <div key={String(a.id)} className="rounded-lg border border-border p-3 space-y-2"><p className="font-medium">{str(a.target)} · {str(a.execution_state)}</p><p className="text-xs text-muted-foreground">{approved?"Exact approval valid":"No valid exact approval"} · {record(a.args).gitops?"Dedicated GitHub/Argo target":"Isolated fixture simulator; worker target must be configured"}</p>{a.outcome_payload!=null&&<TechnicalDetails title="Recorded worker outcome"><pre className="text-xs whitespace-pre-wrap break-all">{JSON.stringify(a.outcome_payload,null,2)}</pre></TechnicalDetails>}<Button disabled={!allow("execute")||!awaitingApproval||a.execution_state!=="PROPOSED"||!approved||!ready||!executable||busy} onClick={()=>mutation.mutate({kind:"execute",action:a})}>Queue authorized execution</Button></div>})}
          <p className="text-xs text-muted-foreground">Queue acceptance is not successful execution. This page refreshes the recorded worker state.</p>
        </CardContent></Card>
      </WorkflowStep>}
    </>}
    {(verification||guided)&&<>
      <WorkflowStep number={7} title="Verify actual recovery" active={!guided||(verifying&&!canClose(detail))} done={canClose(detail)||resolved} summary={resolved||canClose(detail)?"Cause and symptoms independently verified":"Requires a later persisted observation window"}>
      <Card><CardHeader><CardTitle>Independent recovery verification</CardTitle></CardHeader><CardContent className="space-y-3"><p className="text-sm">Choose a distinct persisted fixture run with a later observation window. The server derives cause removal and symptom recovery from evidence; neither value can be entered manually.</p><label>Verification run<Select className="block w-full" value={run} onChange={e=>setRun(e.target.value)}><option value="">Select later fixture run</option>{later.map(r=><option key={String(r.run_id)} value={String(r.run_id)}>{str(r.run_id)} · {str(r.window_start)}</option>)}</Select></label><Button disabled={!allow("verify")||inc.status!=="VERIFYING"||!later.some(r=>r.run_id===run)||busy} onClick={()=>mutation.mutate({kind:"verify"})}>Evaluate observed recovery</Button>{!later.length&&<p className="text-sm text-muted-foreground">No suitable later fixture run available.</p>}</CardContent></Card>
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
      </WorkflowStep><WorkflowStep number={8} title="Finish and close incident" active={!guided||canClose(detail)} done={resolved} summary={resolved?"Incident resolved":"Only after independent verification"}>
      <Card><CardHeader><CardTitle>Human closure</CardTitle></CardHeader><CardContent className="space-y-2"><p className="text-sm">{canClose(detail)?"Latest executed action has verified recovery.":"Closure blocked: latest executed action must have verified cause and symptoms."}</p><label>Closure note<textarea className={inputClass} value={closure} maxLength={1000} onChange={e=>setClosure(e.target.value)}/></label><Button disabled={!allow("close")||!canClose(detail)||!closure.trim()||busy} onClick={()=>mutation.mutate({kind:"close"})}>Close verified incident</Button></CardContent></Card>
      </WorkflowStep>
    </>}
    {message&&<p role="status" className="rounded-lg border border-border p-3">{message}</p>}{error&&<ErrorView {...error}/>}
    {!guided&&<TechnicalDetails title="Recorded action timeline"><AuditTimeline title="Recorded action timeline" events={detail.history}/></TechnicalDetails>}
  </div>;
}

export function RecoveryPage({verification=false}:{verification?:boolean}) {
  const {id}=useParams();
  const {token}=useAuth();
  const root=verification?"/verification":"/plans";
  const incidents=useQuery({queryKey:["incidents",token],queryFn:()=>apiClient.getIncidents(),enabled:!!token&&!id});
  const detail=useQuery({queryKey:["incident",token,id],queryFn:()=>apiClient.getIncident(id!),enabled:!!token&&!!id,refetchInterval:5000});
  if(id&&!USE_MOCKS)return <Navigate replace to={"/incidents/"+encodeURIComponent(id)}/>;
  return <div className="space-y-4"><h1 className="text-2xl font-bold tracking-tight gradient-text">{verification?"Verification & Closure":"Plans & Approvals"}</h1>{!token?<p>Switch to a demo role to connect.</p>:id?<><Link className="text-primary underline" to={root}>Back to incident selection</Link><StateBoundary loading={detail.isLoading} empty={!detail.data} error={errorInfo(detail.error)}>{detail.data&&<RecoveryDetail key={id} detail={detail.data} verification={verification}/>}</StateBoundary></>:<StateBoundary loading={incidents.isLoading} empty={!incidents.data?.length} error={errorInfo(incidents.error)}>{incidents.data?.map(i=><Card key={i.id} className="glass-card-lift"><CardContent className="p-4"><Link className="text-primary underline" to={root+"/"+encodeURIComponent(i.id)}>{i.id}</Link><p>{i.summary}</p><p className="text-xs">{i.service} · {i.status}</p></CardContent></Card>)}</StateBoundary>}</div>;
}
