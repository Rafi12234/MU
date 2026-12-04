import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useParams } from "react-router-dom";
import { apiClient, USE_MOCKS } from "@/lib/api-client";
import { useAuth } from "@/lib/auth-context";
import type { IncidentDetailDto, IncidentStatus, Severity } from "@/lib/contracts";
import { errorInfo, percent, str } from "@/lib/presentation";
import { formatBstTimestamp } from "@/lib/time";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Select, Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/primitives";
import { ErrorView, StateBoundary } from "@/components/StateViews";

const inputClass = "input-glow block w-full rounded-xl border border-input bg-background/80 p-2 text-sm dark:border-[#1e3a42] dark:bg-[#071015]/80";
const sources = ["git", "gitops", "k8s_audit", "feature_flag"];
const statuses: IncidentStatus[] = ["DETECTED","ATTRIBUTING","ATTRIBUTED","NEEDS_REVIEW","PLANNING","AWAITING_APPROVAL","EXECUTING","VERIFYING","RESOLVED","ESCALATED"];
const severities: Severity[] = ["SEV-1","SEV-2","SEV-3","UNATTRIBUTED"];

function safeLink(value: string): boolean {
  try { return ["http:", "https:"].includes(new URL(value).protocol); }
  catch { return false; }
}
function Diff({ item }: { item: Record<string, unknown> }) {
  return <div className="space-y-2">
    <p className="font-medium break-all">{str(item.object_kind)}/{str(item.object_name)} · {str(item.field)}</p>
    <div className="grid gap-2 sm:grid-cols-2"><div className="border border-border bg-background rounded p-3 break-all"><p className="text-xs text-muted-foreground">Previous value</p><code>{str(item.previous_value)}</code></div><div className="border border-border bg-background rounded p-3 break-all"><p className="text-xs text-muted-foreground">Current value</p><code>{str(item.current_value)}</code></div></div>
    <p className="text-xs text-muted-foreground break-all">Change: {str(item.change_event ?? item.external_id ?? item.id)} · {str(item.source_type ?? "attribution record")}</p>
  </div>;
}

