"use client";
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import type { EditableModelEditor } from "@/hooks/useEditableModelEditor";
import { compareDocuments } from "@/lib/revision-comparison";

export default function RevisionsPanel({ editor }: { editor: EditableModelEditor }) {
  // Scope local selections, errors and in-flight reads to this workspace only.
  return <ScopedRevisionsPanel key={`${editor.document?.project_id}:${editor.document?.scenario_id}`} editor={editor}/>;
}
function ScopedRevisionsPanel({ editor }: { editor: EditableModelEditor }) {
  const [chosen, setChosen] = useState<{ older?: number; newer?: number }>({});
  const [shown, setShown] = useState<{older:number;newer:number}|null>(null);
  const [error, setError] = useState<string|null>(null);
  const [busy, setBusy] = useState(false);
  const latest = useRef(editor), sequence = useRef(0), alive = useRef(true);
  useLayoutEffect(()=>{latest.current=editor;},[editor]);
  useEffect(()=>{alive.current=true;return()=>{alive.current=false;};},[]);
  const available = (id?:number) => editor.revisions.some(r=>r.id===id);
  const newer = available(chosen.newer) ? chosen.newer! : available(editor.baseRevision?.id) ? editor.baseRevision!.id : editor.revisions[0]?.id ?? 0;
  const older = available(chosen.older) ? chosen.older! : editor.revisions.find(r=>r.id!==newer)?.id ?? newer;
  const pending = editor.dirty || editor.inspectorPending || !!editor.platformPreview || !!editor.aiPreview;
  const run = async (restoreId?:number) => {
    const source=latest.current, request=++sequence.current;
    if (source.loading || source.saving || source.loadError) return;
    if (restoreId !== undefined && (source.dirty || source.inspectorPending || source.platformPreview || source.aiPreview)) { setError("Save or explicitly discard pending changes before restoring a revision."); return; }
    const scopeCurrent=()=>alive.current&&request===sequence.current&&latest.current.document?.project_id===source.document?.project_id&&latest.current.document?.scenario_id===source.document?.scenario_id&&latest.current.baseRevision?.id===source.baseRevision?.id;
    setBusy(true);setError(null);
    try {
      if(restoreId!==undefined){
        const document=await source.revisionDocument(restoreId), current=latest.current;
        if(!scopeCurrent())return;
        if(current.document!==source.document||current.dirty||current.inspectorPending||current.platformPreview||current.aiPreview||current.saving)throw Error("The working draft changed while reading history. Nothing restored.");
        if(!current.commit(document))throw Error("The editor rejected the restore. Current draft retained.");
        current.setComparison(null);
      }else{
        const [previous,current]=await Promise.all([source.revisionDocument(older),source.revisionDocument(newer)]);
        if(!scopeCurrent())return;
        if(latest.current.document!==source.document||latest.current.inspectorPending||latest.current.platformPreview||latest.current.aiPreview)throw Error("The workspace changed while comparing. Request the comparison again.");
        latest.current.setComparison({previous,current,mode:"overlay"});setShown({older,newer});
      }
    }catch(reason){if(scopeCurrent())setError(reason instanceof Error?reason.message:"Revision request failed.");}
    finally{if(alive.current&&request===sequence.current)setBusy(false);}
  };
  const differences=editor.comparison?compareDocuments(editor.comparison.previous,editor.comparison.current):[];
  return <div className="space-y-3 p-3" aria-label="Revision history">
    <p className="text-[11px] text-muted-foreground">Saved revision comparison · metres / local ENU. Previews and unsaved edits are excluded. Restoring changes only the working draft; a separate Save creates a new revision.</p>
    <p role="status" className="text-xs">{editor.loading?"Loading revision history…":editor.baseRevision?`Active saved revision v${editor.baseRevision.revision_number} · ID ${editor.baseRevision.id}`:"No active saved revision"}{editor.dirty?" · unsaved draft present":""}</p>
    {error&&<p role="alert" className="text-xs text-amber-200">{error}</p>}
    {editor.saveConflict&&<p className="text-xs text-amber-200">Revision conflict: retain and review your draft before explicitly reloading the latest saved revision.</p>}
    <div className="grid grid-cols-2 gap-2">{([["Revision A",older,"older"],["Revision B",newer,"newer"]] as const).map(([label,value,key])=><label key={key} className="text-[10px]">{label}<select aria-label={label} disabled={busy||editor.loading} className="mt-1 h-8 w-full border border-border bg-background" value={value} onChange={event=>setChosen(c=>({...c,[key]:Number(event.target.value)}))}>{editor.revisions.map(r=><option key={r.id} value={r.id}>v{r.revision_number} · ID {r.id}</option>)}</select></label>)}</div>
    <Button size="sm" disabled={busy||editor.loading||editor.saving||!older||!newer||older===newer||!!editor.platformPreview||!!editor.aiPreview||editor.inspectorPending} onClick={()=>void run()}>Compare saved revisions</Button>
    {editor.comparison&&<>
      <p className="text-xs">{shown?`Saved revision IDs ${shown.older} → ${shown.newer}`:"Saved revision comparison"}</p>
      <div className="flex gap-2">{(["previous","current","overlay"] as const).map(mode=><button key={mode} type="button" aria-pressed={editor.comparison?.mode===mode} className="text-[10px] capitalize text-primary" onClick={()=>editor.setComparison({...editor.comparison!,mode})}>{mode}</button>)}<button type="button" className="ml-auto text-[10px]" onClick={()=>editor.setComparison(null)}>Close compare</button></div>
      <p className="text-[10px] text-muted-foreground">{differences.filter(x=>x.status==="ADDED").length} added · {differences.filter(x=>x.status==="REMOVED").length} removed · {differences.filter(x=>x.status==="MODIFIED").length} modified</p>
      {JSON.stringify(editor.comparison.previous.origin)!==JSON.stringify(editor.comparison.current.origin)&&<p className="text-xs">Document origin / placement differs. Component deltas use local coordinates.</p>}
      {differences.filter(x=>x.status!=="UNCHANGED").map(x=><div key={x.id} className="border-b border-white/10 py-2 text-[10px]"><button type="button" disabled={!editor.document?.components.some(c=>c.id===x.id&&c.visible)} onClick={()=>editor.select(x.id)}>{x.name} · {x.status}</button>{x.changes.length>0&&<p>{x.changes.join(" · ")}</p>}{x.position&&<p>Δ East / North / Up: {x.position.map(v=>v.toFixed(3)).join(" / ")} m · Δ rotation: {x.rotation?.map(v=>v.toFixed(2)).join(" / ")}° · Δ scale: {x.scale?.map(v=>v.toFixed(3)).join(" / ")} (unitless)</p>}</div>)}
    </>}
    {editor.revisions.map(r=><div key={r.id} className="border-l border-white/15 py-2 pl-3"><p className="text-xs">v{r.revision_number} · ID {r.id} · {r.source.replaceAll("_"," ")}{r.id===editor.baseRevision?.id&&" · ACTIVE"}</p><p className="text-[10px] text-muted-foreground">{new Date(r.created_at).toLocaleString()}</p><button type="button" disabled={busy} className="text-[10px] text-primary" onClick={()=>setChosen(c=>({...c,older:r.id}))}>Use v{r.revision_number} as previous</button><button type="button" disabled={busy||pending||editor.loading||editor.saving||editor.saveConflict} className="ml-3 text-[10px] text-muted-foreground" onClick={()=>void run(r.id)}>Restore v{r.revision_number} to draft</button></div>)}
    {!editor.loading&&!editor.revisions.length&&<p className="text-xs">No saved revisions available. Save an accepted draft to begin history.</p>}
  </div>;
}
