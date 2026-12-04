import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { apiClient, USE_MOCKS } from "@/lib/api-client";
import { useAuth } from "@/lib/auth-context";
import { str, errorInfo } from "@/lib/presentation";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Select } from "@/components/ui/primitives";
import { StateBoundary, ErrorView } from "@/components/StateViews";

type Row = Record<string, unknown>;
const inputClass = "input-glow block w-full rounded-xl border border-input bg-background/80 p-2 text-sm";
function object(value:unknown):Row {
  return value && typeof value==="object" && !Array.isArray(value) ? value as Row : {};
}
function rows(value:unknown):Row[] {return Array.isArray(value)?value.map(object):[];}
function signedIn(token:string|null) {return !USE_MOCKS&&!!token;}
function Unavailable(){return <p className="text-muted-foreground">Switch to an authenticated role in connected API mode. No synthetic records or actions are provided here.</p>;}
function Json({value}:{value:unknown}) {return <pre className="whitespace-pre-wrap break-all rounded border border-border p-3 text-xs">{JSON.stringify(value,null,2)}</pre>;}
function ErrorMessage({error}:{error:unknown}){const problem=errorInfo(error);return problem?<ErrorView {...problem}/>:null;}

export function AgentControl(){
  const {token,actorId,permissions}=useAuth();
  const qc=useQueryClient();
  const control=useQuery({queryKey:["agent-control",token],queryFn:apiClient.getAgentControl,enabled:signedIn(token),refetchInterval:5000});
  const [level,setLevel]=useState("L0");
  const [reason,setReason]=useState("");
  const [message,setMessage]=useState("");
  const history=useQuery({queryKey:["global-control-history",token],queryFn:()=>apiClient.getHistory("GLOBAL-CONTROL"),enabled:signedIn(token),retry:false});
  const change=useMutation({mutationFn:(stop:boolean)=>{
    if(!control.data || control.isError) throw new Error("Reload current control state");
    return apiClient.setAgentControl({actor:actorId,version:Number(control.data.version),default_autonomy_level:stop?"L0":level,kill_switch_active:stop,reason:reason.trim()});
  },onSuccess:()=>{setReason("");setMessage("Control updated by server.");void qc.invalidateQueries({queryKey:["agent-control"]});void qc.invalidateQueries({queryKey:["global-control-history"]});void qc.invalidateQueries({queryKey:["incident"]});},onError:()=>{void qc.invalidateQueries({queryKey:["agent-control"]});}});
  if(!signedIn(token))return <Unavailable/>;
  const disabled=change.isPending||!permissions.includes("agent:control")||!reason.trim()||control.isError||!control.data;
  return <div className="space-y-4"><h1 className="text-2xl font-bold tracking-tight gradient-text">Agent Control</h1>
    <StateBoundary loading={control.isLoading} empty={!control.data} error={errorInfo(control.error)}>
    <Card><CardHeader><CardTitle>Global execution policy</CardTitle></CardHeader><CardContent className="space-y-3">
    <p>Default autonomy: <b>{str(control.data?.default_autonomy_level)}</b> · Kill switch: <b>{control.data?.kill_switch_active===true?"ACTIVE — observe only":control.data?.kill_switch_active===false?"Off":"Unknown"}</b></p>
    <p className="text-sm text-muted-foreground">Defaults apply to new incidents. The global stop is checked at execution boundaries; it cannot undo a write already dispatched.</p>
    <label>New default autonomy<Select className="block w-full" value={level} onChange={e=>setLevel(e.target.value)}>{["L0","L1","L2","L3"].map(l=><option key={l}>{l}</option>)}</Select></label>
    <label>Required operator reason<textarea className={inputClass} value={reason} maxLength={500} onChange={e=>setReason(e.target.value)}/></label>
    <div className="flex flex-wrap gap-2"><Button variant="destructive" disabled={disabled} onClick={()=>change.mutate(true)}>Activate kill switch / take over globally</Button><Button disabled={disabled} onClick={()=>change.mutate(false)}>Save default / release global stop</Button></div>
    {message&&<p role="status">{message}</p>}<ErrorMessage error={change.error}/>
    <p className="text-xs text-muted-foreground">Version {str(control.data?.version)} · Changed by {str(control.data?.changed_by)} · {str(control.data?.updated_at)}</p>
    </CardContent></Card></StateBoundary>
    <Card><CardHeader><CardTitle>Control audit history</CardTitle></CardHeader><CardContent>{history.isLoading?<p>Loading…</p>:history.error?<ErrorMessage error={history.error}/>:history.data?.length?<Json value={history.data}/>:<p>No recorded control changes.</p>}</CardContent></Card>
    <Link to="/learning-audit" className="text-primary underline">Review recorded incident trajectories and audit reports</Link>
  </div>;
}

