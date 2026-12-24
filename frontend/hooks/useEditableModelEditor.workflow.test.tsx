import { act, cleanup, renderHook, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useEditableModelEditor } from "./useEditableModelEditor";
import { documentFromGeometrySpec } from "@/lib/editable-model";
import {boxComponent} from '@/lib/supervised-primitive';
import type {WorkspaceCommand} from '@/lib/workspace-assistant';
import type { DesignScenario, Project } from "@/lib/types";

// Newly constructed synthetic display geometry; no historical JSON or records.
const api = vi.hoisted(() => ({ get: vi.fn(), getOptional: vi.fn(), post: vi.fn() }));
vi.mock("@/lib/api", () => ({ api }));
const p = { id: 91001, project_type: "building", center_lat: 0, center_lng: 0 } as Project;
const s = { id: 92001 } as DesignScenario;
const doc = (project=p, scenario=s) => documentFromGeometrySpec(project, scenario.id, { objects: [{ kind: "box", name: "SYNTHETIC column", layer: "column", size: [.3,.4,3], center: [0,0,1.5] }] });
const revision = (project=p, scenario=s, id=1, document=doc(project,scenario)) => ({ id, project_id: project.id, scenario_id: scenario.id, revision_number:id, source:"manual_edit", document, impact:null, created_at:"2026-10-26T00:00:00Z" });
function deferred<T>() { let resolve!: (v:T)=>void; let reject!: (e:unknown)=>void; const promise=new Promise<T>((a,b)=>{resolve=a;reject=b;}); return {promise,resolve,reject}; }
beforeEach(() => { vi.clearAllMocks();sessionStorage.clear(); api.getOptional.mockResolvedValue(revision()); api.get.mockImplementation((path:string)=>{
  const match=path.match(/^\/api\/projects\/(\d+)\/scenarios\/(\d+)\/model-revisions$/);
  return Promise.resolve({revisions:match?[revision({...p,id:Number(match[1])},{...s,id:Number(match[2])})]:[]});
}); });
afterEach(() => { cleanup(); vi.restoreAllMocks(); });
const open = async (onSaved=vi.fn()) => {
  const hook=renderHook(({project,scenario})=>useEditableModelEditor({project,scenario,localSandbox:false,onSaved}),{initialProps:{project:p,scenario:s}});
  await waitFor(()=>expect(hook.result.current.baseRevision?.id).toBe(1)); return hook;
};
const edit = (hook: Awaited<ReturnType<typeof open>>, name="Draft") => act(()=>hook.result.current.updateComponent(hook.result.current.document!.components[0].id,{name}));