function IncidentReview({ detail }: { detail: IncidentDetailDto }) {
  const { actorId, permissions, token } = useAuth();
  const client = useQueryClient();
  const inc = detail.incident;
  const canReview = !USE_MOCKS && permissions.includes("attribution:write");
  const canPatch = !USE_MOCKS && permissions.includes("incident:patch");
  const [source,setSource] = useState("");
  const [selected,setSelected] = useState("");
  const [reason,setReason] = useState("");
  const [mechanism,setMechanism] = useState("");
  const [severity,setSeverity] = useState(inc.severity);
  const [evidenceIds,setEvidenceIds] = useState<string[]>([]);
  const [notice,setNotice] = useState("");
  const [telemetry,setTelemetry] = useState<"fixture"|"live">("fixture");
  const revisions = useQuery({queryKey:["revisions",token,inc.run_id,source],queryFn:()=>apiClient.getRevisions({run_id:inc.run_id ?? undefined,source:source||undefined}),enabled:!!inc.run_id && !!token});
  const evidence = useQuery({queryKey:["evidence",token,inc.id],queryFn:()=>apiClient.getEvidence(inc.id),enabled:!!token});
  const rev = revisions.data?.revisions.find(r=>r.id===selected);
  const refresh = () => {
    void client.invalidateQueries({queryKey:["incident"]});
    void client.invalidateQueries({queryKey:["incidents"]});
    void client.invalidateQueries({queryKey:["evidence"]});
  };
  const mutation = useMutation({mutationFn: async (kind: "analyze"|"confirm"|"decline"|"review"|"severity"|"correct"|"abstain") => {
    if (USE_MOCKS) throw new Error("Mutation unavailable in synthetic mode");
    if(kind==="analyze") return apiClient.analyzeIncident(inc.id,actorId,telemetry);
    if(kind==="review") return apiClient.patchIncident(inc.id,{actor:actorId,reason,status:"ATTRIBUTING",version:inc.version});
    if(kind==="severity") return apiClient.patchIncident(inc.id,{actor:actorId,reason,severity,severity_reason:reason,version:inc.version});
    if(kind==="decline") return apiClient.submitAttribution(inc.id,{actor:actorId,action:"decline",missing_evidence:[reason],question:reason});
    if(kind==="correct"||kind==="abstain") return apiClient.correctIncident(inc.id,{actor:actorId,failure_mechanism:mechanism,decision:kind==="correct"?"claim":"abstain",revision_id:kind==="correct"?String(rev?.id):undefined,evidence_ids:kind==="correct"?evidenceIds:[],rationale:reason});
    if(!rev) throw new Error("Select an exact persisted revision");
    return apiClient.submitAttribution(inc.id,{actor:actorId,object_kind:String(rev.object_kind),object_name:String(rev.object_name),field:String(rev.field),previous_value:String(rev.previous_value),current_value:String(rev.current_value),change_event:String(rev.id)});
  },onSuccess:(result,kind)=>{if(kind==="analyze" && "proposal" in result){setNotice(str(result.provider)+": "+str(result.proposal));refresh();return;}setNotice(kind==="correct"||kind==="abstain"?"Advisory correction recorded; existing action approvals unchanged.":"Server accepted the command. Reloading recorded state.");refresh();}});
  const problem = errorInfo(mutation.error || revisions.error || evidence.error);
  const disabled = mutation.isPending;
  const adjudicated = inc.decision_state !== "UNCONFIRMED";
  return <div className="space-y-4">
    <Card><CardHeader><CardTitle>{inc.id}</CardTitle><div className="flex gap-2 flex-wrap"><Badge variant={inc.severity==="SEV-1"?"destructive":"outline"}>{inc.severity}</Badge><Badge variant="outline">{inc.status}</Badge><Badge variant="outline">{inc.decision_state}</Badge></div></CardHeader><CardContent className="space-y-2"><p>{inc.summary}</p><p className="text-sm">{inc.severity_reason}</p><p className="text-sm text-muted-foreground">Service {inc.service} · {formatBstTimestamp(inc.created_at)} · run {inc.run_id ?? "not supplied"}</p><p className="text-sm">SLI {percent(detail.indicator?.sli_value)} · budget remaining {percent(inc.error_budget_remaining)}</p>{detail.blast_radius&&<div className="text-sm">Affected: {detail.blast_radius.affected_services.join(", ")} · visible errors {detail.blast_radius.user_visible_errors} · failed internal attempts {detail.blast_radius.internal_failed_attempts}</div>}</CardContent></Card>
    <Card><CardHeader><CardTitle>Recorded root cause</CardTitle></CardHeader><CardContent className="space-y-3">{detail.attribution?<><Diff item={{...detail.attribution}}/><p className="text-sm">Evidence: {detail.attribution.evidence_ids.join(", ")||"None supplied"}</p><p className="text-sm">Ruled out: {detail.attribution.ruled_out.join("; ")||"None recorded"}</p><p className="text-sm">Missing: {detail.attribution.missing_evidence.join("; ")||"None recorded"}</p></>:<p>No confirmed attribution. Review evidence before making a causal claim.</p>}<Link to={"/plans/"+encodeURIComponent(inc.id)} className="text-primary underline text-sm">Review recovery plans</Link></CardContent></Card>
    <Card><CardHeader><CardTitle>AI investigation (advisory)</CardTitle></CardHeader><CardContent className="space-y-2"><p className="text-xs text-muted-foreground">Provider model, validated explanation and evidence references. A hypothesis is not confirmed attribution. Federated ranking is not active until a model is trained and promoted.</p>{detail.trajectory.length ? detail.trajectory.slice(-10).map((t,i)=><div key={i} className="rounded border border-border p-3"><p className="text-xs">{str(t.model_version)} · {str(t.token_count)} tokens</p><p className="text-sm">{str(t.reasoning_summary)}</p><p className="text-xs break-all">{str(t.tool_args)}</p></div>):<p>No persisted Gemini trajectory yet. A provider error or refused input does not count as a successful AI call.</p>}</CardContent></Card>
    <Card><CardHeader><CardTitle>Recorded query evidence</CardTitle></CardHeader><CardContent className="space-y-3">{detail.query_records.length===0?<p className="text-sm">No executed queries recorded.</p>:detail.query_records.map((q,i)=><div key={i} className="rounded border border-border p-3 space-y-2"><Badge variant="outline">{q.backend}</Badge><pre className="whitespace-pre-wrap break-all text-xs">{q.query_text}</pre><p className="text-xs">{q.interval_start} — {q.interval_end}</p><p className="text-sm">{q.error ? "Gap: "+q.error : q.result_ids.length+" result IDs"}</p>{safeLink(q.clickable_url)&&<a className="text-primary underline text-sm" href={q.clickable_url} target="_blank" rel="noreferrer">Open backend query</a>}</div>)}</CardContent></Card>
    <Card><CardHeader><CardTitle>Linked observations</CardTitle></CardHeader><CardContent className="space-y-2"><p className="text-xs text-muted-foreground">Only run-scoped linked records; restricted payloads are hidden. Select evidence for operator correction.</p>{evidence.isLoading?<p>Loading evidence…</p>:!evidence.data?.length?<p>No linked evidence returned.</p>:evidence.data.map(e=><details key={String(e.id)} className="border border-border rounded p-2"><summary className="cursor-pointer text-sm break-all">{str(e.kind)} · {str(e.id)}</summary><label className="flex gap-2 py-2 text-sm"><input type="checkbox" disabled={!canReview} checked={evidenceIds.includes(String(e.id))} onChange={event=>setEvidenceIds(prev=>event.target.checked?[...prev,String(e.id)]:prev.filter(id=>id!==e.id))}/>Include in correction</label><pre className="whitespace-pre-wrap break-all text-xs">{JSON.stringify(e.data,null,2)}</pre></details>)}</CardContent></Card>
    <Card><CardHeader><CardTitle>Four change sources</CardTitle></CardHeader><CardContent className="space-y-3"><p className="text-xs text-muted-foreground">Git, GitOps, Kubernetes audit and feature flags. Persisted records only; missing source coverage is not evidence of no change.</p><Select aria-label="Change source" value={source} onChange={e=>{setSource(e.target.value);setSelected("");}}><option value="">All sources</option>{sources.map(s=><option key={s}>{s}</option>)}</Select><Select aria-label="Select exact revision" className="block w-full" value={selected} onChange={e=>setSelected(e.target.value)}><option value="">Select a recorded revision</option>{revisions.data?.revisions.map(r=><option key={String(r.id)} value={String(r.id)}>{str(r.external_id)} · {str(r.object_name)} · {str(r.field)}</option>)}</Select>{rev?<Diff item={rev}/>:<p className="text-sm">Select a revision to inspect the exact field change.</p>}</CardContent></Card>
    <Card><CardHeader><CardTitle>Operator review</CardTitle></CardHeader><CardContent className="space-y-3"><label>Telemetry query mode<Select className="block w-full" value={telemetry} onChange={e=>setTelemetry(e.target.value as "fixture"|"live")}><option value="fixture">Fixture evidence</option><option value="live">Live telemetry queries</option></Select></label><Button disabled={!canReview||disabled||inc.status!=="ATTRIBUTING"} onClick={()=>mutation.mutate("analyze")}>Run bounded analysis</Button><label>Review reason / missing evidence<textarea className={inputClass} value={reason} maxLength={1000} onChange={e=>setReason(e.target.value)}/></label><div className="flex flex-wrap gap-2"><Button disabled={!canReview||disabled||inc.status!=="ATTRIBUTING"||!rev||!reason.trim()} onClick={()=>mutation.mutate("confirm")}>Confirm selected revision</Button><Button variant="outline" disabled={!canReview||disabled||inc.status!=="ATTRIBUTING"||!reason.trim()} onClick={()=>mutation.mutate("decline")}>Decline — insufficient evidence</Button><Button variant="outline" disabled={!canPatch||disabled||inc.status!=="NEEDS_REVIEW"||!reason.trim()} onClick={()=>mutation.mutate("review")}>Return to attribution</Button></div>
    <label>Severity override<Select className="block" value={severity} onChange={e=>setSeverity(e.target.value as Severity)}>{severities.map(s=><option key={s}>{s}</option>)}</Select></label><Button variant="outline" disabled={!canPatch||disabled||!reason.trim()} onClick={()=>mutation.mutate("severity")}>Save severity override</Button>
    <div className="border-t border-border pt-3 space-y-2"><p className="text-sm font-medium">Advisory learning correction</p><label>Failure mechanism<input className={inputClass} value={mechanism} maxLength={100} onChange={e=>setMechanism(e.target.value)}/></label><div className="flex gap-2 flex-wrap"><Button variant="outline" disabled={!canReview||disabled||!adjudicated||!reason.trim()||!mechanism.trim()||!rev||!evidenceIds.length} onClick={()=>mutation.mutate("correct")}>Record corrected claim</Button><Button variant="outline" disabled={!canReview||disabled||!adjudicated||!reason.trim()||!mechanism.trim()} onClick={()=>mutation.mutate("abstain")}>Record correction to abstain</Button></div><p className="text-xs text-muted-foreground">Corrections affect future evidence matching only, not existing plans.</p></div>
    {notice&&<p role="status">{notice}</p>}{problem&&<ErrorView {...problem}/>}</CardContent></Card>
    <Card><CardHeader><CardTitle>Audit timeline</CardTitle></CardHeader><CardContent className="space-y-3">{detail.history.map(e=><div key={e.id} className="border-l-2 border-border pl-3"><p className="text-sm font-medium">{e.event_type} · {e.actor}</p><p className="text-xs text-muted-foreground">{formatBstTimestamp(e.timestamp)}</p><p className="text-sm">{e.note}</p></div>)}</CardContent></Card>
  </div>;
}

