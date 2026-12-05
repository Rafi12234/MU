import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { TechnicalDetails } from "@/components/WorkflowStep";
import { apiClient, USE_MOCKS } from "@/lib/api-client";
import { useAuth } from "@/lib/auth-context";
import { str,errorInfo } from "@/lib/presentation";
import { Card,CardHeader,CardTitle,CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Select } from "@/components/ui/primitives";
import { ExtensionEvidence } from "@/features/recovery/RecoveryPage";
import { StateBoundary,ErrorView } from "@/components/StateViews";

const inputClass="input-glow block w-full rounded-xl border border-input bg-background/80 p-2 text-sm";
const newRun=()=> "demo-"+globalThis.crypto.randomUUID();
function ErrorMessage({error}:{error:unknown}){const e=errorInfo(error);return e?<ErrorView {...e}/>:null;}

export function ScenarioLab(){
  const {token,actorId,permissions}=useAuth();
  const qc=useQueryClient();
  const connected=!USE_MOCKS&&!!token;
  const scenarios=useQuery({queryKey:["scenarios",token],queryFn:apiClient.getScenarios,enabled:connected});
  const runs=useQuery({queryKey:["runs",token],queryFn:apiClient.getRuns,enabled:connected});
  const control=useQuery({queryKey:["agent-control",token],queryFn:apiClient.getAgentControl,enabled:connected});
  const [policyReason,setPolicyReason]=useState("");
  const policy=useMutation({mutationFn:()=>{if(!control.data||control.data.kill_switch_active!==false||!policyReason.trim())throw new Error("Current policy and reason required");return apiClient.setAgentControl({actor:actorId,version:Number(control.data.version),default_autonomy_level:"L2",kill_switch_active:false,reason:policyReason.trim()});},onSuccess:()=>{void qc.invalidateQueries({queryKey:["agent-control"]});setPolicyReason("");}});
  const [scenario,setScenario]=useState("A");
  const [runId,setRunId]=useState(newRun);
  const [mode,setMode]=useState<"fixture"|"live">("fixture");
  const [confirmed,setConfirmed]=useState(false);
  const replay=useMutation({mutationFn:()=>apiClient.replayScenario({actor:actorId,scenario,run_id:runId,telemetry:mode}),onSettled:()=>{
    for(const k of ["runs","incidents","incident","slo","notifications","audit-incidents"])void qc.invalidateQueries({queryKey:[k]});
  }});
  const matching=runs.data?.find(r=>r.run_id===runId);
  const detected=useQuery({queryKey:["incidents",token,"scenario-replay",runId],queryFn:()=>apiClient.getIncidents(),enabled:connected&&!!matching,refetchInterval:5000});
  const matchedIncidents=detected.data?.filter(inc=>inc.run_id===runId)??[];
  if(!connected)return <p>Switch to an authenticated role in connected API mode to replay a pinned scenario.</p>;
  return <div className="space-y-4"><h1 className="text-2xl font-bold tracking-tight gradient-text">Scenario Lab</h1>
  <Card><CardHeader><CardTitle>Replay official evidence</CardTitle></CardHeader><CardContent className="space-y-3">
    <p>Choose a scenario to detect an incident from the official fixture dataset, then open the guided recovery workspace. No live service fault is injected.</p><div className="rounded-lg border border-border p-3 space-y-2"><p className="text-sm font-medium">New incident autonomy: {str(control.data?.default_autonomy_level)} · Kill switch: {control.data?.kill_switch_active===false?"off":control.data?.kill_switch_active===true?"ACTIVE":"unknown"}</p>{control.data?.kill_switch_active===false&&control.data.default_autonomy_level==="L1"&&<><p className="text-sm text-amber-500">L1 is analysis only. Set L2 before triggering if you intend to execute an approved isolated recovery.</p>{permissions.includes("agent:control")&&<><label>Reason for L2<textarea className={inputClass} value={policyReason} onChange={e=>setPolicyReason(e.target.value)} maxLength={1000}/></label><Button variant="outline" disabled={!policyReason.trim()||policy.isPending} onClick={()=>policy.mutate()}>Set L2 for new incidents</Button></>}</>}{control.data?.kill_switch_active===true&&<p className="text-sm text-destructive">Global stop is active; execution is unavailable.</p>}<ErrorMessage error={policy.error||control.error}/></div>
    <StateBoundary loading={scenarios.isLoading} empty={!scenarios.data} error={errorInfo(scenarios.error)}>
      <label>Scenario<Select className="block w-full" value={scenario} disabled={replay.isPending} onChange={e=>{setScenario(e.target.value);setConfirmed(false);replay.reset();}}>{scenarios.data?.scenarios.map(s=><option key={s} value={s}>{s}</option>)}</Select></label>
      <p className="text-xs text-muted-foreground">Q/R remain isolated adversarial tests, not replayable in the ordinary UI.</p>
    </StateBoundary>
    <label>Run identifier<input className={inputClass} maxLength={80} value={runId} disabled={replay.isPending} onChange={e=>{setRunId(e.target.value);setConfirmed(false);replay.reset();}}/></label>
    <Button variant="outline" disabled={replay.isPending} onClick={()=>{setRunId(newRun());setConfirmed(false);replay.reset();}}>Generate new run ID</Button>
    <label>Telemetry export<Select className="block w-full" value={mode} disabled={replay.isPending} onChange={e=>{setMode(e.target.value as "fixture"|"live");setConfirmed(false);}}><option value="fixture">Fixture evidence only</option><option value="live">Also attempt OTLP telemetry export</option></Select></label>
    <p className="text-sm text-muted-foreground">Live export attempts telemetry delivery with original fixture timestamps; detection and delivery are separate outcomes. For a fast isolated demo, choose fixture evidence.</p>
    <label className="flex gap-2"><input type="checkbox" checked={confirmed} onChange={e=>setConfirmed(e.target.checked)}/>I confirm this is an isolated demo/test database.</label>
    <Button disabled={replay.isPending||!confirmed||!permissions.includes("plan:write")||!scenarios.data?.scenarios.includes(scenario)||!/^[A-Za-z0-9_-]{1,80}$/.test(runId)} onClick={()=>replay.mutate()}>{replay.isPending?"Replaying…":"Replay scenario"}</Button>
    {replay.error&&<><ErrorMessage error={replay.error}/><p>Request failed or timed out. Refresh the run list before retrying. Reuse the same run ID to avoid a duplicate import.</p></>}
    {matching&&<div className="space-y-2" role="status"><p>Run exists in database: {str(matching.scenario_code)}.</p>{matchedIncidents.map(inc=><Link key={inc.id} className="block rounded-lg border border-primary/40 p-3 font-medium text-primary" to={"/incidents/"+encodeURIComponent(inc.id)}>Open recovery workspace · {inc.service} · {inc.id}</Link>)}</div>}
    {replay.data&&<div className="space-y-2 rounded border border-border p-3"><b>{replay.data.created?"Run imported":"Existing run reused"} — {replay.data.run_id}</b><p>{replay.data.incident_ids.length} detected incident(s)</p>{replay.data.evaluation_gap&&<p role="alert">{replay.data.evaluation_gap}. Do not interpret no incident as healthy.</p>}{replay.data.metric_evidence&&<details><summary className="cursor-pointer text-sm text-primary">Observed counter and latency diagnostics (not verified edge SLI)</summary><pre className="overflow-auto whitespace-pre-wrap break-all text-xs">{JSON.stringify(replay.data.metric_evidence,null,2)}</pre></details>}{replay.data.observation_counts&&<p className="text-sm">{str(replay.data.observation_counts)}</p>}{replay.data.incident_ids.filter(id=>!matchedIncidents.some(inc=>inc.id===id)).map(id=><Link className="block rounded-lg border border-primary/40 p-3 font-medium text-primary" key={id} to={"/incidents/"+encodeURIComponent(id)}>Open recovery workspace · {id}</Link>)}{replay.data.telemetry_replay!=null&&<TechnicalDetails title="Telemetry export details"><pre className="whitespace-pre-wrap text-xs">{JSON.stringify(replay.data.telemetry_replay,null,2)}</pre></TechnicalDetails>}</div>}
    <Link className="block text-primary underline" to="/incidents">Inspect incident list</Link>
  </CardContent></Card>
  <TechnicalDetails title="Past scenario runs"><Card><CardHeader><CardTitle>Persisted runs</CardTitle></CardHeader><CardContent className="space-y-2">
    <Button variant="outline" onClick={()=>void runs.refetch()}>Refresh runs</Button>
    <StateBoundary loading={runs.isLoading} empty={!runs.data?.length} error={errorInfo(runs.error)}>{runs.data?.slice().sort((a,b)=>String(b.created_at).localeCompare(String(a.created_at))).map(r=><div className="rounded border border-border p-2" key={str(r.run_id)}><b>{str(r.run_id)}</b><p className="text-sm">{str(r.scenario_code)} · {str(r.adapter_mode)} · {str(r.created_at)}</p></div>)}</StateBoundary>
  </CardContent></Card></TechnicalDetails></div>;
}

