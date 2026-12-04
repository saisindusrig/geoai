import {render,screen,cleanup,fireEvent} from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import {afterEach,describe,expect,it,vi} from "vitest";
import {PropertiesPanel} from "./PropertiesPanel";
import type {EditableModelEditor} from "@/hooks/useEditableModelEditor";
import type {EditableModelComponent} from "@/lib/types";
afterEach(()=>{cleanup();vi.restoreAllMocks();});
const component:EditableModelComponent={id:"beam",parent_id:null,name:"Test beam",category:"beam",visible:true,locked:false,geometry:{kind:"box",size:[3,.2,.3]},transform:{position:[0,0,1],rotation_deg:[0,0,0],scale:[1,1,1]},material:{name:"Concept steel",color:"#94A3B8",roughness:.5,metalness:0}};
describe("staged inspector edits",()=>{
  it("previews without committing, then applies all fields once",async()=>{
    const update=vi.fn().mockReturnValue(true);const preview=vi.fn();window.addEventListener("geoai:component-preview",preview);
    const editor={selected:component,document:null,updateComponent:update} as unknown as EditableModelEditor;
    const user=userEvent.setup();render(<PropertiesPanel editor={editor}/>);
    await user.clear(screen.getByLabelText("Dimensions · metres X"));await user.type(screen.getByLabelText("Dimensions · metres X"),"4");await user.tab();
    await user.clear(screen.getByLabelText("Position · metres East"));await user.type(screen.getByLabelText("Position · metres East"),"2");await user.tab();
    await user.click(screen.getByRole("button",{name:"Preview"}));expect(update).not.toHaveBeenCalled();expect(preview.mock.lastCall?.[0].detail.geometry.size[0]).toBe(4);
    await user.click(screen.getByRole("button",{name:"Apply"}));expect(update).toHaveBeenCalledTimes(1);expect(Object.keys(update.mock.calls[0][1])).toEqual(["transform","geometry"]);
    window.removeEventListener("geoai:component-preview",preview);
  });
  it("cancel discards pending edits without creating an undo operation",async()=>{
    const update=vi.fn();const user=userEvent.setup();render(<PropertiesPanel editor={{selected:component,document:null,updateComponent:update} as unknown as EditableModelEditor}/>);
    await user.clear(screen.getByLabelText("Dimensions · metres X"));await user.type(screen.getByLabelText("Dimensions · metres X"),"4");await user.tab();
    await user.click(screen.getByRole("button",{name:"Cancel"}));expect(update).not.toHaveBeenCalled();expect(screen.getByLabelText("Dimensions · metres X")).toHaveValue("3");expect(screen.getByRole("button",{name:"Apply"})).toBeDisabled();
  });
  it("blocks a partial Apply with invalid fields and Cancel resets those fields",async()=>{
    const update=vi.fn();const user=userEvent.setup();render(<PropertiesPanel editor={{selected:component,document:null,updateComponent:update} as unknown as EditableModelEditor}/>);
    await user.clear(screen.getByLabelText("Dimensions · metres X"));await user.type(screen.getByLabelText("Dimensions · metres X"),"4");await user.tab();
    await user.clear(screen.getByLabelText("Dimensions · metres Y"));await user.type(screen.getByLabelText("Dimensions · metres Y"),"-1");await user.tab();
    await user.click(screen.getByRole("button",{name:"Apply"}));expect(update).not.toHaveBeenCalled();expect(screen.getByText(/Correct the invalid fields/)).toBeVisible();
    await user.click(screen.getByRole("button",{name:"Cancel"}));expect(screen.getByLabelText("Dimensions · metres Y")).toHaveValue("0.2");expect(screen.getByRole("button",{name:"Apply"})).toBeDisabled();
  });
});
it("assistant Cancel removes only an active matching visual preview without applying", async()=>{
 const update=vi.fn(),preview=vi.fn();const editor={selected:component,document:{project_id:91001,metadata:{},origin:{elevation_m:null}},updateComponent:update,baseRevision:{id:8},dirty:false} as unknown as EditableModelEditor;
 const proposal={projectId:91001,componentId:'beam',revisionId:8,before:[0,0,1],after:[2,0,1],documentHash:'synthetic'};
 window.addEventListener('geoai:component-preview',preview);
 render(<PropertiesPanel editor={editor}/>);
 const {act}=await import('@testing-library/react');
 act(()=>window.dispatchEvent(new CustomEvent('geoai:assistant-preview-ready',{detail:proposal})));
 expect(screen.getByLabelText('Position · metres East')).toHaveValue('2');
 act(()=>window.dispatchEvent(new CustomEvent('geoai:assistant-preview-cancel',{detail:{componentId:'other'}})));
 expect(screen.getByLabelText('Position · metres East')).toHaveValue('2');
 act(()=>window.dispatchEvent(new CustomEvent('geoai:assistant-preview-cancel',{detail:proposal})));
 expect(screen.getByLabelText('Position · metres East')).toHaveValue('0');expect(preview.mock.lastCall?.[0].detail).toBeNull();expect(update).not.toHaveBeenCalled();
 window.removeEventListener('geoai:component-preview',preview);
});
it('does not overwrite manual inspector fields or accept a wrong-project preview',async()=>{
 const {act}=await import('@testing-library/react');const user=userEvent.setup(),update=vi.fn();
 render(<PropertiesPanel editor={{selected:component,document:{project_id:91001,metadata:{},origin:{elevation_m:null}},baseRevision:{id:8},updateComponent:update} as unknown as EditableModelEditor}/>);
 const proposal={projectId:91002,revisionId:8,componentId:'beam',before:[0,0,1],after:[7,0,1],documentHash:'synthetic'};
 act(()=>window.dispatchEvent(new CustomEvent('geoai:assistant-preview-ready',{detail:proposal})));expect(screen.getByLabelText('Position · metres East')).toHaveValue('0');
 await user.clear(screen.getByLabelText('Component name'));await user.type(screen.getByLabelText('Component name'),'Manual draft');
 act(()=>window.dispatchEvent(new CustomEvent('geoai:assistant-preview-ready',{detail:{...proposal,projectId:91001}})));expect(screen.getByLabelText('Component name')).toHaveValue('Manual draft');expect(screen.getByLabelText('Position · metres East')).toHaveValue('0');expect(update).not.toHaveBeenCalled();
});
it('retains the preview when the real editor rejects Apply',async()=>{
 const user=userEvent.setup(),update=vi.fn().mockReturnValue(false);render(<PropertiesPanel editor={{selected:component,document:null,updateComponent:update} as unknown as EditableModelEditor}/>);
 await user.clear(screen.getByLabelText('Component name'));await user.type(screen.getByLabelText('Component name'),'Pending');await user.click(screen.getByRole('button',{name:'Preview'}));await user.click(screen.getByRole('button',{name:'Apply'}));
 expect(screen.getByRole('alert')).toHaveTextContent('Editor did not confirm Apply');expect(screen.getByText('Edit preview · not applied')).toBeVisible();expect(screen.getByLabelText('Component name')).toHaveValue('Pending');
});
it('releases inspector pending when Escape restores the only unconfirmed numeric field',async()=>{
 const user=userEvent.setup(),pending=vi.fn(),update=vi.fn();
 render(<PropertiesPanel editor={{selected:component,document:null,updateComponent:update,setInspectorPending:pending} as unknown as EditableModelEditor}/>);
 const input=screen.getByLabelText('Position · metres East');
 await user.clear(input);await user.type(input,'2.125');expect(pending).toHaveBeenLastCalledWith(true);
 await user.keyboard('{Escape}');expect(input).toHaveValue('0');expect(pending).toHaveBeenLastCalledWith(false);
 await user.tab();expect(update).not.toHaveBeenCalled();expect(screen.getByRole('button',{name:'Apply'})).toBeDisabled();
});
it('releases inspector pending when a numeric field confirms the same value',async()=>{
 const user=userEvent.setup(),pending=vi.fn(),update=vi.fn();
 render(<PropertiesPanel editor={{selected:component,document:null,updateComponent:update,setInspectorPending:pending} as unknown as EditableModelEditor}/>);
 const input=screen.getByLabelText('Dimensions · metres X');await user.clear(input);await user.type(input,'3.000');await user.tab();
 expect(input).toHaveValue('3');expect(pending).toHaveBeenLastCalledWith(false);expect(update).not.toHaveBeenCalled();
 expect(screen.getByRole('button',{name:'Preview'})).toBeDisabled();
});
it('keeps other pending component edits when a numeric field is escaped',async()=>{
 const user=userEvent.setup(),pending=vi.fn(),update=vi.fn();
 render(<PropertiesPanel editor={{selected:component,document:null,updateComponent:update,setInspectorPending:pending} as unknown as EditableModelEditor}/>);
 await user.clear(screen.getByLabelText('Component name'));await user.type(screen.getByLabelText('Component name'),'Retain this name');
 const input=screen.getByLabelText('Dimensions · metres Y');await user.clear(input);await user.type(input,'-1');await user.tab();
 await user.click(input);await user.keyboard('{Escape}');
 expect(input).toHaveValue('0.2');expect(screen.getByLabelText('Component name')).toHaveValue('Retain this name');
 expect(pending).toHaveBeenLastCalledWith(true);expect(update).not.toHaveBeenCalled();
});
it('does not release another numeric field until each pending value is resolved',async()=>{
 const user=userEvent.setup(),pending=vi.fn(),update=vi.fn();
 render(<PropertiesPanel editor={{selected:component,document:null,updateComponent:update,setInspectorPending:pending} as unknown as EditableModelEditor}/>);
 const x=screen.getByLabelText('Dimensions · metres X'),y=screen.getByLabelText('Dimensions · metres Y');
 await user.clear(x);await user.type(x,'-1');await user.tab();
 await user.clear(y);await user.type(y,'-2');await user.keyboard('{Escape}');expect(pending).toHaveBeenLastCalledWith(true);
 await user.click(x);await user.keyboard('{Escape}');expect(pending).toHaveBeenLastCalledWith(false);
 expect(x).toHaveValue('3');expect(y).toHaveValue('0.2');expect(update).not.toHaveBeenCalled();
});
it('blocks virtual Preview and Apply activation while a focused numeric field is unconfirmed',async()=>{
 const user=userEvent.setup(),update=vi.fn().mockReturnValue(true),events=vi.spyOn(window,'dispatchEvent');
 render(<PropertiesPanel editor={{selected:component,document:null,updateComponent:update} as unknown as EditableModelEditor}/>);
 await user.clear(screen.getByLabelText('Component name'));await user.type(screen.getByLabelText('Component name'),'Keep pending name');
 const east=screen.getByLabelText('Position · metres East');await user.clear(east);await user.type(east,'2e');
 expect(east).toHaveAttribute('aria-invalid','false');
 events.mockClear();
 // A virtual click need not blur the input. Guard the actual handler, not only
 // mouse/tab event ordering or an error that is first set by onBlur.
 fireEvent.click(screen.getByRole('button',{name:'Preview'}));
 fireEvent.click(screen.getByRole('button',{name:'Apply'}));
 expect(update).not.toHaveBeenCalled();
 expect(events.mock.calls.filter(([event])=>event.type==='geoai:component-preview'&&(event as CustomEvent).detail)).toHaveLength(0);
 expect(screen.getByRole('alert')).toHaveTextContent(/numeric fields/);
 expect(screen.getByLabelText('Component name')).toHaveValue('Keep pending name');
});
it('withdraws the displayed preview immediately when numeric text changes before blur',async()=>{
 const user=userEvent.setup(),update=vi.fn(),events=vi.spyOn(window,'dispatchEvent');
 render(<PropertiesPanel editor={{selected:component,document:null,updateComponent:update} as unknown as EditableModelEditor}/>);
 const east=screen.getByLabelText('Position · metres East');await user.clear(east);await user.type(east,'2');await user.tab();
 await user.click(screen.getByRole('button',{name:'Preview'}));expect(screen.getByText('Edit preview · not applied')).toBeVisible();
 events.mockClear();await user.clear(screen.getByLabelText('Position · metres East'));await user.type(screen.getByLabelText('Position · metres East'),'3');
 expect(screen.queryByText('Edit preview · not applied')).toBeNull();
 expect(screen.getByText('Unconfirmed numeric fields · not applied')).toBeVisible();
 const previews=events.mock.calls.map(([event])=>event).filter(event=>event.type==='geoai:component-preview') as CustomEvent[];
 expect(previews.at(-1)?.detail).toBeNull();expect(update).not.toHaveBeenCalled();
});
it('enables Preview and Apply immediately onChange for valid numeric input without blur',async()=>{
 const user=userEvent.setup(),update=vi.fn().mockReturnValue(true);
 render(<PropertiesPanel editor={{selected:component,document:null,updateComponent:update} as unknown as EditableModelEditor}/>);
 expect(screen.getByRole('button',{name:'Preview'})).toBeDisabled();
 expect(screen.getByRole('button',{name:'Apply'})).toBeDisabled();
 const east=screen.getByLabelText('Position · metres East');
 await user.clear(east);await user.type(east,'5');
 expect(screen.getByRole('button',{name:'Preview'})).toBeEnabled();
 expect(screen.getByRole('button',{name:'Apply'})).toBeEnabled();
 await user.click(screen.getByRole('button',{name:'Apply'}));
 expect(update).toHaveBeenCalledWith('beam',{transform:{...component.transform,position:[5,0,1]}},'manual_edit');
});
