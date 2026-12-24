// @vitest-environment jsdom
import {act,cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {afterEach,beforeEach,expect,it,vi} from 'vitest';
import EstimatePage from './page';
const m=vi.hoisted(()=>({project:31,scenario:1,get:vi.fn(),put:vi.fn(),select:vi.fn(),toast:vi.fn()}));
vi.mock('next/navigation',()=>({useParams:()=>({id:String(m.project)})}));
vi.mock('@/hooks/useProjectData',()=>({useProjectData:()=>({project:{id:m.project},scenario:{id:m.scenario},scenarios:[{id:1,name:'SYNTHETIC A',status:'completed'},{id:2,name:'SYNTHETIC B',status:'completed'}],scenarioSummaries:[{scenario_id:1},{scenario_id:2}],selectScenario:m.select,summaryStats:{},loading:false,load:vi.fn()})}));
vi.mock('@/lib/api',()=>({api:{getOptional:m.get,put:m.put},authRequired:()=>true,getAuthToken:()=>null}));
vi.mock('@/lib/toast',()=>({toast:m.toast}));
vi.mock('@/components/project-results/ProjectResultShell',()=>({default:({children}:{children:React.ReactNode})=><div>{children}</div>}));
vi.mock('@/components/ui/download-button',()=>({DownloadButton:({path,children,disabled}:{path:string;children:React.ReactNode;disabled:boolean})=><button disabled={disabled} data-path={path}>{children}</button>}));
const row={item_code:'SYNTHETIC',item_name:'SYNTHETIC planning row',category:'structure',unit:'m3',quantity:2,rate:25,amount:50};
const estimate=(id=1,scenario=1)=>({id,design_scenario_id:scenario,line_items:[{...row}],total_cost_estimate:58,concrete_m3:0,cement_bags:0,steel_kg:0,excavation_m3:0});
beforeEach(()=>{vi.clearAllMocks();m.project=31;m.scenario=1;m.get.mockResolvedValue(estimate());m.select.mockResolvedValue(true)});afterEach(()=>{cleanup();vi.restoreAllMocks()});
const quantity=()=>screen.getByLabelText('Quantity · SYNTHETIC planning row (m3)');
it('does not silently turn a cleared numeric draft into zero or permit Save',async()=>{
 render(<EstimatePage/>);await screen.findByText('SYNTHETIC planning row');fireEvent.change(quantity(),{target:{value:''}});fireEvent.blur(quantity());
 expect(quantity()).toHaveAttribute('aria-invalid','true');expect(screen.getByRole('button',{name:'Save BOQ'})).toBeDisabled();expect(m.put).not.toHaveBeenCalled();
 fireEvent.keyDown(quantity(),{key:'Escape'});expect(quantity()).toHaveValue('2');expect(screen.queryByRole('button',{name:'Save BOQ'})).toBeNull();
});
it('saves only confirmed rows and exports only the saved selected scenario',async()=>{
 m.put.mockImplementation((_p:string,body:{line_items:typeof row[]})=>Promise.resolve({...estimate(),line_items:body.line_items}));render(<EstimatePage/>);await screen.findByText('SYNTHETIC planning row');
 fireEvent.change(quantity(),{target:{value:'3.5'}});expect(screen.getByRole('button',{name:'Export saved CSV'})).toBeDisabled();fireEvent.blur(quantity());fireEvent.click(screen.getByRole('button',{name:'Save BOQ'}));
 await waitFor(()=>expect(m.toast).toHaveBeenCalledWith('BOQ saved',{variant:'success'}));expect(m.put).toHaveBeenCalledWith('/api/projects/31/estimates/1/line-items',{line_items:[{...row,quantity:3.5,amount:87.5}]});
 expect(screen.getByRole('button',{name:'Export saved CSV'})).toBeEnabled();expect(screen.getByRole('button',{name:'Export saved CSV'})).toHaveAttribute('data-path','/api/projects/31/exports/csv?scenario_id=1');
});
it('retains an editable draft after a rejected Save and blocks mismatched acknowledgments',async()=>{
 m.put.mockResolvedValue({...estimate(999),line_items:[{...row,quantity:9}]});render(<EstimatePage/>);await screen.findByText('SYNTHETIC planning row');fireEvent.change(quantity(),{target:{value:'4'}});fireEvent.blur(quantity());fireEvent.click(screen.getByRole('button',{name:'Save BOQ'}));
 await waitFor(()=>expect(m.toast).toHaveBeenCalledWith(expect.stringContaining('identity did not match'),{variant:'error'}));expect(quantity()).toHaveValue('4');expect(screen.getByRole('button',{name:'Save BOQ'})).toBeEnabled();
 m.put.mockRejectedValueOnce(new Error('SYNTHETIC failed Save'));fireEvent.click(screen.getByRole('button',{name:'Save BOQ'}));await waitFor(()=>expect(m.toast).toHaveBeenCalledWith('SYNTHETIC failed Save',{variant:'error'}));expect(quantity()).toHaveValue('4');
});
it('hides old rows during scenario switching and rejects a mismatched response',async()=>{
 const view=render(<EstimatePage/>);await screen.findByText('SYNTHETIC planning row');let resolve!:(v:unknown)=>void;m.get.mockReturnValueOnce(new Promise(r=>{resolve=r}));m.scenario=2;view.rerender(<EstimatePage/>);expect(screen.queryByText('SYNTHETIC planning row')).toBeNull();
 await act(async()=>resolve(estimate(1,1)));expect(await screen.findByText('BOQ scenario identity does not match the selected design.')).toBeVisible();expect(screen.getByRole('button',{name:'Export saved CSV'})).toBeDisabled();
});
it('does not let a delayed Save overwrite a newly opened project',async()=>{
 let resolve!:(v:unknown)=>void;m.put.mockReturnValue(new Promise(r=>{resolve=r}));const view=render(<EstimatePage/>);await screen.findByText('SYNTHETIC planning row');fireEvent.change(quantity(),{target:{value:'6'}});fireEvent.blur(quantity());fireEvent.click(screen.getByRole('button',{name:'Save BOQ'}));await waitFor(()=>expect(m.put).toHaveBeenCalled());
 m.project=32;m.get.mockResolvedValue({...estimate(22),line_items:[{...row,item_name:'Current project row'}]});view.rerender(<EstimatePage/>);await screen.findByText('Current project row');await act(async()=>resolve(estimate()));expect(screen.queryByText('SYNTHETIC planning row')).toBeNull();expect(m.toast).not.toHaveBeenCalled();
});
it('keeps unsaved edits when a scenario cannot be opened and confirms via accessible modal',async()=>{
 m.select.mockRejectedValue(new Error('SYNTHETIC unavailable scenario'));render(<EstimatePage/>);await screen.findByText('SYNTHETIC planning row');
 expect(screen.getByRole('region',{name:'Design readiness and owner scope'})).toBeVisible();
 fireEvent.change(quantity(),{target:{value:'7'}});fireEvent.blur(quantity());
 const selector = screen.getByTitle('Select a design scenario');
 fireEvent.change(selector,{target:{value:'2'}});
 const dialog = await screen.findByRole('dialog',{name:'Discard unsaved BOQ edits?'});
 expect(dialog).toBeVisible();
 // Pressing Escape cancels switch and keeps unsaved draft
 fireEvent.keyDown(dialog,{key:'Escape'});
 await waitFor(()=>expect(screen.queryByRole('dialog')).toBeNull());
 expect(m.select).not.toHaveBeenCalled();
 expect(quantity()).toHaveValue('7');
 // Re-open modal and confirm discard & switch
 fireEvent.change(selector,{target:{value:'2'}});
 await screen.findByRole('dialog',{name:'Discard unsaved BOQ edits?'});
 fireEvent.click(screen.getByRole('button',{name:'Discard edits & switch'}));
 await waitFor(()=>expect(m.toast).toHaveBeenCalledWith('SYNTHETIC unavailable scenario',{variant:'error'}));expect(quantity()).toHaveValue('7');expect(screen.getByRole('button',{name:'Save BOQ'})).toBeEnabled();
});

it('reconciles line extensions and allowances while editing the BOQ', async () => {
 const estimateRow = { ...row, quantity: 1, rate: 1, amount: 1 };
 m.get.mockResolvedValue({ ...estimate(), line_items: [estimateRow], total_cost_estimate: 1.16 });
 render(<EstimatePage />);
 await screen.findByText(row.item_name);
 const rate = screen.getByLabelText(`Rate · ${row.item_name} (INR/m3)`);
 fireEvent.change(rate, { target: { value: '1.005' } });
 fireEvent.blur(rate);
 expect(screen.getByText('Manual override')).toBeVisible();
 expect(screen.getByText(/1\.17/)).toBeVisible();
 expect(screen.getAllByText(/1\.01/).length).toBeGreaterThan(0);
 fireEvent.change(rate, { target: { value: '0' } });
 fireEvent.blur(rate);
 expect(screen.getByText('Partial planning total')).toBeVisible();
 expect(screen.getByText(/1 item has a quantity and a zero rate/)).toBeVisible();
});

it('handles null-rate BOQ rows safely without BigInt or toFixed crashes and distinguishes null vs 0', async () => {
 const pricedRow = { ...row, item_code: 'PRICED', item_name: 'Priced concrete', quantity: 2, rate: 100, amount: 200, pricing_status: 'priced' as const };
 const unknownRow = { ...row, item_code: 'UNPRICED', item_name: 'Mystery timber', quantity: 3, rate: null, amount: null, rate_source: 'unpriced', pricing_status: 'unknown' as const };
 m.get.mockResolvedValue({ ...estimate(), line_items: [pricedRow, unknownRow], total_cost_estimate: 232 });
 render(<EstimatePage />);
 await screen.findByText('Mystery timber');
 expect(screen.getByText('Partial planning total')).toBeVisible();
 expect(screen.getByText('Unknown (rate missing)')).toBeVisible();
 expect(screen.getByText(/1 item has an unknown \(missing\) rate/)).toBeVisible();
 expect(screen.queryByRole('button', { name: 'Save BOQ' })).toBeNull();

 const unknownRateInput = screen.getByLabelText('Rate · Mystery timber (INR/m3)');
 expect(unknownRateInput).toHaveValue('');
 fireEvent.change(unknownRateInput, { target: { value: '0' } });
 fireEvent.blur(unknownRateInput);
 expect(screen.getByRole('button', { name: 'Save BOQ' })).toBeEnabled();
});