export function NotificationsPage(){
  const {token,actorId,permissions}=useAuth();const connected=!USE_MOCKS&&!!token;
  const qc=useQueryClient();
  const test=useMutation({mutationFn:apiClient.testNotification,onSuccess:()=>{void qc.invalidateQueries({queryKey:["notifications",token]});}});
  const q=useQuery({queryKey:["notifications",token],queryFn:apiClient.getNotifications,enabled:connected,refetchInterval:10000});
  if(!connected)return <p>Connect a demo role to view its actual inbox.</p>;
  return <div className="space-y-3"><h1 className="text-2xl font-bold tracking-tight gradient-text">Notifications</h1><p>In-app inbox for {actorId}. SENT means persisted to the inbox, not read by a human. Telegram delivery appears for authorized platform/security roles when configured. SENT means Bot API accepted the message, not that an engineer read it.</p>
  {permissions.includes("agent:control")&&<Button disabled={test.isPending} onClick={()=>test.mutate()}>Send Telegram TEST</Button>}
  {test.isSuccess&&<p>Test request recorded. Check its actual delivery status below.</p>}
  <ErrorMessage error={test.error}/>
  <StateBoundary loading={q.isLoading} empty={!q.data?.length} error={errorInfo(q.error)}>{q.data?.map(r=><Card key={str(r.id)}><CardContent className="space-y-1 p-3"><b>{str(r.kind)}</b><p>{str(r.created_at)} · {str(r.channel)} · {str(r.state)}</p>{r.channel==="telegram"&&<p className="text-xs">Recipient: {str(r.recipient_alias)} · Attempts: {str(r.attempts)} · {str(r.last_error??"")}</p>}{typeof r.entity_id==="string"&&r.entity_id.startsWith("INC-")&&<Link className="text-primary underline" to={"/incidents/"+encodeURIComponent(r.entity_id)}>{r.entity_id}</Link>}<p className="text-xs text-muted-foreground">Event {str(r.event_id)}</p></CardContent></Card>)}</StateBoundary></div>;
}

