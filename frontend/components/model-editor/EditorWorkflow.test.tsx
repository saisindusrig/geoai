import { useEffect, useState } from "react";
import { act, cleanup, render, screen, waitFor, fireEvent } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { useEditableModelEditor } from "@/hooks/useEditableModelEditor";
import { documentFromGeometrySpec } from "@/lib/editable-model";
import { PropertiesPanel } from "./PropertiesPanel";
import EditorSaveStatus from "./EditorSaveStatus";
import SceneLayersPanel from "./SceneLayersPanel";
import {componentDisplayName} from '@/lib/component-presentation';
import type { Project, DesignScenario, EditableModelDocument, EditableModelComponent } from "@/lib/types";
const mocks=vi.hoisted(()=>({get:vi.fn(),getOptional:vi.fn(),post:vi.fn()}));
vi.mock("@/lib/api",()=>({api:mocks}));
const project={id:91001,project_type:"building",center_lat:0,center_lng:0} as Project,scenario={id:92001} as DesignScenario;
const initial=documentFromGeometrySpec(project,scenario.id,{objects:[{kind:"box",name:"SYNTHETIC column",layer:"column",size:[.3,.4,3],center:[0,0,1.5]}]});
function Workflow(){
  const editor=useEditableModelEditor({project,scenario,localSandbox:false,onSaved:async()=>{}});
  const id=editor.document?.components[0]?.id;
  const select=editor.select;
  useEffect(()=>{if(id)select(id);},[id,select]);
  return <><EditorSaveStatus editor={editor}/><PropertiesPanel editor={editor}/><button disabled={!editor.dirty||editor.inspectorPending||editor.saving||editor.saveUnconfirmed} onClick={()=>{void editor.save().catch(()=>{});}}>Save model</button></>;
}
beforeEach(()=>{vi.clearAllMocks();mocks.get.mockResolvedValue({revisions:[]});mocks.getOptional.mockResolvedValue({id:1,project_id:project.id,scenario_id:scenario.id,revision_number:1,document:structuredClone(initial)});mocks.post.mockImplementation((_path,body)=>Promise.resolve({id:2,project_id:project.id,scenario_id:scenario.id,revision_number:2,document:body.document,impact:null}));});
afterEach(()=>{cleanup();vi.restoreAllMocks();});
it("connects field draft, Preview, Apply and separate confirmed Save with no preview writes",async()=>{
  const user=userEvent.setup();render(<Workflow/>);await screen.findByLabelText("Component name");
  const input=screen.getByLabelText("Dimensions · metres X");await user.clear(input);await user.type(input,"0.6");await user.tab();
  expect(screen.getByRole("button",{name:"Save model"})).toBeDisabled();
  await user.click(screen.getByRole("button",{name:"Preview"}));expect(mocks.post).not.toHaveBeenCalled();
  await user.click(screen.getByRole("button",{name:"Apply"}));
  await waitFor(()=>expect(screen.getByRole("button",{name:"Save model"})).toBeEnabled());
  expect(screen.getByLabelText("Dimensions · metres X")).toHaveValue("0.6");expect(mocks.post).not.toHaveBeenCalled();
  await user.click(screen.getByRole("button",{name:"Save model"}));
  await screen.findByText("Saved in revision 2");expect(mocks.post).toHaveBeenCalledTimes(1);expect(mocks.post.mock.calls[0][1].base_revision_id).toBe(1);
  expect(screen.getByRole("button",{name:"Save model"})).toBeDisabled();
});
it("cancels unapplied invalid fields without saving or changing accepted geometry",async()=>{
  const user=userEvent.setup();render(<Workflow/>);await screen.findByLabelText("Component name");
  const input=screen.getByLabelText("Dimensions · metres X");await user.clear(input);await user.type(input,"-1");await user.tab();
  expect(screen.getByRole("button",{name:"Save model"})).toBeDisabled();
  await user.click(screen.getByRole("button",{name:"Cancel"}));expect(screen.getByLabelText("Dimensions · metres X")).toHaveValue("0.3");
  expect(mocks.post).not.toHaveBeenCalled();expect(screen.queryByText(/Pending component changes/)).not.toBeInTheDocument();
});
it('applies a synthetic AI position preview only to the draft, then saves its provenance explicitly',async()=>{
 const user=userEvent.setup();render(<Workflow/>);await screen.findByLabelText('Component name');
 // The real position bridge hands off after inspector mount. Flush its passive
 // effects before simulating that internal handoff, rather than racing mount.
 await act(async()=>{await Promise.resolve();});
 const c=initial.components[0];act(()=>window.dispatchEvent(new CustomEvent('geoai:assistant-preview-ready',{detail:{projectId:project.id,revisionId:1,componentId:c.id,documentHash:'synthetic',before:c.transform.position,after:[2,0,1.5]}})));
 expect(screen.getByText('Edit preview · not applied')).toBeVisible();expect(mocks.post).not.toHaveBeenCalled();expect(screen.getByRole('button',{name:'Save model'})).toBeDisabled();
 await user.click(screen.getByRole('button',{name:'Apply'}));await waitFor(()=>expect(screen.getByRole('button',{name:'Save model'})).toBeEnabled());expect(mocks.post).not.toHaveBeenCalled();await user.click(screen.getByRole('button',{name:'Save model'}));await screen.findByText('Saved in revision 2');expect(mocks.post.mock.calls[0][1].source).toBe('ai_edit');expect(mocks.post.mock.calls[0][1].document.components[0].transform.position).toEqual([2,0,1.5]);
});
it('retains visible draft values and blocks Save when the acknowledgment contains another model',async()=>{
 const user=userEvent.setup();render(<Workflow/>);await screen.findByLabelText('Component name');await user.clear(screen.getByLabelText('Component name'));await user.type(screen.getByLabelText('Component name'),'Retain this draft');await user.click(screen.getByRole('button',{name:'Apply'}));
 mocks.post.mockImplementation((_path,body)=>{const wrong=structuredClone(body.document);wrong.components[0].name='Unexpected server substitution';return Promise.resolve({id:2,project_id:project.id,scenario_id:scenario.id,revision_number:2,document:wrong,impact:null});});
 await user.click(screen.getByRole('button',{name:'Save model'}));await screen.findByText('Save unconfirmed · draft retained');expect(screen.getByLabelText('Component name')).toHaveValue('Retain this draft');expect(screen.getByRole('button',{name:'Save model'})).toBeDisabled();expect(screen.queryByText('Saved in revision 2')).toBeNull();expect(mocks.post).toHaveBeenCalledOnce();
});

