import {cleanup,fireEvent,render,screen} from '@testing-library/react';
import {afterEach,expect,it,vi} from 'vitest';
import AiEditReview from './AiEditReview';
import type {EditableModelEditor} from '@/hooks/useEditableModelEditor';
import {syntheticSpecialist} from '@/lib/specialist-preview.test-fixture';
import {documentFromGeometrySpec} from '@/lib/editable-model';
import type {Project} from '@/lib/types';
afterEach(cleanup);
const editor=()=>({document:{project_id:91001,scenario_id:92001,components:[{id:'synthetic',name:'Synthetic column',transform:{position:[0,0,1],scale:[1,1,1],rotation_deg:[0,0,0]}}]},aiStatus:'Proposal validated for preview · explicit Apply required',aiPreview:{base_revision_id:1,patch:[{component_id:'synthetic',changes:{transform:{position:[2,0,1],scale:[1,1,1],rotation_deg:[0,0,0]}}}],warnings:['Synthetic display values only'],validation_errors:[]},acceptAiPreview:vi.fn(),rejectAiPreview:vi.fn(),save:vi.fn()} as unknown as EditableModelEditor);
it('shows source and actual before/after data, then requests Apply without Save',()=>{
 const e=editor();render(<AiEditReview editor={e}/>);expect(screen.getByText(/Project 91001 · scenario 92001 · saved revision 1/)).toBeVisible();expect(screen.getByText(/transform:/)).toHaveTextContent('"position":[2,0,1]');fireEvent.click(screen.getByRole('button',{name:'Apply proposal to draft'}));expect(e.acceptAiPreview).toHaveBeenCalledOnce();expect(e.save).not.toHaveBeenCalled();
});
it.each(['inspectorPending','saving','dirty','comparison','platformPreview'] as const)('blocks Apply during %s',field=>{
 const e={...editor(),[field]:true} as unknown as EditableModelEditor;render(<AiEditReview editor={e}/>);expect(screen.getByRole('button',{name:'Apply proposal to draft'})).toBeDisabled();fireEvent.click(screen.getByRole('button',{name:'Cancel proposal'}));expect(e.rejectAiPreview).toHaveBeenCalledOnce();expect(e.acceptAiPreview).not.toHaveBeenCalled();
});
it('allows cancellation while a proposal request is pending',()=>{
 const e={...editor(),aiPreview:null,aiStatus:'Requesting proposal · no draft changes'};render(<AiEditReview editor={e}/>);fireEvent.click(screen.getByRole('button',{name:'Cancel proposal request'}));expect(e.rejectAiPreview).toHaveBeenCalledOnce();expect(e.save).not.toHaveBeenCalled();
});
it('requires explicit candidate review before requesting approval and Apply, never Save',()=>{
 const doc=documentFromGeometrySpec({id:91001,project_type:'building',center_lat:0,center_lng:0} as Project,92001,{objects:[{kind:'box',name:'SYNTHETIC original',layer:'column',size:[.3,.4,3],center:[0,0,1.5]}]}),c=syntheticSpecialist(doc),apply=vi.fn().mockResolvedValue(true),save=vi.fn(),reject=vi.fn();
 const e={...editor(),aiPreview:null,platformPreview:{specialist:c},specialistPreviewReady:true,applySpecialist:apply,rejectSpecialist:reject,save} as unknown as EditableModelEditor;render(<AiEditReview editor={e}/>);const button=screen.getByRole('button',{name:'Approve concept and Apply to draft'});expect(button).toBeDisabled();expect(screen.getByText(/centre ENU/)).toHaveTextContent('5, 0, 1.5');fireEvent.click(screen.getByRole('checkbox'));fireEvent.click(button);expect(apply).toHaveBeenCalledOnce();expect(save).not.toHaveBeenCalled();fireEvent.click(screen.getByRole('button',{name:'Reject preview'}));expect(reject).toHaveBeenCalledOnce();
});