export function ExtensionsPage(){
  const {token}=useAuth();
  const connected=!USE_MOCKS&&!!token;
  const [id,setId]=useState("");
  const incidents=useQuery({queryKey:["incidents",token],queryFn:()=>apiClient.getIncidents(),enabled:connected});
  return <div className="space-y-4"><h1 className="text-2xl font-bold tracking-tight gradient-text">Extensions</h1>
    <p className="text-sm text-muted-foreground">Inspect recorded Digital Twin, checkpoint, learning and blockchain evidence. Configuration is not proof of active execution.</p>
    <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">{[["E01","Digital Twin"],["E02","Checkpoint / progressive recovery"],["E03","Reinforcement learning"],["E04","Federated learning"],["E05","Blockchain anchoring / registry"]].map(([code,name])=><Card key={code} className="glass-card-lift"><CardContent className="space-y-1"><b>{code} — {name}</b><p className="text-xs text-muted-foreground">Recorded evidence only; no activation controls here.</p></CardContent></Card>)}</div>
    {!connected?<p>Connect a demo role to inspect persisted extension evidence.</p>:<Card><CardHeader><CardTitle>Inspect incident evidence</CardTitle></CardHeader><CardContent><StateBoundary loading={incidents.isLoading} empty={!incidents.data?.length} error={errorInfo(incidents.error)}><Select aria-label="Extension incident" value={id} onChange={e=>setId(e.target.value)}><option value="">Select incident</option>{incidents.data?.map(i=><option key={i.id} value={i.id}>{i.id} · {i.service}</option>)}</Select></StateBoundary>{id&&<Link className="text-primary underline" to={"/plans/"+encodeURIComponent(id)}>Open recovery controls</Link>}</CardContent></Card>}
    {connected&&id&&<ExtensionEvidence key={id} incidentId={id} actions={[]} readOnly/>}
  </div>;
}
