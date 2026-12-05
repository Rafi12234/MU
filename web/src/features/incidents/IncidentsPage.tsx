import { useMemo, useState } from "react";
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
import { AiBacktrackFlow } from "@/components/AiBacktrackFlow";
import { StructuredObservations } from "@/components/StructuredObservations";
import { AuditTimeline, BlastRadiusCard, IncidentLifecycleStepper } from "@/components/IncidentVisuals";
import { WorkflowStep, TechnicalDetails } from "@/components/WorkflowStep";
import { RecoveryDetail } from "@/features/recovery/RecoveryPage";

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
  const [analysisResult,setAnalysisResult] = useState<Record<string, unknown> | null>(null);
  const [telemetry,setTelemetry] = useState<"fixture"|"live">("fixture");
  const [selectedEvidenceId,setSelectedEvidenceId] = useState<string | null>(null);
  const [showAdvanced,setShowAdvanced] = useState(false);
  const revisions = useQuery({queryKey:["revisions",token,inc.run_id,source],queryFn:()=>apiClient.getRevisions({run_id:inc.run_id ?? undefined,source:source||undefined}),enabled:!!inc.run_id && !!token && (USE_MOCKS||showAdvanced),staleTime:60000});
  const evidence = useQuery({queryKey:["evidence",token,inc.id],queryFn:()=>apiClient.getEvidence(inc.id),enabled:!!token&&(USE_MOCKS||showAdvanced),staleTime:60000});
  const services = useQuery({queryKey:["services",token],queryFn:apiClient.getServices,enabled:!!token&&(USE_MOCKS||showAdvanced),staleTime:60000});
  const rev = revisions.data?.revisions.find(r=>r.id===selected);
  const citedIds = useMemo(()=>{
    const set = new Set<string>(detail.attribution?.evidence_ids ?? []);
    for (const step of detail.trajectory) {
      const args = step.tool_args && typeof step.tool_args === "object" && !Array.isArray(step.tool_args) ? step.tool_args as Record<string, unknown> : {};
      if (Array.isArray(args.evidence_ids)) {
        for (const id of args.evidence_ids) if (typeof id === "string") set.add(id);
      }
    }
    return set;
  },[detail.attribution,detail.trajectory]);
  const focusEvidence = (id: string) => {
    setSelectedEvidenceId(id);
    setShowAdvanced(true);
    requestAnimationFrame(()=>document.getElementById(`evidence-${id}`)?.scrollIntoView?.({ behavior: "smooth", block: "center" }));
  };
  const refresh = async () => {
    void client.invalidateQueries({queryKey:["incidents"]});
    void client.invalidateQueries({queryKey:["evidence",token,inc.id]});
    await client.invalidateQueries({queryKey:["incident",token,inc.id],exact:true});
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
  },onSuccess:async(result,kind)=>{if(kind==="analyze" && "proposal" in result){setAnalysisResult(result);setNotice("Analysis returned from "+str(result.provider)+". Check the recorded validation verdict below.");}else{setNotice(kind==="correct"||kind==="abstain"?"Advisory correction recorded; existing action approvals unchanged.":"Server accepted the command. Reloading recorded state.");}await refresh();},onError:async(_error,kind)=>{if(kind==="analyze"){setNotice("The analysis response could not be received. Checking the stored incident before you retry.");await refresh();}}});
  const problem = errorInfo(mutation.error || (showAdvanced ? revisions.error || evidence.error : null));
  const disabled = mutation.isPending;
  const adjudicated = inc.decision_state !== "UNCONFIRMED";
  const guided = !USE_MOCKS;
  const attributed = !!detail.attribution && inc.decision_state==="CONFIRMED";
  const analysisActive = !attributed && ["DETECTED","ATTRIBUTING","NEEDS_REVIEW"].includes(inc.status);
  const providerEvent = [...detail.history].reverse().find(event=>typeof event.after_value?.notification_provider==="string");
  const provider = providerEvent?.after_value?.notification_provider;
  const proposal = analysisResult?.proposal;
  const hypothesis = proposal && typeof proposal==="object" && !Array.isArray(proposal) ? proposal as Record<string,unknown> : null;
  return <div className="space-y-4">
    {guided&&<header className="space-y-3 rounded-xl border border-border bg-card/60 p-4"><p className="text-xs font-medium text-primary uppercase tracking-wide">Incident recovery workspace</p><h1 className="text-2xl font-bold gradient-text">{inc.service} · {inc.severity}</h1><p className="text-sm">{inc.summary}</p><div className="flex flex-wrap gap-2"><Badge variant="outline">{inc.status}</Badge><Badge variant="outline">Incident autonomy: {inc.autonomy_level??"unknown"}</Badge><Badge variant="outline">Decision: {inc.decision_state}</Badge></div><p className="text-xs text-muted-foreground break-all">{inc.id}</p><p className="text-sm text-muted-foreground">Follow the numbered steps on this page. The current step opens automatically. Completed steps and technical evidence remain available on demand.</p>{inc.status==="ESCALATED"&&<p className="text-sm text-amber-500">Incident escalated. Review the recorded outcome; automated recovery is not assumed.</p>}</header>}
    {guided&&(analysisResult||providerEvent)&&<Card><CardHeader><CardTitle>AI analysis result</CardTitle></CardHeader><CardContent className="space-y-2"><p className="text-sm">Provider: {str(analysisResult?.provider??provider)} · Validation: {inc.decision_state==="CONFIRMED"?"Confirmed":inc.status==="NEEDS_REVIEW"?"Needs human review":"Not yet confirmed"}</p>{providerEvent&&<p className="text-sm text-muted-foreground">{providerEvent.note}</p>}{detail.attribution&&<Diff item={{...detail.attribution}}/>}{hypothesis&&<><p className="text-sm break-words">{str(hypothesis.reasoning_summary??hypothesis.summary??hypothesis.question??"Model response recorded; see details.")}</p><TechnicalDetails title="Full model response"><pre className="whitespace-pre-wrap break-all text-xs">{JSON.stringify(hypothesis,null,2)}</pre></TechnicalDetails></>}{notice&&<p role="status" className="text-sm">{notice}</p>}</CardContent></Card>}
    <WorkflowStep number={1} title="Incident detected" active={!guided} done summary={inc.service+" · "+inc.severity+" · "+inc.status}>
    <Card><CardHeader><CardTitle>{inc.id}</CardTitle><div className="flex gap-2 flex-wrap"><Badge variant={inc.severity==="SEV-1"?"destructive":"outline"}>{inc.severity}</Badge><Badge variant="outline">{inc.status}</Badge><Badge variant="outline">{inc.decision_state}</Badge></div></CardHeader><CardContent className="space-y-3"><p>{inc.summary}</p><p className="text-sm">{inc.severity_reason}</p><p className="text-sm text-muted-foreground">Service {inc.service} · {formatBstTimestamp(inc.created_at)} · run {inc.run_id ?? "not supplied"}</p><p className="text-sm">SLI {percent(detail.indicator?.sli_value)} · budget remaining {percent(inc.error_budget_remaining)}</p><IncidentLifecycleStepper status={inc.status}/>{detail.blast_radius&&(inc.error_budget_remaining===null?<p className="text-sm text-muted-foreground">Metric symptoms detected; edge impact and blast radius are unverified.</p>:<BlastRadiusCard blast={detail.blast_radius}/>)}</CardContent></Card></WorkflowStep>
    <WorkflowStep number={2} title="Find and confirm the root cause" active={!guided||analysisActive} done={attributed} summary={(attributed?"Root cause recorded":inc.status==="NEEDS_REVIEW"?"Evidence needs human review":"Analyze the incident evidence")+(typeof provider==="string"?" · Provider: "+provider:"")}>
    <Card><CardHeader><CardTitle>Recorded root cause</CardTitle></CardHeader><CardContent className="space-y-3">{detail.attribution?<><Diff item={{...detail.attribution}}/><div className="flex flex-wrap items-center gap-1.5 text-sm"><span>Evidence:</span>{detail.attribution.evidence_ids.length?detail.attribution.evidence_ids.map(evId=><button key={evId} type="button" onClick={()=>focusEvidence(evId)} className="rounded-md border border-border bg-background px-2 py-0.5 font-mono text-xs text-primary hover:border-primary/60">{evId}</button>):<span>None supplied</span>}</div><p className="text-sm">Ruled out: {detail.attribution.ruled_out.join("; ")||"None recorded"}</p><p className="text-sm">Missing: {detail.attribution.missing_evidence.join("; ")||"None recorded"}</p></>:<p>No confirmed attribution. Review evidence before making a causal claim.</p>}{!guided&&<Link to={"/plans/"+encodeURIComponent(inc.id)} className="text-primary underline text-sm">Review recovery plans</Link>}</CardContent></Card>
    {guided&&<Card><CardContent className="space-y-3 pt-4"><p className="text-sm text-muted-foreground">Run evidence-bound analysis. The recorded provider and result will tell you whether Gemini actually supplied a supported cause.</p><label>Telemetry query mode<Select className="block w-full" value={telemetry} onChange={e=>setTelemetry(e.target.value as "fixture"|"live")}><option value="fixture">Fixture evidence</option><option value="live">Live telemetry queries</option></Select></label>
    {inc.status==="NEEDS_REVIEW"?<><label>Review reason<textarea className={inputClass} value={reason} maxLength={1000} onChange={e=>setReason(e.target.value)}/></label><Button disabled={!canPatch||disabled||!reason.trim()} onClick={()=>mutation.mutate("review")}>Return to attribution</Button></>:<Button disabled={!canReview||disabled||inc.status!=="ATTRIBUTING"} onClick={()=>mutation.mutate("analyze")}>{disabled?"Analyzing…":"Run bounded analysis"}</Button>}
    {!analysisResult&&!providerEvent&&notice&&<p role="status" className="break-words">{notice}</p>}{problem&&<ErrorView {...problem}/>}
    <Button variant="outline" onClick={()=>setShowAdvanced(v=>!v)}>{showAdvanced?"Hide evidence and manual review":"Inspect evidence / manually review cause"}</Button></CardContent></Card>}
    <div hidden={guided&&!showAdvanced} className="space-y-3">
    <AiBacktrackFlow detail={detail} evidence={evidence.data ?? []} services={services.data ?? []} selectedEvidenceId={selectedEvidenceId} onSelectEvidence={focusEvidence}/>
    <Card><CardHeader><CardTitle>Recorded query evidence</CardTitle></CardHeader><CardContent className="space-y-3">{detail.query_records.length===0?<p className="text-sm">No executed queries recorded.</p>:detail.query_records.map((q,i)=><div key={i} className="rounded-xl border border-border/70 bg-background/60 p-3 space-y-2"><div className="flex flex-wrap items-center justify-between gap-2"><Badge variant="outline" className="uppercase">{q.backend}</Badge><span className="text-xs font-mono text-muted-foreground">{q.duration_ms?`${q.duration_ms}ms`:""} · {q.interval_start} — {q.interval_end}</span></div><pre className="whitespace-pre-wrap break-all rounded-lg border border-border/60 bg-muted/40 p-2 text-xs">{q.query_text}</pre>{q.error?<p className="text-sm text-destructive">Gap: {q.error}</p>:<div className="flex flex-wrap items-center gap-1.5 text-xs"><span className="text-muted-foreground">{q.result_ids.length} result IDs:</span>{q.result_ids.map(rid=><button key={rid} type="button" onClick={()=>focusEvidence(rid)} className="rounded border border-border bg-background px-1.5 py-0.5 font-mono text-primary hover:border-primary/60">{rid}</button>)}</div>}{safeLink(q.clickable_url)&&<a className="text-primary underline text-sm" href={q.clickable_url} target="_blank" rel="noreferrer">Open backend query</a>}</div>)}</CardContent></Card>
    <StructuredObservations evidence={evidence.data ?? []} isLoading={evidence.isLoading} citedIds={citedIds} selectedEvidenceId={selectedEvidenceId} onSelectEvidence={setSelectedEvidenceId} selectedForCorrection={evidenceIds} onToggleCorrection={(evId,checked)=>setEvidenceIds(prev=>checked?[...prev,evId]:prev.filter(x=>x!==evId))} canReview={canReview}/>
    <Card><CardHeader><CardTitle>Four change sources</CardTitle></CardHeader><CardContent className="space-y-3"><p className="text-xs text-muted-foreground">Git, GitOps, Kubernetes audit and feature flags. Persisted records only; missing source coverage is not evidence of no change.</p><Select aria-label="Change source" value={source} onChange={e=>{setSource(e.target.value);setSelected("");}}><option value="">All sources</option>{sources.map(s=><option key={s}>{s}</option>)}</Select><Select aria-label="Select exact revision" className="block w-full" value={selected} onChange={e=>setSelected(e.target.value)}><option value="">Select a recorded revision</option>{revisions.data?.revisions.map(r=><option key={String(r.id)} value={String(r.id)}>{str(r.external_id)} · {str(r.object_name)} · {str(r.field)}</option>)}</Select>{rev?<Diff item={rev}/>:<p className="text-sm">Select a revision to inspect the exact field change.</p>}</CardContent></Card>
    <Card><CardHeader><CardTitle>Operator review</CardTitle></CardHeader><CardContent className="space-y-3"><label>Telemetry query mode<Select className="block w-full" value={telemetry} onChange={e=>setTelemetry(e.target.value as "fixture"|"live")}><option value="fixture">Fixture evidence</option><option value="live">Live telemetry queries</option></Select></label>{!guided&&<Button disabled={!canReview||disabled||inc.status!=="ATTRIBUTING"} onClick={()=>mutation.mutate("analyze")}>Run bounded analysis</Button>}<label>Review reason / missing evidence<textarea className={inputClass} value={reason} maxLength={1000} onChange={e=>setReason(e.target.value)}/></label><div className="flex flex-wrap gap-2"><Button disabled={!canReview||disabled||inc.status!=="ATTRIBUTING"||!rev||!reason.trim()} onClick={()=>mutation.mutate("confirm")}>Confirm selected revision</Button><Button variant="outline" disabled={!canReview||disabled||inc.status!=="ATTRIBUTING"||!reason.trim()} onClick={()=>mutation.mutate("decline")}>Decline — insufficient evidence</Button>{!guided&&<Button variant="outline" disabled={!canPatch||disabled||inc.status!=="NEEDS_REVIEW"||!reason.trim()} onClick={()=>mutation.mutate("review")}>Return to attribution</Button>}</div>
    <label>Severity override<Select className="block" value={severity} onChange={e=>setSeverity(e.target.value as Severity)}>{severities.map(s=><option key={s}>{s}</option>)}</Select></label><Button variant="outline" disabled={!canPatch||disabled||!reason.trim()} onClick={()=>mutation.mutate("severity")}>Save severity override</Button>
    <div className="border-t border-border pt-3 space-y-2"><p className="text-sm font-medium">Advisory learning correction</p><label>Failure mechanism<input className={inputClass} value={mechanism} maxLength={100} onChange={e=>setMechanism(e.target.value)}/></label><div className="flex gap-2 flex-wrap"><Button variant="outline" disabled={!canReview||disabled||!adjudicated||!reason.trim()||!mechanism.trim()||!rev||!evidenceIds.length} onClick={()=>mutation.mutate("correct")}>Record corrected claim</Button><Button variant="outline" disabled={!canReview||disabled||!adjudicated||!reason.trim()||!mechanism.trim()} onClick={()=>mutation.mutate("abstain")}>Record correction to abstain</Button></div><p className="text-xs text-muted-foreground">Corrections affect future evidence matching only, not existing plans.</p></div>
    {notice&&<p role="status">{notice}</p>}{problem&&<ErrorView {...problem}/>}</CardContent></Card>
    </div></WorkflowStep>
    {guided&&<RecoveryDetail detail={detail} verification={false} guided/>}
    <TechnicalDetails title="Incident audit history"><AuditTimeline events={detail.history} onSelectEvidence={focusEvidence}/></TechnicalDetails>
  </div>;
}

