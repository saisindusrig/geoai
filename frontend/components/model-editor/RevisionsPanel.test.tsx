import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import RevisionsPanel from "./RevisionsPanel";
import { documentFromGeometrySpec } from "@/lib/editable-model";
import type { EditableModelEditor } from "@/hooks/useEditableModelEditor";
import type { Project } from "@/lib/types";
const doc=documentFromGeometrySpec({id:91001,project_type:"building",center_lat:0,center_lng:0} as Project,92001,{objects:[{kind:"box",name:"SYNTHETIC beam",layer:"beam",size:[3,.3,.4],center:[0,0,1]}]});
const revisions=[2,1].map(id=>({id,revision_number:id,project_id:91001,scenario_id:92001,source:"manual_edit",created_at:"2026-10-26T00:00:00Z"}));
const editor=()=>({document:structuredClone(doc),baseRevision:revisions[0],revisions,dirty:false,inspectorPending:false,saving:false,loading:false,loadError:null,aiPreview:null,platformPreview:null,comparison:null,saveConflict:false,revisionDocument:vi.fn().mockResolvedValue(structuredClone(doc)),setComparison:vi.fn(),commit:vi.fn().mockReturnValue(true),select:vi.fn()} as unknown as EditableModelEditor);
afterEach(()=>{cleanup();vi.restoreAllMocks();});
it("populates selectors after history arrives and identifies the active revision",()=>{
  const e=editor(),view=render(<RevisionsPanel editor={{...e,revisions:[],baseRevision:null}}/>);
  expect(screen.getByText(/No saved revisions available/)).toBeInTheDocument();view.rerender(<RevisionsPanel editor={e}/>);
  expect(screen.getByLabelText("Revision A")).toHaveValue("1");expect(screen.getByLabelText("Revision B")).toHaveValue("2");
  expect(screen.getByRole("status")).toHaveTextContent("Active saved revision v2 · ID 2");
});
it("loads exact saved IDs for comparison without changing the draft",async()=>{
  const e=editor();render(<RevisionsPanel editor={e}/>);fireEvent.click(screen.getByRole("button",{name:"Compare saved revisions"}));
  await waitFor(()=>expect(e.setComparison).toHaveBeenCalledWith(expect.objectContaining({mode:"overlay"})));
  expect(e.revisionDocument).toHaveBeenNthCalledWith(1,1);expect(e.revisionDocument).toHaveBeenNthCalledWith(2,2);expect(e.commit).not.toHaveBeenCalled();
});
it("restores only to the draft through the existing editor transaction",async()=>{
  const e=editor();render(<RevisionsPanel editor={e}/>);fireEvent.click(screen.getByRole("button",{name:"Restore v1 to draft"}));
  await waitFor(()=>expect(e.commit).toHaveBeenCalledExactlyOnceWith(doc));expect(screen.getByText(/separate Save creates a new revision/)).toBeInTheDocument();
});
it("does not overwrite edits made while a historical revision loads",async()=>{
  const e=editor();let finish!:(v:typeof doc)=>void;vi.mocked(e.revisionDocument).mockReturnValue(new Promise(r=>{finish=r;}));
  const view=render(<RevisionsPanel editor={e}/>);fireEvent.click(screen.getByRole("button",{name:"Restore v1 to draft"}));
  view.rerender(<RevisionsPanel editor={{...e,document:structuredClone(doc),dirty:true}}/>);
  await act(async()=>finish(doc));expect(e.commit).not.toHaveBeenCalled();expect(screen.getByRole("alert")).toHaveTextContent("working draft changed");
});
it("rejects failed historical reads without replacing the draft",async()=>{
  const e=editor();vi.mocked(e.revisionDocument).mockRejectedValue(Error("Revision unavailable"));render(<RevisionsPanel editor={e}/>);
  fireEvent.click(screen.getByRole("button",{name:"Compare saved revisions"}));await screen.findByRole("alert");expect(e.setComparison).not.toHaveBeenCalled();expect(e.commit).not.toHaveBeenCalled();
});
it("disables restore while a conflict or pending inspector work exists",()=>{
  const e=editor();render(<RevisionsPanel editor={{...e,inspectorPending:true,saveConflict:true}}/>);
  expect(screen.getByRole("button",{name:"Restore v1 to draft"})).toBeDisabled();expect(screen.getByRole("button",{name:"Compare saved revisions"})).toBeDisabled();
});
it("ignores comparison results after project context changes",async()=>{
  const e=editor();let finish!:(v:typeof doc)=>void;vi.mocked(e.revisionDocument).mockReturnValue(new Promise(r=>{finish=r;}));
  const view=render(<RevisionsPanel editor={e}/>);fireEvent.click(screen.getByRole("button",{name:"Compare saved revisions"}));
  view.rerender(<RevisionsPanel editor={{...e,document:{...doc,project_id:91002}}}/>);await act(async()=>finish(doc));expect(e.setComparison).not.toHaveBeenCalled();
});
it("allows the new project to compare without waiting for a previous project's stalled read",async()=>{
 const e=editor();let finish!:(v:typeof doc)=>void;vi.mocked(e.revisionDocument).mockReturnValue(new Promise(r=>{finish=r;}));
 const view=render(<RevisionsPanel editor={e}/>);fireEvent.click(screen.getByRole("button",{name:"Compare saved revisions"}));
 const next={...editor(),document:{...doc,project_id:91002},baseRevision:{...e.baseRevision!,project_id:91002},revisions:e.revisions.map(r=>({...r,project_id:91002}))};
 view.rerender(<RevisionsPanel editor={next}/>);expect(screen.getByRole("button",{name:"Compare saved revisions"})).toBeEnabled();fireEvent.click(screen.getByRole("button",{name:"Compare saved revisions"}));
 await waitFor(()=>expect(next.setComparison).toHaveBeenCalledOnce());await act(async()=>finish(doc));expect(e.setComparison).not.toHaveBeenCalled();
});
it("labels non-position changes and disables selecting absent historical objects",()=>{
  const e=editor(),current=structuredClone(doc);current.components[0].name="Renamed";current.components[0].transform.rotation_deg=[10,20,0];
  render(<RevisionsPanel editor={{...e,document:{...doc,components:[]},comparison:{previous:doc,current,mode:"overlay"}}}/>);
  expect(screen.getByText("Name · Transform")).toBeInTheDocument();expect(screen.getByText(/10.00 \/ 20.00/)).toBeInTheDocument();
  expect(screen.getByRole("button",{name:"Renamed · MODIFIED"})).toBeDisabled();
});
it("shows no modified components for an exact saved comparison with reordered JSON keys",()=>{
  const e=editor(),current=structuredClone(doc);
  const original=current.components[0];
  current.components[0]=Object.fromEntries(Object.entries(original).reverse()) as typeof original;
  if(original.geometry.kind==='box')current.components[0].geometry={size:[...original.geometry.size],kind:'box'};
  current.components[0].transform={scale:[...original.transform.scale],rotation_deg:[...original.transform.rotation_deg],position:[...original.transform.position]};
  render(<RevisionsPanel editor={{...e,comparison:{previous:doc,current,mode:'overlay'}}}/>);
  expect(screen.getByText('0 added · 0 removed · 0 modified')).toBeInTheDocument();
  expect(screen.queryByRole('button',{name:/MODIFIED/})).toBeNull();
  expect(e.commit).not.toHaveBeenCalled();
});