export function IncidentsPage() {
  const { id } = useParams();
  const { token } = useAuth();
  const [severity,setSeverity] = useState<Severity|"">("");
  const [status,setStatus] = useState<IncidentStatus|"">("");
  const incidents = useQuery({queryKey:["incidents",token,severity,status],queryFn:()=>apiClient.getIncidents({severity:severity||undefined,status:status||undefined}),enabled:!!token&&!id});
  const detail = useQuery({queryKey:["incident",token,id],queryFn:()=>apiClient.getIncident(id!),enabled:!!token&&!!id});
  if(!token)return <p>Switch to a demo role to connect.</p>;
  if(id)return <div className="space-y-4"><Link to="/incidents" className="text-primary underline">Back to incidents</Link><StateBoundary loading={detail.isLoading} error={errorInfo(detail.error)} empty={!detail.data}>{detail.data&&<IncidentReview key={id} detail={detail.data}/>}</StateBoundary></div>;
  return <div className="space-y-4"><h1 className="text-2xl font-bold tracking-tight gradient-text">Incidents</h1><div className="flex flex-wrap gap-2"><Select aria-label="Severity filter" value={severity} onChange={e=>setSeverity(e.target.value as Severity|"")}><option value="">All severities</option>{severities.map(s=><option key={s}>{s}</option>)}</Select><Select aria-label="Status filter" value={status} onChange={e=>setStatus(e.target.value as IncidentStatus|"")}><option value="">All statuses</option>{statuses.map(s=><option key={s}>{s}</option>)}</Select></div><StateBoundary loading={incidents.isLoading} empty={!incidents.data?.length} error={errorInfo(incidents.error)}><Card><CardContent className="p-3 overflow-x-auto"><Table><TableHeader><TableRow>{["Incident","Service","Severity","Status","Decision"].map(x=><TableHead key={x}>{x}</TableHead>)}</TableRow></TableHeader><TableBody>{incidents.data?.map(i=><TableRow key={i.id}><TableCell><Link className="text-primary underline" to={"/incidents/"+encodeURIComponent(i.id)}>{i.id}</Link><p className="text-xs">{i.summary}</p></TableCell><TableCell>{i.service}</TableCell><TableCell><Badge variant={i.severity==="SEV-1"?"destructive":"outline"}>{i.severity}</Badge></TableCell><TableCell>{i.status}</TableCell><TableCell>{i.decision_state}</TableCell></TableRow>)}</TableBody></Table></CardContent></Card></StateBoundary></div>;
}