describe("synthetic remote editor workflow; mocked persistence", () => {
  it("keeps draft edits across metadata refresh without reloading",async()=>{
    const h=await open(); edit(h); const draft=h.result.current.document;
    h.rerender({project:{...p,name:"Refreshed"},scenario:{...s,name:"Refreshed"}});
    expect(h.result.current.document).toEqual(draft); expect(h.result.current.dirty).toBe(true);
    expect(api.getOptional).toHaveBeenCalledTimes(1);
  });
  it("previews without persistence, blocks Save and requires explicit Apply",async()=>{
    const h=await open(); const source=h.result.current.document!; const candidate=structuredClone(source); candidate.components[0].name="Proposed";
    act(()=>h.result.current.setPlatformPreview({source,document:candidate}));
    expect(h.result.current.document).toEqual(source); expect(h.result.current.dirty).toBe(false);
    await expect(h.result.current.save()).rejects.toThrow("Apply or cancel"); expect(api.post).not.toHaveBeenCalled();
    act(()=>h.result.current.commit(candidate)); expect(h.result.current.dirty).toBe(true); expect(h.result.current.platformPreview).toBeNull();
    expect(api.post).not.toHaveBeenCalled();
  });
  it("cancels a preview without changing the draft or undo history",async()=>{
    const h=await open(); const source=h.result.current.document!;
    act(()=>h.result.current.setPlatformPreview({source,document:structuredClone(source)}));
    act(()=>h.result.current.setPlatformPreview(null));
    expect(h.result.current.document).toEqual(source); expect(h.result.current.canUndo).toBe(false); expect(api.post).not.toHaveBeenCalled();
  });
  it("saves the snapshot with its precondition and clears dirty only after confirmation",async()=>{
    const h=await open(); edit(h); const pending=deferred<ReturnType<typeof revision>>(); api.post.mockReturnValue(pending.promise);
    let save!: ReturnType<typeof h.result.current.save>;
    act(()=>{save=h.result.current.save();}); expect(h.result.current.saving).toBe(true); expect(h.result.current.dirty).toBe(true);
    const sent=api.post.mock.calls[0][1]; expect(sent.base_revision_id).toBe(1); expect(sent.document.components[0].name).toBe("Draft");
    await act(async()=>{pending.resolve(revision(p,s,2,sent.document)); await save;});
    expect(h.result.current.savedRevisionId).toBe(2); expect(h.result.current.dirty).toBe(false); expect(h.result.current.saving).toBe(false);
  });
  it("preserves edits made during a save and advances their base revision",async()=>{
    const h=await open(); edit(h,"Sent"); const pending=deferred<ReturnType<typeof revision>>(); api.post.mockReturnValue(pending.promise);
    let save!: ReturnType<typeof h.result.current.save>; act(()=>{save=h.result.current.save();});
    const sent=api.post.mock.calls[0][1].document; edit(h,"Newer draft");
    await act(async()=>{pending.resolve(revision(p,s,2,sent));await save;});
    expect(h.result.current.document!.components[0].name).toBe("Newer draft"); expect(h.result.current.dirty).toBe(true);
    expect(h.result.current.baseRevision?.id).toBe(2); expect(h.result.current.savedRevisionId).toBeNull();
  });
  it("rejects duplicate Save calls even in the same render tick",async()=>{
    const h=await open(); edit(h); const pending=deferred<ReturnType<typeof revision>>(); api.post.mockReturnValue(pending.promise);
    let save!: ReturnType<typeof h.result.current.save>;
    await act(async()=>{save=h.result.current.save(); await expect(h.result.current.save()).rejects.toThrow("already in progress");});
    expect(api.post).toHaveBeenCalledTimes(1);
    await act(async()=>{pending.resolve(revision(p,s,2,api.post.mock.calls[0][1].document));await save;});
  });
  it("retains a rejected draft and exposes a retryable error",async()=>{
    const h=await open(); edit(h); const draft=h.result.current.document; api.post.mockRejectedValue(Error("Unavailable"));
    await act(async()=>{await expect(h.result.current.save()).rejects.toThrow("Unavailable");});
    expect(h.result.current.document).toEqual(draft); expect(h.result.current.dirty).toBe(true); expect(h.result.current.saveError).toBe("Unavailable");
  });
  it("retains conflicts and requires explicit confirmed reload before retry",async()=>{
    const h=await open(); edit(h); api.post.mockRejectedValue(Object.assign(Error("Revision changed"),{status:409}));
    await act(async()=>{await expect(h.result.current.save()).rejects.toThrow("Revision changed");});
    expect(h.result.current.saveConflict).toBe(true);
    await expect(h.result.current.save()).rejects.toThrow("Revision conflict"); expect(api.post).toHaveBeenCalledTimes(1);
    vi.spyOn(window,"confirm").mockReturnValue(false); act(()=>h.result.current.retryModelLoad()); expect(h.result.current.dirty).toBe(true);
    vi.mocked(window.confirm).mockReturnValue(true); api.getOptional.mockResolvedValue(revision(p,s,3));
    act(()=>h.result.current.retryModelLoad()); await waitFor(()=>expect(h.result.current.baseRevision?.id).toBe(3));
    expect(h.result.current.dirty).toBe(false); expect(h.result.current.saveConflict).toBe(false);
  });
  it("does not report failed Save when only the post-save refresh fails",async()=>{
    const h=await open(vi.fn().mockRejectedValue(Error("Refresh failed"))); edit(h);
    api.post.mockImplementation((_path,body)=>Promise.resolve(revision(p,s,2,body.document)));
    await act(async()=>{await h.result.current.save();});
    expect(h.result.current.savedRevisionId).toBe(2); expect(h.result.current.dirty).toBe(false); expect(h.result.current.saveError).toBeNull();
    expect(h.result.current.refreshWarning).toMatch(/Revision saved/);
  });
  it("rejects wrong-project save acknowledgements without losing edits",async()=>{
    const h=await open(); edit(h); api.post.mockResolvedValue(revision({...p,id:91002},s,2));
    await act(async()=>{await expect(h.result.current.save()).rejects.toThrow("did not confirm");});
    expect(h.result.current.dirty).toBe(true); expect(h.result.current.baseRevision?.id).toBe(1); expect(h.result.current.savedRevisionId).toBeNull();
  });
  it("ignores a save completing after a project switch",async()=>{
    const h=await open(); edit(h); const pending=deferred<ReturnType<typeof revision>>(); api.post.mockReturnValue(pending.promise);
    let save!: ReturnType<typeof h.result.current.save>; act(()=>{save=h.result.current.save();});
    const b={...p,id:91002}, bs={...s,id:92002}; api.getOptional.mockResolvedValue(revision(b,bs,5));
    h.rerender({project:b,scenario:bs}); await waitFor(()=>expect(h.result.current.baseRevision?.id).toBe(5));
    await act(async()=>{pending.resolve(revision(p,s,2));await expect(save).rejects.toThrow("active project changed");});
    expect(h.result.current.document?.project_id).toBe(b.id); expect(h.result.current.baseRevision?.id).toBe(5); expect(h.result.current.saveError).toBeNull();
  });
  it("ignores late loads from the previous project",async()=>{
    const pending=deferred<ReturnType<typeof revision>>(); api.getOptional.mockReturnValueOnce(pending.promise);
    const h=renderHook(({project,scenario})=>useEditableModelEditor({project,scenario,localSandbox:false,onSaved:vi.fn()}),{initialProps:{project:p,scenario:s}});
    const b={...p,id:91002}, bs={...s,id:92002}; api.getOptional.mockResolvedValue(revision(b,bs,5));
    h.rerender({project:b,scenario:bs}); await waitFor(()=>expect(h.result.current.baseRevision?.id).toBe(5));
    await act(async()=>{pending.resolve(revision());}); expect(h.result.current.document?.project_id).toBe(b.id);
  });
  it("does not accept a mismatched saved document or generated substitute on failure",async()=>{
    api.getOptional.mockResolvedValue(revision({...p,id:91002}));
    const h=renderHook(()=>useEditableModelEditor({project:p,scenario:s,localSandbox:false,onSaved:vi.fn()}));
    await waitFor(()=>expect(h.result.current.loadError).toMatch(/identity/)); expect(h.result.current.document).toBeNull();
  });
  it("rejects a history list belonging to a different project",async()=>{
    api.get.mockResolvedValue({revisions:[revision({...p,id:91002})]});
    const h=renderHook(()=>useEditableModelEditor({project:p,scenario:s,localSandbox:false,onSaved:vi.fn()}));
    await waitFor(()=>expect(h.result.current.loadError).toMatch(/history identity/));expect(h.result.current.document).toBeNull();
  });
  it("rejects invalid transforms and wrong-scope commits without dirtying the model",async()=>{
    const h=await open(); const current=h.result.current.document!;
    act(()=>h.result.current.updateComponent(current.components[0].id,{transform:{...current.components[0].transform,scale:[0,1,1]}}));
    expect(h.result.current.dirty).toBe(false); expect(h.result.current.editError).toMatch(/greater than zero/);
    act(()=>{expect(h.result.current.commit({...current,project_id:91002})).toBe(false);}); expect(h.result.current.dirty).toBe(false);
  });
  it("ignores a pending AI proposal after editing or changing revision scope",async()=>{
    const h=await open(); const pending=deferred<unknown>(); api.post.mockReturnValue(pending.promise);
    let request!: ReturnType<typeof h.result.current.previewAiEdit>; act(()=>{request=h.result.current.previewAiEdit("SYNTHETIC position proposal");});
    edit(h);
    await act(async()=>{pending.resolve({base_revision_id:1,candidate_document:doc(),patch:[],warnings:[],validation_errors:[]}); await expect(request).rejects.toThrow(/changed/);});
    expect(h.result.current.aiPreview).toBeNull();
  });
  it("requires Apply for an AI preview and then Save as a separate action",async()=>{
    const h=await open(); const candidate=doc(); candidate.components[0].name="Proposed position";
    api.post.mockResolvedValue({base_revision_id:1,candidate_document:candidate,patch:[{component_id:candidate.components[0].id,changes:{name:"Proposed position"}}],warnings:[],validation_errors:[],impact_preview:null});
    await act(async()=>{await h.result.current.previewAiEdit("SYNTHETIC proposal");}); expect(h.result.current.dirty).toBe(false);
    await expect(h.result.current.save()).rejects.toThrow("Apply or cancel");
    act(()=>h.result.current.acceptAiPreview()); expect(h.result.current.document).toEqual(candidate); expect(h.result.current.dirty).toBe(true);
    expect(api.post).toHaveBeenCalledTimes(1);
  });
  it("guards reload and link navigation when a draft exists",async()=>{
    const h=await open(); edit(h); const event=new Event("beforeunload",{cancelable:true}); window.dispatchEvent(event); expect(event.defaultPrevented).toBe(true);
  });
  it("reopens the accepted saved document through a fresh server read",async()=>{
    const h=await open();edit(h,"Saved synthetic state");const saved=revision(p,s,2,h.result.current.document!);api.post.mockResolvedValue(saved);
    await act(async()=>{await h.result.current.save();});h.unmount();api.getOptional.mockResolvedValue(saved);
    const reopened=renderHook(()=>useEditableModelEditor({project:p,scenario:s,localSandbox:false,onSaved:vi.fn()}));
    await waitFor(()=>expect(reopened.result.current.baseRevision?.id).toBe(2));
    expect(reopened.result.current.document?.components[0].name).toBe("Saved synthetic state");expect(reopened.result.current.dirty).toBe(false);
  });
  it("invalidates old AI responses and obsolete edit callbacks on project changes",async()=>{
    const h=await open();const oldCommit=h.result.current.commit,oldSave=h.result.current.save;
    const pending=deferred<unknown>();api.post.mockReturnValue(pending.promise);
    let request!: ReturnType<typeof h.result.current.previewAiEdit>;act(()=>{request=h.result.current.previewAiEdit("SYNTHETIC proposal");});
    const b={...p,id:91002},bs={...s,id:92002};api.getOptional.mockResolvedValue(revision(b,bs,5));h.rerender({project:b,scenario:bs});
    await waitFor(()=>expect(h.result.current.baseRevision?.id).toBe(5));
    await act(async()=>{pending.resolve({base_revision_id:1,candidate_document:doc()});await expect(request).rejects.toThrow(/changed/);});
    act(()=>{expect(oldCommit(doc())).toBe(false);});await expect(oldSave()).rejects.toThrow("scope changed");
    expect(h.result.current.document?.project_id).toBe(b.id);expect(h.result.current.aiPreview).toBeNull();
  });
  it("undoes Apply to the clean base and redoes it as unsaved work",async()=>{
    const h=await open();edit(h);act(()=>h.result.current.undo());expect(h.result.current.dirty).toBe(false);
    act(()=>h.result.current.redo());expect(h.result.current.dirty).toBe(true);expect(api.post).not.toHaveBeenCalled();
  });
  it("rejects delayed draft validation after another edit",async()=>{
    const h=await open();const pending=deferred<unknown>();api.post.mockReturnValue(pending.promise);
    let request!: ReturnType<typeof h.result.current.validateDraft>;act(()=>{request=h.result.current.validateDraft();});edit(h);
    await act(async()=>{pending.resolve({passed:true,violations:[]});await expect(request).rejects.toThrow("Draft changed");});
    expect(h.result.current.layoutValidation).toBeNull();
  });
  it("keeps accepted AI provenance on the separate explicit Save request",async()=>{
    const h=await open();const candidate=doc();candidate.components[0].name="Accepted synthetic proposal";
    api.post.mockResolvedValueOnce({base_revision_id:1,candidate_document:candidate,patch:[{component_id:candidate.components[0].id,changes:{name:candidate.components[0].name}}],validation_errors:[],warnings:[],impact_preview:null});
    await act(async()=>{await h.result.current.previewAiEdit("SYNTHETIC proposal");});act(()=>h.result.current.acceptAiPreview());
    api.post.mockResolvedValueOnce(revision(p,s,2,candidate));await act(async()=>{await h.result.current.save();});
    expect(api.post.mock.calls[1][1].source).toBe("ai_edit");
  });
  it("blocks Save and navigation for unapplied inspector fields without dirtying saved geometry",async()=>{
    const h=await open();act(()=>{h.result.current.select(h.result.current.document!.components[0].id);h.result.current.setInspectorPending(true);});
    await expect(h.result.current.save()).rejects.toThrow("pending component");expect(api.post).not.toHaveBeenCalled();expect(h.result.current.dirty).toBe(false);
    const unload=new Event("beforeunload",{cancelable:true});window.dispatchEvent(unload);expect(unload.defaultPrevented).toBe(true);
    vi.spyOn(window,"confirm").mockReturnValue(false);act(()=>h.result.current.select(null));expect(h.result.current.selectedIds).toHaveLength(1);
    act(()=>h.result.current.setInspectorPending(false));act(()=>h.result.current.select(null));expect(h.result.current.selectedIds).toEqual([]);
  });
  const preview=(source:ReturnType<typeof doc>)=>{const candidate=structuredClone(source);candidate.components[0].transform.position[0]=2;return {base_revision_id:1,candidate_document:candidate,patch:[{component_id:candidate.components[0].id,changes:{transform:candidate.components[0].transform}}],warnings:[],validation_errors:[],impact_preview:null};};
  it.each(['undeclared','locked','metadata','invalid','malformed'] as const)('rejects %s AI content without touching the draft',async(kind)=>{
    const h=await open(),source=h.result.current.document!,value=preview(source);
    if(kind==='undeclared')value.candidate_document.components[0].name='Undeclared';
    if(kind==='locked') { source.components[0].locked=true;value.candidate_document.components[0].locked=true; }
    if(kind==='metadata')value.candidate_document.metadata={...value.candidate_document.metadata,forged_approval:true};
    if(kind==='invalid')value.candidate_document.components[0].transform.scale=[0,1,1];
    api.post.mockResolvedValue(kind==='malformed'?{}:value);
    await act(async()=>{await expect(h.result.current.previewAiEdit('SYNTHETIC')).rejects.toThrow();});
    expect(h.result.current.document).toBe(source);expect(h.result.current.dirty).toBe(false);expect(h.result.current.aiPreview).toBeNull();
  });
  it('cancel invalidates an in-flight proposal and allows an explicit new request',async()=>{
    const h=await open(),source=h.result.current.document!,pending=deferred<unknown>();api.post.mockReturnValueOnce(pending.promise);
    let request!:ReturnType<typeof h.result.current.previewAiEdit>;act(()=>{request=h.result.current.previewAiEdit('SYNTHETIC');});act(()=>h.result.current.rejectAiPreview());
    await act(async()=>{pending.resolve(preview(source));await expect(request).rejects.toThrow(/changed/);});expect(h.result.current.aiPreview).toBeNull();
    api.post.mockResolvedValueOnce(preview(source));await act(async()=>{await h.result.current.previewAiEdit('SYNTHETIC retry');});expect(h.result.current.aiPreview).not.toBeNull();
  });
  it('consumes Apply synchronously and rejects duplicate or canceled callbacks',async()=>{
    const h=await open();api.post.mockResolvedValue(preview(h.result.current.document!));await act(async()=>{await h.result.current.previewAiEdit('SYNTHETIC');});
    const apply=h.result.current.acceptAiPreview;act(()=>{expect(apply()).toBe(true);expect(apply()).toBe(false);});
    expect(h.result.current.dirty).toBe(true);act(()=>h.result.current.undo());expect(h.result.current.dirty).toBe(false);expect(h.result.current.canUndo).toBe(false);
  });
  it('does not apply over pending inspector values and preserves a failed-save AI draft',async()=>{
    const h=await open();api.post.mockResolvedValueOnce(preview(h.result.current.document!));await act(async()=>{await h.result.current.previewAiEdit('SYNTHETIC');});
    act(()=>h.result.current.setInspectorPending(true));act(()=>{expect(h.result.current.acceptAiPreview()).toBe(false);});expect(h.result.current.dirty).toBe(false);
    act(()=>h.result.current.setInspectorPending(false));act(()=>{expect(h.result.current.acceptAiPreview()).toBe(true);});const draft=h.result.current.document;
    api.post.mockRejectedValueOnce(Error('Synthetic save failure'));await act(async()=>{await expect(h.result.current.save()).rejects.toThrow('Synthetic save failure');});expect(h.result.current.document).toBe(draft);expect(h.result.current.dirty).toBe(true);
  });
  it('rejects a candidate mutated after review and never accepts its impact as verified evidence',async()=>{
    const h=await open();api.post.mockResolvedValueOnce(preview(h.result.current.document!));await act(async()=>{await h.result.current.previewAiEdit('SYNTHETIC');});
    h.result.current.aiPreview!.candidate_document.components[0].transform.position[0]=99;
    act(()=>{expect(h.result.current.acceptAiPreview()).toBe(false);});expect(h.result.current.dirty).toBe(false);
  });
  it('previews a synthetic primitive, consumes Apply once and saves only by a separate action',async()=>{
    const h=await open(),source=h.result.current.document!,candidate=boxComponent('column','assistant-column:'+ 'a'.repeat(24),[.3,.4,3],[2,0,1.5]);candidate.quantity={included:false};candidate.metadata={source:'assistant_supervised_primitive',provenance:'user_dimensions_conceptual'};
    const command:WorkspaceCommand={kind:'workspace_action',operation:'prepare_primitive_preview',actionId:'synthetic-primitive-action',projectId:p.id,projectName:'Synthetic',revisionId:1,documentHash:'synthetic',expiresAt:Date.now()+120000,componentIds:[],candidate,validation:{name:'prepare_primitive_preview',arguments:{}}};
    act(()=>h.result.current.stagePrimitivePreview(command));expect(h.result.current.document).toBe(source);expect(h.result.current.dirty).toBe(false);expect(api.post).not.toHaveBeenCalled();
    const apply=h.result.current.applyPrimitivePreview;act(()=>{apply(command.actionId);expect(()=>apply(command.actionId)).toThrow();});expect(h.result.current.document!.components).toHaveLength(2);expect(api.post).not.toHaveBeenCalled();
    api.post.mockImplementation((_path,body)=>Promise.resolve(revision(p,s,2,body.document)));await act(async()=>{await h.result.current.save();});expect(h.result.current.savedRevisionId).toBe(2);expect(api.post.mock.calls[0][1].source).toBe('ai_edit');
  });
  it('canceling a primitive preserves the model and rejects replay',async()=>{
    const h=await open(),source=h.result.current.document!,candidate=boxComponent('column','assistant-column:'+ 'b'.repeat(24),[.3,.4,3],[2,0,1.5]);candidate.quantity={included:false};candidate.metadata={source:'assistant_supervised_primitive',provenance:'user_dimensions_conceptual'};
    const command:WorkspaceCommand={kind:'workspace_action',operation:'prepare_primitive_preview',actionId:'synthetic-cancel-action',projectId:p.id,projectName:'Synthetic',revisionId:1,documentHash:'synthetic',expiresAt:Date.now()+120000,componentIds:[],candidate,validation:{name:'prepare_primitive_preview',arguments:{}}};
    act(()=>h.result.current.stagePrimitivePreview(command));act(()=>h.result.current.setPlatformPreview(null));expect(h.result.current.document).toBe(source);expect(h.result.current.canUndo).toBe(false);
    expect(()=>h.result.current.stagePrimitivePreview(command)).toThrow('replay');expect(api.post).not.toHaveBeenCalled();
  });
  it.each(['geometry','origin','metadata','units','missing component'] as const)('retains the submitted draft when Save acknowledges different %s',async(kind)=>{
    const h=await open();edit(h,'Submitted synthetic draft');const draft=h.result.current.document!,other=structuredClone(draft);
    if(kind==='geometry'&&other.components[0].geometry.kind==='box')other.components[0].geometry.size[0]=99;
    if(kind==='origin')other.origin.lng=1;
    if(kind==='metadata')other.metadata={...other.metadata,server_substitution:'synthetic'};
    if(kind==='units')Object.assign(other,{units:'imperial'});
    if(kind==='missing component')other.components=[];
    api.post.mockResolvedValueOnce(revision(p,s,2,other));
    await act(async()=>{await expect(h.result.current.save()).rejects.toThrow(/did not confirm/);});
    expect(h.result.current.document).toBe(draft);expect(h.result.current.dirty).toBe(true);expect(h.result.current.baseRevision?.id).toBe(1);expect(h.result.current.savedRevisionId).toBeNull();
    expect(h.result.current.saveUnconfirmed).toBe(true);await expect(h.result.current.save()).rejects.toThrow('Previous Save is unconfirmed');expect(api.post).toHaveBeenCalledOnce();
  });
  it('accepts equal saved JSON with reordered keys without changing the submitted values',async()=>{
    const h=await open();edit(h);const draft=h.result.current.document!,reordered=Object.fromEntries(Object.entries(draft).reverse()) as typeof draft;api.post.mockResolvedValueOnce(revision(p,s,2,reordered));
    await act(async()=>{await h.result.current.save();});expect(h.result.current.savedRevisionId).toBe(2);expect(h.result.current.saveUnconfirmed).toBe(false);expect(h.result.current.dirty).toBe(false);
  });
  it('keeps newer edits if a concurrent save acknowledges different model content',async()=>{
    const h=await open();edit(h,'Sent');const pending=deferred<ReturnType<typeof revision>>();api.post.mockReturnValueOnce(pending.promise);let save!:ReturnType<typeof h.result.current.save>;act(()=>{save=h.result.current.save();});edit(h,'Newer unsaved work');const latest=h.result.current.document;
    await act(async()=>{pending.resolve(revision(p,s,2));await expect(save).rejects.toThrow(/did not confirm/);});expect(h.result.current.document).toBe(latest);expect(h.result.current.baseRevision?.id).toBe(1);expect(h.result.current.saveUnconfirmed).toBe(true);
  });
  it('requires explicit reload confirmation to recover from an unconfirmed save',async()=>{
    const h=await open();edit(h);api.post.mockResolvedValueOnce(revision());await act(async()=>{await expect(h.result.current.save()).rejects.toThrow(/did not confirm/);});const draft=h.result.current.document;
    vi.spyOn(window,'confirm').mockReturnValue(false);act(()=>h.result.current.retryModelLoad());expect(h.result.current.document).toBe(draft);expect(h.result.current.saveUnconfirmed).toBe(true);
    vi.mocked(window.confirm).mockReturnValue(true);api.getOptional.mockResolvedValue(revision(p,s,3));act(()=>h.result.current.retryModelLoad());await waitFor(()=>expect(h.result.current.baseRevision?.id).toBe(3));expect(h.result.current.saveUnconfirmed).toBe(false);expect(h.result.current.dirty).toBe(false);
  });
  it('rejects a response whose revision number does not advance the saved base',async()=>{
    const h=await open();edit(h);api.post.mockResolvedValueOnce({...revision(p,s,2,h.result.current.document!),revision_number:1});await act(async()=>{await expect(h.result.current.save()).rejects.toThrow(/did not confirm/);});expect(h.result.current.savedRevisionId).toBeNull();expect(h.result.current.saveUnconfirmed).toBe(true);
  });
  it('does not treat Undo as resolution of an unconfirmed save or request another AI proposal',async()=>{
    const h=await open();edit(h);api.post.mockResolvedValueOnce(revision());await act(async()=>{await expect(h.result.current.save()).rejects.toThrow(/did not confirm/);});act(()=>h.result.current.undo());expect(h.result.current.dirty).toBe(false);expect(h.result.current.saveUnconfirmed).toBe(true);await expect(h.result.current.previewAiEdit('SYNTHETIC')).rejects.toThrow('resolve other operations');expect(api.post).toHaveBeenCalledOnce();
  });
  it('fails closed when saved studio snapshots omit independent_verification or bim_qa',async()=>{
    const { useProjectStore } = await import('@/stores/projectStore');
    useProjectStore.getState().resetStudioState();
    const d = doc();
    d.metadata = {
      ...(d.metadata ?? {}),
      studios: {
        structural: {
          readiness_state: 'DETAILED',
          owner_summary: { title: 'Snapshot' },
        },
      },
    };
    api.getOptional.mockResolvedValueOnce(revision(p, s, 1, d));
    const h = await open();
    expect(h.result.current.baseRevision?.id).toBe(1);
    const st = useProjectStore.getState().studioResults.structural;
    expect(st).toBeDefined();
    expect(st?.independent_verification.passed).toBe(false);
    expect(st?.bim_qa.passed).toBe(false);
  });
});