export function IncidentsPage() {
  const { id } = useParams();
  const { token } = useAuth();
  const [severity,setSeverity] = useState<Severity|"">("");
  const [status,setStatus] = useState<IncidentStatus|"">("");
  const incidents = useQuery({queryKey:["incidents",token,severity,status],queryFn:()=>apiClient.getIncidents({severity:severity||undefined,status:status||undefined}),enabled:!!token&&!id});
  const detail = useQuery({queryKey:["incident",token,id],queryFn:()=>apiClient.getIncident(id!),enabled:!!token&&!!id,refetchInterval:q=>q.state.data?.incident.status==="EXECUTING"?5000:15000,refetchIntervalInBackground:false,staleTime:10000});
  if(!token)return <p>Switch to a demo role to connect.</p>;
  if(id)return <div className="space-y-4"><Link to="/incidents" className="text-primary underline">Back to incidents</Link>{detail.data?<><div className="flex items-center justify-between gap-2"><p className="text-xs text-muted-foreground">{detail.isError?"Last recorded state — refresh failed":detail.isFetching?"Refreshing recorded state…":"Recorded incident state"}</p><Button variant="outline" size="sm" disabled={detail.isFetching} onClick={()=>void detail.refetch()}>Refresh incident</Button></div>{detail.isError&&<div role="alert" className="rounded-lg border border-amber-500/40 p-3 text-sm"><p className="font-medium">Could not refresh incident. Your last recorded results are preserved.</p><p>Actions are temporarily disabled until the API reconnects. Use Refresh incident; do not trigger or analyze again.</p></div>}<fieldset disabled={detail.isError} className="min-w-0 border-0 p-0"><IncidentReview key={id} detail={detail.data}/></fieldset></>:<><StateBoundary loading={detail.isLoading} error={errorInfo(detail.error)} empty={!detail.data}>{null}</StateBoundary>{detail.isError&&<div className="space-y-2"><p className="text-sm">The API did not return the incident. This does not mean the analysis failed. Retry the read, not the analysis.</p><Button disabled={detail.isFetching} onClick={()=>void detail.refetch()}>Refresh incident</Button></div>}</>}</div>;
  return <div className="space-y-4"><div className="flex flex-wrap items-center justify-between gap-3"><div><h1 className="text-2xl font-bold tracking-tight gradient-text">Incidents</h1><p className="text-sm text-muted-foreground">Open any incident to complete its recovery in one guided workspace.</p></div><Link to="/scenario-lab" className="rounded-lg border border-primary/50 px-3 py-2 text-sm font-medium text-primary">Start an isolated scenario</Link></div><div className="flex flex-wrap gap-2"><Select aria-label="Severity filter" value={severity} onChange={e=>setSeverity(e.target.value as Severity|"")}><option value="">All severities</option>{severities.map(s=><option key={s}>{s}</option>)}</Select><Select aria-label="Status filter" value={status} onChange={e=>setStatus(e.target.value as IncidentStatus|"")}><option value="">All statuses</option>{statuses.map(s=><option key={s}>{s}</option>)}</Select></div><StateBoundary loading={incidents.isLoading} empty={!incidents.data?.length} error={errorInfo(incidents.error)}><Card><CardContent className="p-3 overflow-x-auto"><Table><TableHeader><TableRow>{["Incident","Service","Severity","Status","Decision"].map(x=><TableHead key={x}>{x}</TableHead>)}</TableRow></TableHeader><TableBody>{incidents.data?.map(i=><TableRow key={i.id}><TableCell><Link className="text-primary underline" to={"/incidents/"+encodeURIComponent(i.id)}>{i.id}</Link><p className="text-xs">{i.summary}</p></TableCell><TableCell>{i.service}</TableCell><TableCell><Badge variant={i.severity==="SEV-1"?"destructive":"outline"}>{i.severity}</Badge></TableCell><TableCell>{i.status}</TableCell><TableCell>{i.decision_state}</TableCell></TableRow>)}</TableBody></Table></CardContent></Card></StateBoundary></div>;
}