// Existing editor + real layer/inspector components, mocked API only. This
// observes preview events; it is NOT a renderer acknowledgment or GPU test.
function ComponentTransaction(){
 const editor=useEditableModelEditor({project,scenario,localSandbox:false,onSaved:async()=>{}});
 const [preview,setPreview]=useState<EditableModelComponent|null>(null);
 useEffect(()=>{const listener=(event:Event)=>setPreview((event as CustomEvent<EditableModelComponent|null>).detail);window.addEventListener('geoai:component-preview',listener);return()=>window.removeEventListener('geoai:component-preview',listener);},[]);
 return <><SceneLayersPanel editor={editor}/><PropertiesPanel editor={editor}/><EditorSaveStatus editor={editor}/>
 <button disabled={!editor.canUndo||editor.inspectorPending} onClick={editor.undo}>Undo component edit</button>
 <button disabled={!editor.canRedo||editor.inspectorPending} onClick={editor.redo}>Redo component edit</button>
 <button disabled={!editor.dirty||editor.inspectorPending||editor.saving||editor.saveUnconfirmed} onClick={()=>void editor.save().catch(()=>{})}>Save transaction</button>
 <output data-testid="transaction-draft">{JSON.stringify(editor.document)}</output><output data-testid="transaction-base">{JSON.stringify(editor.baseRevision?.document??null)}</output>
 <output data-testid="transaction-preview">{JSON.stringify(preview)}</output><output data-testid="transaction-selection">{editor.selectedIds.join(',')}</output></>;
}
const transactionDocument=()=>{
 const document=structuredClone(initial),beam=structuredClone(initial.components[0]);
 beam.id='synthetic-beam-b';beam.name='SYNTHETIC beam B';beam.category='beam';beam.geometry={kind:'box',size:[3,.3,.4]};beam.transform.position=[4,0,2];document.components.push(beam);return document;
};
const renderedDocument=()=>JSON.parse(screen.getByTestId('transaction-draft').textContent!) as EditableModelDocument;
async function openTransaction(){
 const source=transactionDocument();mocks.getOptional.mockResolvedValue({id:1,project_id:project.id,scenario_id:scenario.id,revision_number:1,document:source});
 render(<ComponentTransaction/>);await screen.findByRole('button',{name:componentDisplayName(source.components[0])});
 return source;
}
it('retains replacement-input dimensions across a parent pending-state rerender and a following position edit',async()=>{
 const user=userEvent.setup(),source=await openTransaction();
 await user.click(screen.getByRole('button',{name:componentDisplayName(source.components[0])}));
 fireEvent.input(screen.getByLabelText('Dimensions · metres X'),{target:{value:'0.72'},inputType:'insertReplacementText',data:'0.72'});
 fireEvent.blur(screen.getByLabelText('Dimensions · metres X'));
 expect(screen.getByLabelText('Dimensions · metres X')).toHaveValue('0.72');
 await user.clear(screen.getByLabelText('Position · metres East'));await user.type(screen.getByLabelText('Position · metres East'),'2.4');await user.tab();
 await user.click(screen.getByRole('button',{name:'Preview'}));expect(renderedDocument()).toEqual(source);expect(mocks.post).not.toHaveBeenCalled();
 await user.click(screen.getByRole('button',{name:'Apply'}));expect(renderedDocument().components[0].geometry).toEqual({kind:'box',size:[.72,.4,3]});expect(renderedDocument().components[0].transform.position[0]).toBe(2.4);expect(mocks.post).not.toHaveBeenCalled();
});
it('keeps identity, precision and provenance through local Preview, Apply, Undo, Redo and a separate Save',async()=>{
 const user=userEvent.setup(),source=await openTransaction(),id=source.components[0].id;
 await user.click(screen.getByRole('button',{name:componentDisplayName(source.components[0])}));
 for(const [label,value] of [['Dimensions · metres X','0.65'],['Position · metres North','0.123456789'],['Rotation · degrees Z','30']] as const){await user.clear(screen.getByLabelText(label));await user.type(screen.getByLabelText(label),value);await user.tab();}
 await user.click(screen.getByText('Scale and appearance'));await user.clear(screen.getByLabelText('Scale Y'));await user.type(screen.getByLabelText('Scale Y'),'1.25');await user.tab();
 await user.click(screen.getByRole('button',{name:'Preview'}));
 const preview=JSON.parse(screen.getByTestId('transaction-preview').textContent!) as EditableModelComponent;
 expect(preview.id).toBe(id);expect(preview.transform.position[1]).toBe(.123456789);expect(preview.transform.rotation_deg).toEqual([0,0,30]);expect(preview.transform.scale).toEqual([1,1.25,1]);
 expect(renderedDocument()).toEqual(source);expect(mocks.post).not.toHaveBeenCalled();
 await user.click(screen.getByRole('button',{name:'Apply'}));
 const applied=renderedDocument();expect(applied.units).toBe('metric');expect(applied.project_id).toBe(project.id);expect(applied.scenario_id).toBe(scenario.id);
 expect(applied.components[0].id).toBe(id);expect(applied.components[0].geometry).toEqual({kind:'box',size:[.65,.4,3]});expect(applied.components[0].transform).toEqual(preview.transform);expect(applied.components[0].metadata).toEqual(source.components[0].metadata);expect(applied.components[1]).toEqual(source.components[1]);
 expect(JSON.parse(screen.getByTestId('transaction-base').textContent!)).toEqual(source);expect(mocks.post).not.toHaveBeenCalled();
 await user.click(screen.getByRole('button',{name:'Undo component edit'}));expect(renderedDocument()).toEqual(source);expect(screen.getByRole('button',{name:'Save transaction'})).toBeDisabled();
 await user.click(screen.getByRole('button',{name:'Redo component edit'}));expect(renderedDocument()).toEqual(applied);expect(mocks.post).not.toHaveBeenCalled();
 await user.click(screen.getByRole('button',{name:'Save transaction'}));await screen.findByText('Saved in revision 2');expect(mocks.post).toHaveBeenCalledOnce();expect(mocks.post.mock.calls[0][1]).toMatchObject({base_revision_id:1,source:'manual_edit',document:applied});
});
it('requires confirmation before Ctrl/Meta removes the actively edited component',async()=>{
 const user=userEvent.setup(),source=await openTransaction(),confirm=vi.spyOn(window,'confirm').mockReturnValue(false);
 const row=screen.getByRole('button',{name:componentDisplayName(source.components[0])});await user.click(row);
 await user.clear(screen.getByLabelText('Component name'));await user.type(screen.getByLabelText('Component name'),'Retain pending column');
 fireEvent.click(row,{ctrlKey:true});expect(confirm).toHaveBeenCalledOnce();expect(screen.getByLabelText('Component name')).toHaveValue('Retain pending column');
 expect(screen.getByTestId('transaction-selection')).toHaveTextContent(source.components[0].id);expect(renderedDocument()).toEqual(source);
 confirm.mockReturnValue(true);fireEvent.click(row,{metaKey:true});expect(screen.getByText('Select a component')).toBeVisible();
 await user.click(screen.getByRole('button',{name:componentDisplayName(source.components[1])}));expect(screen.getByLabelText('Component name')).toHaveValue(source.components[1].name);expect(renderedDocument()).toEqual(source);expect(mocks.post).not.toHaveBeenCalled();
});
it('cancels selection changes without losing previewed values and clears only explicitly discarded edits',async()=>{
 const user=userEvent.setup(),source=await openTransaction(),confirm=vi.spyOn(window,'confirm').mockReturnValue(false);
 await user.click(screen.getByRole('button',{name:componentDisplayName(source.components[0])}));
 await user.clear(screen.getByLabelText('Position · metres East'));await user.type(screen.getByLabelText('Position · metres East'),'2');await user.tab();await user.click(screen.getByRole('button',{name:'Preview'}));
 const other=screen.getByRole('button',{name:componentDisplayName(source.components[1])});await user.click(other);
 expect(screen.getByLabelText('Position · metres East')).toHaveValue('2');expect(screen.getByText('Edit preview · not applied')).toBeVisible();
 confirm.mockReturnValue(true);await user.click(other);expect(screen.getByLabelText('Position · metres East')).toHaveValue('4');expect(screen.getByTestId('transaction-preview')).toHaveTextContent('null');
 expect(renderedDocument()).toEqual(source);expect(mocks.post).not.toHaveBeenCalled();
});
