import {act, cleanup, fireEvent, render, screen} from '@testing-library/react';
import {afterEach, beforeEach, expect, it, vi} from 'vitest';
import Panel, {type BeamFlexureResult} from './BeamFlexurePanel';
import fixture from '../../../docs/release-phase-c/gate-2v/disposable/numerical-evidence.json';
import demandFixture from '../../../docs/release-phase-c/gate-2w/demand-disposable/evidence.json';
import {api} from '@/lib/api';

vi.mock('@/lib/api',()=>({api:{get:vi.fn(),post:vi.fn()},formatApiErrorMessage:(e:Error)=>e.message}));
const result=fixture as BeamFlexureResult;
const props={projectId:90001,revisionId:70001,componentId:'synthetic-beam',blocked:false};
const context={model_revision_id:70001,model_document_sha256:result.binding.model_document_sha256,geometry:{component_id:'synthetic-beam',width_mm:300,thickness_mm:500},method_manifest:result.binding.method_manifest};
beforeEach(()=>{vi.mocked(api.get).mockResolvedValue(context);vi.mocked(api.post).mockResolvedValue(result);});
afterEach(()=>{cleanup();vi.clearAllMocks();});
async function ready(){
  fireEvent.click(screen.getByText('Beam Flexure — Limited Validation'));
  await screen.findByText(/Saved b 300 mm/);
}
function fill(){
  for(const [label,value] of [
    ['Effective depth mm','450'],['Cube strength MPa (20, 25, 30, 35, 40)','25'],['Steel yield MPa (415 or 500)','415'],
    ['Steel modulus MPa (200000 only)','200000'],['Provided bottom tension steel mm²','1000'],['Independent factored positive moment kN·m','100'],
    ['Section axial force kN (0 only)','0'],['Section torsion kN·m (0 only)','0'],['Declared factored load case','Synthetic factored case A'],
    ['Material source','Explicit synthetic cube and steel source for section test'],['Reinforcement source','Explicit synthetic provided tension steel area source'],
    ['Effective depth source','Explicit synthetic sourced effective depth 450 mm'],['Factored demand source','Independently supplied synthetic factored moment; no solver peak substitution'],
  ])fireEvent.change(screen.getByLabelText(label),{target:{value}});
  fireEvent.click(screen.getByLabelText('Review beam section assumptions'));
}
it('keeps critical values blank, uses exact revision context and never applies or saves',async()=>{
  render(<Panel {...props}/>);await ready();
  expect(screen.getByLabelText('Effective depth mm')).toHaveValue(null);
  expect(screen.getByRole('button',{name:'Validate beam section (unsaved)'})).toBeDisabled();
  expect(api.post).not.toHaveBeenCalled();
  fill();fireEvent.click(screen.getByRole('button',{name:'Validate beam section (unsaved)'}));
  await screen.findByRole('article',{name:'Beam limited flexure result'});
  expect(screen.getByText(/Beam minimum 276.506 mm²/)).toBeInTheDocument();
  expect(screen.getByText(/maximum 6000.000 mm²/)).toBeInTheDocument();
  expect(api.post).toHaveBeenCalledWith(expect.stringContaining('/assembly/beam-flexure-validate'),expect.objectContaining({model_revision_id:70001,model_document_sha256:context.model_document_sha256,method_sha256:context.method_manifest.sha256,section:expect.objectContaining({moment_knm:100,provided_area_mm2:1000,width_mm:300,thickness_mm:500,units:'MM_MPA_KNM',classification:'ENGINEER_DECLARED_UNVERIFIED'})}));
  expect(screen.queryByRole('button',{name:/Apply|Save|Approve/})).not.toBeInTheDocument();
});
it('invalidates evidence and assumption review when the declared demand changes',async()=>{
  render(<Panel {...props}/>);await ready();fill();fireEvent.click(screen.getByRole('button',{name:'Validate beam section (unsaved)'}));
  await screen.findByRole('article');
  fireEvent.change(screen.getByLabelText('Independent factored positive moment kN·m'),{target:{value:'150'}});
  expect(screen.queryByRole('article')).not.toBeInTheDocument();
  expect(screen.getByLabelText('Review beam section assumptions')).not.toBeChecked();
});
it('hides evidence and disables calculation during a draft or preview',async()=>{
  const ui=render(<Panel {...props}/>);await ready();fill();
  ui.rerender(<Panel {...props} blocked/>);
  expect(screen.getByRole('button',{name:'Validate beam section (unsaved)'})).toBeDisabled();
  expect(screen.getByRole('status')).toHaveTextContent('Draft or preview');
  expect(api.post).not.toHaveBeenCalled();
});
it('does not accept a response bound to another project or implementation',async()=>{
  vi.mocked(api.post).mockResolvedValue({...result,binding:{...result.binding,project_id:90002}});
  render(<Panel {...props}/>);await ready();fill();fireEvent.click(screen.getByRole('button',{name:'Validate beam section (unsaved)'}));
  expect(await screen.findByRole('alert')).toHaveTextContent('identity mismatch');
  expect(screen.queryByRole('article')).not.toBeInTheDocument();
});
it('rejects a context for the wrong beam without enabling validation',async()=>{
  vi.mocked(api.get).mockResolvedValue({...context,geometry:{...context.geometry,component_id:'other-beam'}});
  render(<Panel {...props}/>);fireEvent.click(screen.getByText('Beam Flexure — Limited Validation'));
  expect(await screen.findByRole('alert')).toHaveTextContent('identity changed');
  expect(screen.getByRole('button',{name:'Validate beam section (unsaved)'})).toBeDisabled();
});
it('reports rejected API authorization without accepting result data or falling back',async()=>{
  vi.mocked(api.post).mockRejectedValue(Error('403: access denied'));
  render(<Panel {...props}/>);await ready();fill();fireEvent.click(screen.getByRole('button',{name:'Validate beam section (unsaved)'}));
  expect(await screen.findByRole('alert')).toHaveTextContent('access denied');
  expect(screen.queryByRole('article')).not.toBeInTheDocument();
  expect(api.post).toHaveBeenCalledTimes(1);
});
it('discards a delayed response after switching project and beam',async()=>{
  let resolve!:(r:BeamFlexureResult)=>void;
  vi.mocked(api.post).mockImplementation(()=>new Promise(r=>{resolve=r;}));
  const ui=render(<Panel {...props}/>);await ready();fill();fireEvent.click(screen.getByRole('button',{name:'Validate beam section (unsaved)'}));
  vi.mocked(api.get).mockResolvedValue({...context,model_revision_id:70002,geometry:{...context.geometry,component_id:'other'}});
  ui.rerender(<Panel {...props} projectId={90002} revisionId={70002} componentId="other"/>);
  await act(async()=>resolve(result));
  expect(screen.queryByRole('article')).not.toBeInTheDocument();
  expect(screen.getByLabelText('Provided bottom tension steel mm²')).toHaveValue(null);
});
it('shows unsupported domain with no extrapolated required steel',async()=>{
  vi.mocked(api.post).mockResolvedValue({...result,status:'REJECTED_UNSUPPORTED_DOMAIN',required_steel_mm2:null,provided_moment_knm:null});
  render(<Panel {...props}/>);await ready();fill();fireEvent.click(screen.getByRole('button',{name:'Validate beam section (unsaved)'}));
  expect(await screen.findByRole('article')).toHaveTextContent('REJECTED_UNSUPPORTED_DOMAIN');
  expect(screen.getByRole('alert')).toHaveTextContent('No required steel or provided resistance is accepted');
  expect(screen.getByText(/not calculated — unsupported domain/)).toBeInTheDocument();
});
const reference={...demandFixture.independent,result_id:80001,result_sha256:'a'.repeat(64)};
function fillReference(){
  fireEvent.click(screen.getByText('Optional exact saved demand reference — never a design demand'));
  fireEvent.change(screen.getByLabelText('Saved beam demand result ID'),{target:{value:'80001'}});
  fireEvent.change(screen.getByLabelText('Saved beam demand result SHA-256'),{target:{value:'a'.repeat(64)}});
  fireEvent.change(screen.getByLabelText('Saved beam demand load case'),{target:{value:'D'}});
  fireEvent.click(screen.getByLabelText('Review beam section assumptions'));
}
it('labels a typed moment as unverified even when the arithmetic passes',async()=>{
  vi.mocked(api.post).mockResolvedValue({...result,demand_provenance:demandFixture.manual.demand_provenance});
  render(<Panel {...props}/>);await ready();fill();fireEvent.click(screen.getByRole('button',{name:'Validate beam section (unsaved)'}));
  await screen.findByRole('article');
  expect(screen.getByRole('region',{name:'Beam demand provenance'})).toHaveTextContent('MANUAL_DECLARED_UNVERIFIED');
  expect(screen.getByRole('region',{name:'Beam demand provenance'})).toHaveTextContent('verified saved engineering demand: No');
});
it('requires the complete source identity triplet and retains signed reference evidence',async()=>{
  vi.mocked(api.post).mockResolvedValue({...result,demand_provenance:demandFixture.manual.demand_provenance,binding:{...result.binding,saved_reference:reference}});
  render(<Panel {...props}/>);await ready();fill();
  fireEvent.change(screen.getByLabelText('Saved beam demand result ID'),{target:{value:'80001'}});
  fireEvent.click(screen.getByLabelText('Review beam section assumptions'));
  expect(screen.getByRole('button',{name:'Validate beam section (unsaved)'})).toBeDisabled();
  fillReference();fireEvent.click(screen.getByRole('button',{name:'Validate beam section (unsaved)'}));
  await screen.findByRole('article');
  expect(screen.getByRole('region',{name:'Beam demand provenance'})).toHaveTextContent('REFERENCE_ONLY');
  expect(screen.getByRole('region',{name:'Beam demand provenance'})).toHaveTextContent('-40 to 80 kN·m');
  expect(screen.getByRole('region',{name:'Beam demand provenance'})).toHaveTextContent('UNQUALIFIED_FACTORED_STATUS_NOT_IDENTIFIED');
  expect(api.post).toHaveBeenCalledWith(expect.any(String),expect.objectContaining({source_result_id:80001,source_result_sha256:'a'.repeat(64),source_load_case:'D',section:expect.objectContaining({moment_knm:100})}));
});
it('rejects a returned reference for the wrong load case rather than accepting arithmetic',async()=>{
  vi.mocked(api.post).mockResolvedValue({...result,binding:{...result.binding,saved_reference:{...reference,case_name:'Other'}}});
  render(<Panel {...props}/>);await ready();fill();fillReference();fireEvent.click(screen.getByRole('button',{name:'Validate beam section (unsaved)'}));
  expect(await screen.findByRole('alert')).toHaveTextContent('reference identity mismatch');
  expect(screen.queryByRole('article')).not.toBeInTheDocument();
});
it('never retries without a saved source when the backend rejects freshness',async()=>{
  vi.mocked(api.post).mockRejectedValue(Error('409: stale saved demand'));
  render(<Panel {...props}/>);await ready();fill();fillReference();fireEvent.click(screen.getByRole('button',{name:'Validate beam section (unsaved)'}));
  expect(await screen.findByRole('alert')).toHaveTextContent('stale saved demand');
  expect(api.post).toHaveBeenCalledTimes(1);expect(screen.queryByRole('article')).not.toBeInTheDocument();
});
