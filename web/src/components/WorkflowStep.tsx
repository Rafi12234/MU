import type { ReactNode } from "react";

export function WorkflowStep({number,title,active,done=false,children,summary}:{
  number:number;title:string;active:boolean;done?:boolean;children:ReactNode;summary?:string;
}) {
  return <details open={active} className={`rounded-xl border bg-card/60 ${active?"border-primary/70":"border-border"}`}>
    <summary className="cursor-pointer list-none p-4 flex items-center gap-3 [&::-webkit-details-marker]:hidden">
      <span className={`flex size-8 shrink-0 items-center justify-center rounded-full text-sm font-bold ${done?"bg-primary/20 text-primary":active?"bg-primary text-primary-foreground":"bg-muted text-muted-foreground"}`}>{done?"✓":number}</span>
      <span className="flex-1 min-w-0"><span className="block font-semibold">{title}</span>{summary&&<span className="block text-xs text-muted-foreground mt-1">{summary}</span>}</span>
      <span className="text-xs text-muted-foreground shrink-0">{active?"Current step":done?"Complete":"Pending"} · ▾</span>
    </summary>
    <div className="px-3 pb-3 sm:px-4 sm:pb-4 space-y-3">{children}</div>
  </details>;
}
export function TechnicalDetails({title="Technical details",children}:{title?:string;children:ReactNode}) {
  return <details className="rounded-lg border border-border p-3">
    <summary className="cursor-pointer text-sm font-medium text-muted-foreground">{title}</summary>
    <div className="space-y-3 pt-3">{children}</div>
  </details>;
}
