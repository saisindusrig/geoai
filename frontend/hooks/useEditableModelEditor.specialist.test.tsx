import {act,cleanup,renderHook,waitFor} from '@testing-library/react';
import {afterEach,beforeEach,expect,it,vi} from 'vitest';
import {useEditableModelEditor} from './useEditableModelEditor';
import {documentFromGeometrySpec} from '@/lib/editable-model';
import {syntheticSpecialist,specialistHashes} from '@/lib/specialist-preview.test-fixture';
import type {Project,DesignScenario} from '@/lib/types';
const api=vi.hoisted(()=>({get:vi.fn(),getOptional:vi.fn(),post:vi.fn()}));vi.mock('@/lib/api',()=>({api}));
const project={id:91001,project_type:'building',center_lat:0,center_lng:0} as Project,scenario={id:92001} as DesignScenario;
const source=()=>documentFromGeometrySpec(project,scenario.id,{objects:[{kind:'box',name:'Synthetic original',layer:'column',size:[.3,.4,3],center:[0,0,1.5]}]});
beforeEach(()=>{vi.resetAllMocks();api.get.mockResolvedValue({revisions:[]});api.getOptional.mockResolvedValue({id:1,project_id:project.id,scenario_id:scenario.id,revision_number:1,document:source()});});
afterEach(()=>{cleanup();vi.useRealTimers();});
async function open(){const h=renderHook(({p,s})=>useEditableModelEditor({project:p,scenario:s,localSandbox:false,onSaved:vi.fn()}),{initialProps:{p:project,s:scenario}});await waitFor(()=>expect(h.result.current.baseRevision?.id).toBe(1));return h;}
function deferred<T>(){let resolve!:(v:T)=>void;const promise=new Promise<T>(r=>{resolve=r;});return {resolve,promise};}
async function preview(h:Awaited<ReturnType<typeof open>>,rendered=true){const c=syntheticSpecialist(h.result.current.document!);api.post.mockResolvedValueOnce(c);await act(async()=>{await h.result.current.previewSpecialist('synthetic-proposal',specialistHashes);});if(rendered)act(()=>window.dispatchEvent(new CustomEvent('geoai:specialist-preview-rendered',{detail:{candidateId:c.candidate_id,projectId:c.project_id,scenarioId:c.scenario_id,revisionId:c.source_revision_id,ok:true}})));return c;}
it('generates a temporary candidate without changing draft, revisions or calling Save/build',async()=>{
 const h=await open(),original=h.result.current.document!;const c=await preview(h);expect(h.result.current.document).toBe(original);expect(h.result.current.platformPreview?.document).toEqual(c.candidate_document);expect(h.result.current.dirty).toBe(false);await expect(h.result.current.save()).rejects.toThrow('Apply or cancel');expect(api.post).toHaveBeenCalledOnce();expect(api.post.mock.calls[0][0]).toMatch(/draft-preview$/);
});
it('records approval, revalidates, applies to draft and explicitly saves the exact binding',async()=>{
 const h=await open(),c=await preview(h);api.post.mockResolvedValueOnce({status:'APPROVED'}).mockResolvedValueOnce(c);await act(async()=>{await h.result.current.applySpecialist();});expect(h.result.current.dirty).toBe(true);expect(h.result.current.document).toEqual(c.candidate_document);expect(api.post).toHaveBeenCalledTimes(3);expect(api.post.mock.calls[2][1]).not.toHaveProperty('candidate_id');expect(api.post.mock.calls[2][1].require_approved).toBe(true);
 api.post.mockImplementationOnce((_path,body)=>Promise.resolve({id:2,project_id:project.id,scenario_id:scenario.id,revision_number:2,document:body.document,impact:null}));await act(async()=>{await h.result.current.save();});expect(api.post.mock.calls[3][1].specialist_preview).toEqual(c.binding);expect(h.result.current.savedRevisionId).toBe(2);expect(h.result.current.dirty).toBe(false);
});
it('Reject cancels a preview with no model, history or approval mutation',async()=>{
 const h=await open(),original=h.result.current.document!;await preview(h);act(()=>h.result.current.rejectSpecialist());expect(h.result.current.document).toBe(original);expect(h.result.current.platformPreview).toBeNull();expect(h.result.current.canUndo).toBe(false);expect(api.post).toHaveBeenCalledOnce();
});
it.each(['cancel','edit','project','scenario'] as const)('discards a generation response after %s',async(kind)=>{
 const h=await open(),c=syntheticSpecialist(h.result.current.document!),p=deferred<typeof c>();api.post.mockReturnValueOnce(p.promise);let request!:ReturnType<typeof h.result.current.previewSpecialist>;act(()=>{request=h.result.current.previewSpecialist('synthetic-proposal',specialistHashes);});
 if(kind==='cancel')act(()=>h.result.current.rejectSpecialist());
 if(kind==='edit')act(()=>h.result.current.updateComponent(h.result.current.document!.components[0].id,{name:'Newer draft'}));
 if(kind==='project'||kind==='scenario'){const b={...project,id:kind==='project'?91002:project.id},s={...scenario,id:92002};const doc={...source(),project_id:b.id,scenario_id:s.id};api.getOptional.mockResolvedValue({id:3,project_id:b.id,scenario_id:s.id,revision_number:3,document:doc});h.rerender({p:b,s});await waitFor(()=>expect(h.result.current.baseRevision?.id).toBe(3));}
 await act(async()=>{p.resolve(c);await expect(request).rejects.toThrow(/changed|canceled/);});expect(h.result.current.platformPreview).toBeNull();
});
it('blocks same-tick duplicate Apply and lets Cancel win during approval',async()=>{
 const h=await open();await preview(h);const p=deferred<unknown>();api.post.mockReturnValueOnce(p.promise);let apply!:ReturnType<typeof h.result.current.applySpecialist>;
 await act(async()=>{apply=h.result.current.applySpecialist();await expect(h.result.current.applySpecialist()).rejects.toThrow('busy');});act(()=>h.result.current.rejectSpecialist());await act(async()=>{p.resolve({});await expect(apply).rejects.toThrow(/canceled/);});expect(h.result.current.dirty).toBe(false);expect(api.post).toHaveBeenCalledTimes(2);
});
it('rejects a changed candidate after approval without applying or saving',async()=>{
 const h=await open(),c=await preview(h),other=structuredClone(c);other.candidate_hash='d'.repeat(64);other.binding.candidate_hash=other.candidate_hash;api.post.mockResolvedValueOnce({}).mockResolvedValueOnce(other);await act(async()=>{await expect(h.result.current.applySpecialist()).rejects.toThrow('changed');});expect(h.result.current.dirty).toBe(false);expect(h.result.current.platformPreview).not.toBeNull();
});
it('retains the draft on generation failure and permits explicit recovery',async()=>{
 const h=await open(),original=h.result.current.document;api.post.mockRejectedValueOnce(Error('Unsupported synthetic spec'));await act(async()=>{await expect(h.result.current.previewSpecialist('synthetic-proposal',specialistHashes)).rejects.toThrow('Unsupported');});expect(h.result.current.document).toBe(original);await preview(h);expect(h.result.current.platformPreview).not.toBeNull();
});
it('blocks modified candidates from saving and retains mismatched Save acknowledgments',async()=>{
 const h=await open(),c=await preview(h);api.post.mockResolvedValueOnce({}).mockResolvedValueOnce(c);await act(async()=>{await h.result.current.applySpecialist();});act(()=>h.result.current.updateComponent(h.result.current.document!.components[0].id,{name:'Changed after Apply'}));await expect(h.result.current.save()).rejects.toThrow('changed after Apply');expect(api.post).toHaveBeenCalledTimes(3);
 act(()=>h.result.current.undo());api.post.mockResolvedValueOnce({id:2,project_id:project.id,scenario_id:scenario.id,revision_number:2,document:source()});await act(async()=>{await expect(h.result.current.save()).rejects.toThrow('did not confirm');});expect(h.result.current.dirty).toBe(true);expect(h.result.current.saveUnconfirmed).toBe(true);
});
it('expires a temporary candidate without applying it',async()=>{
 const h=await open();vi.useFakeTimers();await preview(h);act(()=>vi.advanceTimersByTime(120001));expect(h.result.current.platformPreview).toBeNull();expect(h.result.current.dirty).toBe(false);
});
it('requires exact renderer identity before Apply and rejects a failed rendering receipt',async()=>{
 const h=await open(),c=await preview(h,false);expect(h.result.current.specialistPreviewReady).toBe(false);await expect(h.result.current.applySpecialist()).rejects.toThrow('not rendered');
 const receipt={candidateId:c.candidate_id,projectId:c.project_id,scenarioId:c.scenario_id,revisionId:c.source_revision_id,ok:true};act(()=>window.dispatchEvent(new CustomEvent('geoai:specialist-preview-rendered',{detail:{...receipt,projectId:999}})));expect(h.result.current.specialistPreviewReady).toBe(false);
 act(()=>window.dispatchEvent(new CustomEvent('geoai:specialist-preview-rendered',{detail:receipt})));expect(h.result.current.specialistPreviewReady).toBe(true);
 act(()=>window.dispatchEvent(new CustomEvent('geoai:specialist-preview-rendered',{detail:{...receipt,ok:false}})));expect(h.result.current.specialistPreviewReady).toBe(false);expect(api.post).toHaveBeenCalledOnce();
});
it('rejects replay after Apply and Undo, while allowing the reviewed candidate to be redone and saved',async()=>{
 const h=await open(),c=await preview(h);api.post.mockResolvedValueOnce({}).mockResolvedValueOnce(c);await act(async()=>{await h.result.current.applySpecialist();});act(()=>h.result.current.undo());api.post.mockResolvedValueOnce(c);await act(async()=>{await expect(h.result.current.previewSpecialist('synthetic-proposal',specialistHashes)).rejects.toThrow('already applied');});expect(h.result.current.document?.components).toHaveLength(1);act(()=>h.result.current.redo());api.post.mockImplementationOnce((_path,body)=>Promise.resolve({id:2,project_id:project.id,scenario_id:scenario.id,revision_number:2,document:body.document}));await act(async()=>{await h.result.current.save();});expect(api.post.mock.lastCall?.[1].specialist_preview).toEqual(c.binding);
});
it('does not trap ordinary manual work after the entire candidate was undone',async()=>{
 const h=await open(),c=await preview(h);api.post.mockResolvedValueOnce({}).mockResolvedValueOnce(c);await act(async()=>{await h.result.current.applySpecialist();});act(()=>h.result.current.undo());act(()=>h.result.current.updateComponent(h.result.current.document!.components[0].id,{name:'Independent manual work'}));api.post.mockImplementationOnce((_path,body)=>Promise.resolve({id:2,project_id:project.id,scenario_id:scenario.id,revision_number:2,document:body.document}));await act(async()=>{await h.result.current.save();});expect(api.post.mock.lastCall?.[1]).not.toHaveProperty('specialist_preview');expect(h.result.current.savedRevisionId).toBe(2);
});