export function PlatformHealth({embedded=false}:{embedded?:boolean} = {}){
  const {token}=useAuth();
  const health=useQuery({queryKey:["platform-health",token],queryFn:apiClient.getPlatformHealth,enabled:signedIn(token),refetchInterval:10000});
  if(!signedIn(token))return <Unavailable/>;
  const h=health.data;
  return <div className="space-y-4">{!embedded&&<h1 className="text-2xl font-bold tracking-tight gradient-text">Platform Health</h1>}<StateBoundary loading={health.isLoading} empty={!h} error={errorInfo(health.error)}>
    <Card><CardHeader><CardTitle>Independent health signals</CardTitle></CardHeader><CardContent className="space-y-3">
    <div className="grid grid-cols-2 gap-3">{[["Database",h?.database===true?"Reachable":"Unknown"],["Worker heartbeat",h?.worker_alive===1?"Fresh":h?.worker_alive===0?"Stale or absent":"Unknown"],["Queue depth",str(h?.queue_depth)],["Oldest queued (seconds)",str(h?.queue_age)],["Self-heal conflict proxy",str(h?.self_heal_conflicts)],["Prometheus rules",h?.prometheus_reachable===true?"Reachable":"Unknown / unavailable"]].map(([label,value])=><div key={label} className="rounded border border-border p-3"><p className="text-xs text-muted-foreground">{label}</p><b>{value}</b></div>)}</div>
    <p className="text-sm">Worker required for readiness: {str(h?.worker_required)}. Observed at {str(h?.observed_at)}.</p>
    <p className="text-xs text-muted-foreground">Unknown rules are not cleared alerts. Conflict count is a proxy, not proof of a live controller storm.</p>
    </CardContent></Card>
    <Card><CardHeader><CardTitle>Current Prometheus alert rules</CardTitle></CardHeader><CardContent>{rows(h?.rules).map(r=><div key={str(r.name)} className="flex justify-between border-b border-border p-2"><span>{str(r.name)}</span><b>{str(r.state)}</b></div>)}</CardContent></Card>
    <Card><CardHeader><CardTitle>Recorded alert transitions</CardTitle></CardHeader><CardContent>{rows(h?.recorded_alerts).length?<Json value={h?.recorded_alerts}/>:<p>No recorded transitions. Start the independent observer to persist them.</p>}</CardContent></Card>
  </StateBoundary></div>;
}

function download(name:string,content:string,type:string){
  const url=URL.createObjectURL(new Blob([content],{type}));
  const a=document.createElement("a");a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
}
export function LearningAudit(){
  const {token,role}=useAuth();
  const [id,setId]=useState("");
  const incidents=useQuery({queryKey:["audit-incidents",token],queryFn:()=>apiClient.getIncidents(),enabled:signedIn(token)});
  const metrics=useQuery({queryKey:["calibration",token],queryFn:apiClient.getCalibration,enabled:signedIn(token)});
  const report=useQuery({queryKey:["audit-report",token,id],queryFn:()=>apiClient.getAuditReport(id),enabled:signedIn(token)&&!!id&&role!=="viewer",retry:false});
  if(!signedIn(token))return <Unavailable/>;
  const sections=object(report.data?.sections);
  const reportName=id.replace(/[^A-Za-z0-9_-]/g,"_");
  return <div className="space-y-4"><h1 className="text-2xl font-bold tracking-tight gradient-text print:hidden">Learning &amp; Audit</h1>
    <Card className="print:hidden"><CardHeader><CardTitle>Human-adjudicated calibration</CardTitle></CardHeader><CardContent><p className="text-sm text-muted-foreground">Recorded operator feedback, not benchmark accuracy or federated training. Empty denominators mean unknown.</p><StateBoundary loading={metrics.isLoading} empty={!metrics.data} error={errorInfo(metrics.error)}><Json value={metrics.data}/></StateBoundary></CardContent></Card>
    <Card className="print:hidden"><CardHeader><CardTitle>Incident audit export</CardTitle></CardHeader><CardContent className="space-y-2">
      <label>Incident<Select className="block w-full" value={id} onChange={e=>setId(e.target.value)}><option value="">Select incident</option>{incidents.data?.map(i=><option key={i.id} value={i.id}>{i.id} — {i.service} — {i.status}</option>)}</Select></label>
      <ErrorMessage error={incidents.error}/>{role==="viewer"&&<p>Viewer cannot export audit reports.</p>}
      <div className="flex flex-wrap gap-2"><Button disabled={!report.data||report.isError} onClick={()=>download(reportName+"-audit.json",JSON.stringify(report.data,null,2),"application/json")}>Download JSON report</Button>
      <Button variant="outline" disabled={!report.data||report.isError} onClick={()=>download(reportName+"-history.jsonl",rows(sections.timeline).map(r=>JSON.stringify(r)).join("\n")+"\n","application/x-ndjson")}>Download JSONL timeline</Button>
      <Button variant="outline" disabled={!report.data||report.isError} onClick={()=>window.print()}>Print / Save PDF</Button></div>
    </CardContent></Card>
    {id&&role!=="viewer"&&<StateBoundary loading={report.isLoading} empty={!report.data} error={errorInfo(report.error)}>
      <section className="audit-print space-y-3"><h2 className="text-xl font-semibold">CHA-BAGAN OPS AI — Incident Audit Report</h2><p>Incident: {id} · Generated: {str(report.data?.generated_at)}</p>
      <p className="text-sm">{str(report.data?.limitations)} · Truncated sections: {str(report.data?.truncated_sections)}</p>
      {Object.entries(sections).map(([name,value])=><div key={name} className="space-y-1"><h3 className="font-semibold capitalize">{name}</h3><Json value={value}/></div>)}
    </section></StateBoundary>}
  </div>;
}
