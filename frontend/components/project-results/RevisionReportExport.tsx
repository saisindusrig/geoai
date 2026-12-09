"use client";
import { useEffect, useMemo, useRef, useState } from "react";
import { api } from "@/lib/api";
import { downloadFile } from "@/lib/download";
import { reportPath, type ReportIdentity } from "@/lib/report-export";
import type { ModelRevision } from "@/lib/types";
import ProtectedPdfPreview from "./ProtectedPdfPreview";
import { Button } from "@/components/ui/button";

export default function RevisionReportExport({projectId,scenarioId}:{projectId:number;scenarioId:number|null}){
  const [mode,setMode]=useState<"latest_saved"|"exact_revision">("exact_revision");
  const [list,setList]=useState<{key:string;revisions:ModelRevision[];error?:string}|null>(null);
  const [selected,setSelected]=useState<{key:string;id:number}|null>(null);
  const [version,setVersion]=useState(0),[busy,setBusy]=useState(false),[message,setMessage]=useState("");
  const [preview,setPreview]=useState<string|null>(null);
  const key=`${projectId}:${scenarioId}:${version}`;
  const operation=useRef<{controller:AbortController;key:string}|null>(null);
  useEffect(()=>{
    let alive=true;
    if(scenarioId)void api.get<{revisions:ModelRevision[]}>(`/api/projects/${projectId}/scenarios/${scenarioId}/model-revisions`).then(value=>{
      if(!Array.isArray(value.revisions)||value.revisions.some(r=>r.project_id!==projectId||r.scenario_id!==scenarioId||!Number.isSafeInteger(r.id)||r.id<=0||r.id>2147483647||!Number.isSafeInteger(r.revision_number)||r.revision_number<=0))throw Error("Revision list identity is invalid.");
      if(alive)setList({key,revisions:value.revisions});
    }).catch(()=>{if(alive)setList({key,revisions:[],error:"Saved revisions could not be loaded. No latest-revision substitute will be used."});});
    return()=>{alive=false;};
  },[projectId,scenarioId,key]);
  const revisions=list?.key===key?list.revisions:[];
  const revisionId=selected?.key===key&&revisions.some(r=>r.id===selected.id)?selected.id:null;
  const identity=useMemo<ReportIdentity|undefined>(()=>scenarioId&&revisionId?{projectId,scenarioId,revisionId}:undefined,[projectId,scenarioId,revisionId]);
  const path=mode==="latest_saved"?reportPath(projectId,mode):identity?reportPath(projectId,mode,identity):null;
  useEffect(()=>{
    let alive=true;
    queueMicrotask(()=>{if(alive&&!operation.current){setBusy(false);setMessage("");setPreview(null);}});
    return()=>{alive=false;operation.current?.controller.abort();operation.current=null;};
  },[path,key]);
  const cancel=()=>{operation.current?.controller.abort();operation.current=null;setBusy(false);setPreview(null);setMessage("Export cancelled. No further report will be delivered by this operation.");};
  const download=async()=>{
    if(!path||operation.current)return;
    const current={controller:new AbortController(),key};operation.current=current;setBusy(true);setMessage("Preparing requested PDF…");
    try{await downloadFile(path,`project-${projectId}-${mode}${mode==="exact_revision"&&revisionId?`-revision-${revisionId}`:""}.pdf`,current.controller.signal,mode==="exact_revision"?identity:undefined);if(operation.current===current)setMessage("Requested PDF prepared. Review its scope and evidence; this is not engineering approval.");}
    catch(reason){if(operation.current===current)setMessage(reason instanceof Error?reason.message:"Report export failed. Retry explicitly.");}
    finally{if(operation.current===current){operation.current=null;setBusy(false);}}
  };
  return <section aria-label="Revision-bound PDF export" className="rounded-xl border border-border bg-card p-4 sm:p-5 space-y-3 shadow-sm">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <div>
        <h2 className="text-sm font-semibold text-foreground">PDF report source</h2>
        <p className="mt-0.5 text-xs text-muted-foreground">Project {projectId} · selected scenario {scenarioId??"none"}. Unsaved edits and previews are excluded.</p>
      </div>
      {mode==="exact_revision" && <Button type="button" variant="outline" size="sm" onClick={()=>setVersion(v=>v+1)}>Refresh saved revisions</Button>}
    </div>
    <div className="grid gap-3 sm:grid-cols-2">
      <label className="flex flex-col gap-1.5 text-xs font-medium text-foreground">Report scope<select aria-label="PDF report scope" value={mode} onChange={e=>setMode(e.target.value as typeof mode)} className="h-9 w-full rounded-lg border border-border bg-card px-3 py-1.5 leading-normal text-xs font-normal text-foreground focus:border-primary focus:outline-none"><option value="exact_revision">Exact saved model revision — limited record</option><option value="latest_saved">Latest saved project planning state</option></select></label>
      {mode==="exact_revision" && <label className="flex flex-col gap-1.5 text-xs font-medium text-foreground">Saved model revision<select aria-label="PDF saved revision" value={revisionId??""} onChange={e=>setSelected(e.target.value?{key,id:Number(e.target.value)}:null)} className="h-9 w-full rounded-lg border border-border bg-card px-3 py-1.5 leading-normal text-xs font-normal text-foreground focus:border-primary focus:outline-none"><option value="">Select an exact saved revision</option>{revisions.map(r=><option key={r.id} value={r.id}>v{r.revision_number} · ID {r.id}</option>)}</select></label>}
    </div>
    {mode==="exact_revision"?<><p className="text-xs text-muted-foreground">Saved geometry, inputs and provenance only. Historical calculations, BOQ, site analysis and engineering approval are not snapshotted with this revision and are excluded.</p>
      {!scenarioId?<p className="text-xs text-muted-foreground">Select a saved scenario first.</p>:list?.key!==key?<p role="status" className="text-xs text-muted-foreground">Loading saved revisions…</p>:list.error?<p role="alert" className="text-xs text-destructive">{list.error}</p>:!revisions.length?<p className="text-xs text-muted-foreground">No saved model revisions available.</p>:null}
    </>:<p className="text-xs text-muted-foreground">Uses the latest completed scenario at request time, which may differ from the selected scenario. Not an exact model-revision or atomic engineering snapshot.</p>}
    <div className="flex flex-wrap gap-2 pt-1"><Button disabled={!path||busy} aria-busy={busy} onClick={()=>void download()}>{busy?"Preparing PDF…":"Download selected PDF"}</Button><Button variant="outline" disabled={!path||busy} onClick={()=>setPreview(path)}>Preview selected PDF</Button>{(busy||preview)&&<Button variant="secondary" onClick={cancel}>Cancel PDF export / preview</Button>}</div>
    {message&&<p role="status" className="text-xs text-foreground-secondary">{message}</p>}
    {preview&&preview===path&&<ProtectedPdfPreview key={path} path={path} identity={mode==="exact_revision"?identity:undefined}/>}
  </section>;
}
