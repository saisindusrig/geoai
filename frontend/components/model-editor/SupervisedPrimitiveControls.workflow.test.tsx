import {act,cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {afterEach,expect,it,vi} from 'vitest';
import Controls from './SupervisedPrimitiveControls';
import {boxComponent} from '@/lib/supervised-primitive';
import type {WorkspaceCommand} from '@/lib/workspace-assistant';
import type {EditableModelEditor} from '@/hooks/useEditableModelEditor';
const api=vi.hoisted(()=>({post:vi.fn()}));vi.mock('@/lib/api',()=>({api}));
afterEach(()=>{cleanup();vi.resetAllMocks();});
function setup(){
 const candidate=boxComponent('column','assistant-column:'+ 'c'.repeat(24),[.3,.4,3],[2,0,1.5]);candidate.quantity={included:false};candidate.metadata={source:'assistant_supervised_primitive',provenance:'user_dimensions_conceptual'};
 const c:WorkspaceCommand={kind:'workspace_action',operation:'prepare_primitive_preview',actionId:'synthetic-control',projectId:91001,projectName:'Synthetic',revisionId:1,documentHash:'synthetic',expiresAt:Date.now()+120000,componentIds:[],candidate,validation:{name:'prepare_primitive_preview',arguments:{}}};
 const e={document:{project_id:91001,components:[]},baseRevision:{id:1},platformPreview:{proposal:c},setPlatformPreview:vi.fn(),applyPrimitivePreview:vi.fn(),save:vi.fn()} as unknown as EditableModelEditor;return {c,e};
}
const ready=(c:WorkspaceCommand)=>act(()=>window.dispatchEvent(new CustomEvent('geoai:workspace-outcome',{detail:{actionId:c.actionId,ok:true}})));
it('requires a renderer receipt and explicit Apply; never invokes Save automatically',async()=>{
 const {c,e}=setup();api.post.mockResolvedValue(c);render(<Controls editor={e}/>);expect(screen.getByRole('button',{name:'Apply column'})).toBeDisabled();ready(c);fireEvent.click(screen.getByRole('button',{name:'Apply column'}));await waitFor(()=>expect(e.applyPrimitivePreview).toHaveBeenCalledOnce());expect(e.save).not.toHaveBeenCalled();
});
it.each(['projectId','revisionId','documentHash','operation'] as const)('rejects mismatched verified %s',async(field)=>{
 const {c,e}=setup();api.post.mockResolvedValue({...c,[field]:field==='projectId'||field==='revisionId'?999:'other'});render(<Controls editor={e}/>);ready(c);fireEvent.click(screen.getByRole('button',{name:'Apply column'}));await screen.findByRole('alert');expect(e.applyPrimitivePreview).not.toHaveBeenCalled();expect(e.save).not.toHaveBeenCalled();
});
it('Cancel wins over an in-flight Apply validation without deleting applied geometry',async()=>{
 const {c,e}=setup();let resolve!:(v:WorkspaceCommand)=>void;api.post.mockReturnValue(new Promise(r=>{resolve=r;}));const h=render(<Controls editor={e}/>);ready(c);fireEvent.click(screen.getByRole('button',{name:'Apply column'}));fireEvent.click(screen.getByRole('button',{name:'Cancel proposal'}));h.rerender(<Controls editor={{...e,platformPreview:null}}/>);await act(async()=>resolve(c));expect(e.applyPrimitivePreview).not.toHaveBeenCalled();expect(e.save).not.toHaveBeenCalled();expect(screen.queryByRole('button',{name:'Apply column'})).toBeNull();
});
