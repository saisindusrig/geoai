import {render,screen,fireEvent,cleanup,waitFor,act} from '@testing-library/react';
import {afterEach,it,expect,vi} from 'vitest';
import StructuralVisualPanel from './StructuralVisualPanel';
import {saved,response} from './structural-result.synthetic';
import type {EditableModelEditor} from '@/hooks/useEditableModelEditor';
const get=vi.hoisted(()=>vi.fn());
vi.mock('@/lib/api',()=>({api:{get},formatApiErrorMessage:(e:Error)=>e.message}));
afterEach(()=>{cleanup();vi.clearAllMocks();});
function editor(){return {baseRevision:{id:103,project_id:793,scenario_id:12},document:{components:saved.components,metadata:{}},selectedIds:[],selectMany:vi.fn(),dirty:false} as unknown as EditableModelEditor;}
function setup(){get.mockResolvedValue(response());}
it('uses read-only saved evidence and keeps mode, case and scale changes out of requests',async()=>{
 setup();const ed=editor(),select=ed.selectMany;render(<StructuralVisualPanel editor={ed} projectId={793}/>);
 await waitFor(()=>expect(screen.getByRole('button',{name:'Deformed versus original'})).toBeEnabled());expect(get).toHaveBeenCalledTimes(1);
 fireEvent.click(screen.getByRole('button',{name:'Deformed versus original'}));fireEvent.change(screen.getByLabelText('Displacement magnification'),{target:{value:'200'}});fireEvent.change(screen.getByLabelText('Structural saved load case'),{target:{value:'DISPLAY CASE'}});
 expect(screen.getByText('Visual displacement magnification ×200')).toBeVisible();expect(get).toHaveBeenCalledTimes(1);
 act(()=>window.dispatchEvent(new CustomEvent('geoai:foundation-inspect',{detail:{key:saved.components[0].id}})));expect(select).toHaveBeenCalledWith([saved.components[0].id]);
});
it('hides previous project/revision immediately and ignores delayed reads',async()=>{
 setup();const ed=editor();ed.selectedIds=['column-display'];const h=render(<StructuralVisualPanel editor={ed} projectId={793}/>);await screen.findByText(/Available saved planar samples/);
 let finish!:(r:ReturnType<typeof response>)=>void;get.mockImplementationOnce(()=>new Promise(resolve=>{finish=resolve;}));
 const next={...ed,baseRevision:{...ed.baseRevision!,id:104,project_id:794,scenario_id:13}};h.rerender(<StructuralVisualPanel editor={next} projectId={794}/>);
 expect(screen.queryByText(/Available saved planar samples/)).not.toBeInTheDocument();expect(screen.getByRole('button',{name:'Beam and column forces'})).toBeDisabled();
 h.rerender(<StructuralVisualPanel editor={{...next,baseRevision:{...next.baseRevision,id:105}}} projectId={794}/>);
 await act(async()=>finish(response(794,104,13)));expect(screen.queryByText(/Available saved planar samples/)).not.toBeInTheDocument();
});
it.each(['project','scenario','revision','units'] as const)('rejects mismatched %s receipt and offers retry',async kind=>{
 const r=response();if(kind==='project')r.project_id=9;if(kind==='scenario')r.scenario_id=9;if(kind==='revision')r.model_revision_id=9;if(kind==='units')r.output_units.force='kN';get.mockResolvedValueOnce(r).mockResolvedValue(response());
 const ed=editor();ed.selectedIds=['column-display'];render(<StructuralVisualPanel editor={ed} projectId={793}/>);await screen.findByRole('alert');expect(screen.queryByText(/Available saved planar samples/)).not.toBeInTheDocument();fireEvent.click(screen.getByRole('button',{name:'Retry saved evidence'}));await screen.findByText(/Available saved planar samples/);
});
it('changes selected component without leaking another member values; values use kN and kN·m',async()=>{
 setup();const ed=editor();ed.selectedIds=['column-display'];const h=render(<StructuralVisualPanel editor={ed} projectId={793}/>);await screen.findByText(/\|M\|max 2.000 kN·m · \|V\|max 3.000 kN · \|N\|max 4.000 kN/);
 h.rerender(<StructuralVisualPanel editor={{...ed,selectedIds:['beam-display']}} projectId={793}/>);expect(screen.queryByText(/Available saved planar samples/)).not.toBeInTheDocument();expect(screen.getByText(/no current saved member forces/)).toBeVisible();
});
it('ownership failures clear numeric evidence rather than retaining the prior response',async()=>{
 get.mockRejectedValue(Error('Access denied'));const ed=editor();ed.selectedIds=['column-display'];render(<StructuralVisualPanel editor={ed} projectId={793}/>);await screen.findByRole('alert');expect(screen.queryByText(/Available saved planar samples/)).not.toBeInTheDocument();
});
it('keeps the original model visible when no analyzed system exists',async()=>{
 get.mockResolvedValue({...response(),frame:[]});const events:{focusComponentIds?:string[];clearMode?:string}[]=[];const listener=(e:Event)=>events.push((e as CustomEvent).detail);window.addEventListener('geoai:elastic-results',listener);
 try{render(<StructuralVisualPanel editor={editor()} projectId={793}/>);await screen.findByText(/No current verified structural solver result/);await waitFor(()=>expect(screen.getByLabelText('Isolate analyzed structural system')).toBeDisabled());expect(screen.getByLabelText('Isolate analyzed structural system')).not.toBeChecked();expect(events.at(-1)?.focusComponentIds).toBeUndefined();}finally{window.removeEventListener('geoai:elastic-results',listener);}
});
it('hides saved numbers and clears display during an unsaved geometry draft',async()=>{
 setup();const ed=editor();ed.selectedIds=[saved.rows[0].result.elements![0].component_id];const {rerender}=render(<StructuralVisualPanel editor={ed} projectId={793}/>);
 await screen.findByText(/Available saved planar samples/);const events:unknown[]=[];const receive=(e:Event)=>events.push((e as CustomEvent).detail);window.addEventListener('geoai:elastic-results',receive);
 rerender(<StructuralVisualPanel editor={{...ed,dirty:true}} projectId={793}/>);expect(screen.getByRole('button',{name:'Beam and column forces'})).toBeDisabled();expect(screen.getByText('Saved evidence hidden while draft or preview is active.')).toBeVisible();expect(events.at(-1)).toEqual({clearMode:'structural-visual'});window.removeEventListener('geoai:elastic-results',receive);
});
it('restores the full structure without calling the model commit API',async()=>{
 setup();const ed=editor(),commit=vi.fn();ed.commit=commit;render(<StructuralVisualPanel editor={ed} projectId={793}/>);await waitFor(()=>expect(screen.getByRole('button',{name:'Frame view'})).toBeEnabled());
 fireEvent.click(screen.getByRole('button',{name:'Restore full structure'}));expect(screen.getByLabelText('Isolate analyzed structural system')).not.toBeChecked();expect(commit).not.toHaveBeenCalled();
});
