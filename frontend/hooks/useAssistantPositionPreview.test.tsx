import {act,cleanup,renderHook} from '@testing-library/react';
import {afterEach,expect,it,vi} from 'vitest';
import {useAssistantPositionPreview} from './useAssistantPositionPreview';
import type {EditableModelEditor} from './useEditableModelEditor';
const api=vi.hoisted(()=>({post:vi.fn()}));vi.mock('@/lib/api',()=>({api}));
afterEach(()=>{cleanup();vi.resetAllMocks();vi.useRealTimers();document.body.innerHTML='';});
const proposal={projectId:91001,revisionId:1,componentId:'synthetic',documentHash:'synthetic-hash',before:[0,0,1],after:[2,0,1]};
const editor=()=>({document:{project_id:91001,scenario_id:2,components:[{id:'synthetic',visible:true,locked:false,transform:{position:[0,0,1]}}]},baseRevision:{id:1},selectedIds:[],selectMany:vi.fn()} as unknown as EditableModelEditor);
function pending(){let resolve!:(v:unknown)=>void;api.post.mockReturnValue(new Promise(r=>{resolve=r;}));return ()=>resolve({project:{stale:false,documentHash:'synthetic-hash'}});}
const send=()=>act(()=>{window.dispatchEvent(new CustomEvent('geoai:assistant-position-preview',{detail:proposal}));});
it('delivers a verified position to the inspector only, without applying or saving',async()=>{
 vi.useFakeTimers();document.body.innerHTML='<div aria-label="Component edit form" data-component-id="synthetic"></div>';
 const done=pending(),e=editor(),open=vi.fn(),ready=vi.fn();window.addEventListener('geoai:assistant-preview-ready',ready);
 renderHook(()=>useAssistantPositionPreview(e,91001,open));send();await act(async()=>done());act(()=>vi.advanceTimersByTime(50));
 expect(open).toHaveBeenCalledOnce();expect(e.selectMany).toHaveBeenCalledWith(['synthetic']);expect(ready).toHaveBeenCalledOnce();expect(api.post).toHaveBeenCalledOnce();window.removeEventListener('geoai:assistant-preview-ready',ready);
});
it.each(['draft','scenario','inspector','saving','revision'] as const)('drops a late response after %s changes',async(kind)=>{
 const done=pending(),e=editor(),open=vi.fn();const h=renderHook(({value})=>useAssistantPositionPreview(value,91001,open),{initialProps:{value:e}});send();
 const next={...e,...(kind==='draft'?{dirty:true}:kind==='scenario'?{document:{...e.document!,scenario_id:3}}:kind==='inspector'?{inspectorPending:true}:kind==='saving'?{saving:true}:{baseRevision:{...e.baseRevision!,id:2}})};
 h.rerender({value:next});await act(async()=>done());expect(open).not.toHaveBeenCalled();expect(e.selectMany).not.toHaveBeenCalled();
});
it('cancel prevents a pending response from reopening the inspector',async()=>{
 const done=pending(),e=editor(),open=vi.fn();renderHook(()=>useAssistantPositionPreview(e,91001,open));send();act(()=>window.dispatchEvent(new CustomEvent('geoai:assistant-preview-cancel',{detail:proposal})));await act(async()=>done());expect(open).not.toHaveBeenCalled();
});
it('unmount clears pending delivery',async()=>{
 const done=pending(),e=editor(),open=vi.fn(),h=renderHook(()=>useAssistantPositionPreview(e,91001,open));send();h.unmount();await act(async()=>done());expect(open).not.toHaveBeenCalled();
});
it('rejects mismatched source hashes without selecting geometry',async()=>{
 api.post.mockResolvedValue({project:{stale:false,documentHash:'other'}});const e=editor(),open=vi.fn();renderHook(()=>useAssistantPositionPreview(e,91001,open));await act(async()=>send());expect(open).not.toHaveBeenCalled();expect(e.selectMany).not.toHaveBeenCalled();
});
