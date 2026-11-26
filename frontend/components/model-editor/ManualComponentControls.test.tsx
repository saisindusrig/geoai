import {cleanup,fireEvent,render,screen} from '@testing-library/react';
import {afterEach,expect,it,vi} from 'vitest';
import ManualComponentControls from './ManualComponentControls';
import type {EditableModelEditor} from '@/hooks/useEditableModelEditor';
afterEach(cleanup);
const editor=(extra={})=>({document:{components:[]},addStructuralComponent:vi.fn(),save:vi.fn(),...extra}) as unknown as EditableModelEditor;
it('uses the existing manual draft operation only after an explicit click, with separate Save',()=>{
 const value=editor(),inspect=vi.fn();render(<ManualComponentControls editor={value} onInspect={inspect}/>);
 expect(value.addStructuralComponent).not.toHaveBeenCalled();
 fireEvent.click(screen.getByRole('button',{name:/Add conceptual column/ ,hidden:true}));
 expect(value.addStructuralComponent).toHaveBeenCalledWith('column');expect(inspect).toHaveBeenCalledOnce();expect(value.save).not.toHaveBeenCalled();
 expect(screen.getByText(/existing box primitives/i)).toBeInTheDocument();
});
it.each(['inspectorPending','loading','saving','saveConflict','saveUnconfirmed','comparison','platformPreview','aiPreview'] as const)('blocks creation while %s is active',field=>{
 const value=editor({[field]:true});render(<ManualComponentControls editor={value} onInspect={()=>{}}/>);
 const button=screen.getByRole('button',{name:/Add conceptual beam/,hidden:true});expect(button).toBeDisabled();fireEvent.click(button);expect(value.addStructuralComponent).not.toHaveBeenCalled();
});
it('does not offer editing protected CAD source',()=>{
 const value=editor({document:{components:[{geometry:{kind:'cad_mesh'}}]}});render(<ManualComponentControls editor={value} onInspect={()=>{}}/>);expect(screen.getByRole('button',{name:/Add conceptual column/,hidden:true})).toBeDisabled();
});
