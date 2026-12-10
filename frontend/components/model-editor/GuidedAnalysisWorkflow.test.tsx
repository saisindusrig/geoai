import {render,screen,fireEvent,cleanup,waitFor} from '@testing-library/react';
import {afterEach,it,expect,vi} from 'vitest';
import GuidedAnalysisWorkflow from './GuidedAnalysisWorkflow';
import fixture from '../../../docs/analysis-workflow/frame-input-fixture.json';
import type {EditableModelEditor} from '@/hooks/useEditableModelEditor';
const {get,post}=vi.hoisted(()=>({get:vi.fn(),post:vi.fn()}));
vi.mock('@/lib/api',()=>({api:{get,post},formatApiErrorMessage:(e:Error)=>e.message}));
afterEach(()=>{cleanup();vi.clearAllMocks();localStorage.clear();});
function editor(){return {baseRevision:{id:fixture.model_revision_id},selectedIds:[],selectMany:vi.fn(),document:{components:fixture.result.physical_to_analytical_graph.members.map((m,i)=>({id:m.component_id,name:m.name,category:i===1?'beam':'column',transform:{position:[0,0,0]}})),metadata:{}},dirty:false} as unknown as EditableModelEditor;}
function history(records:unknown[]=[fixture]){get.mockImplementation((url:string)=>Promise.resolve(url.includes('/capabilities')?{project_id:793,model_revision_id:fixture.model_revision_id,model_document_sha256:'hash',methods:Object.fromEntries(['frame','slab','spatial','coupled','foundation'].map(k=>[k,{status:k==='frame'?'SUPPORTED':'UNSUPPORTED',reason:'Backend validator status',can_review:k==='frame',current_results:[],history:[]}]))}:{records:url.includes('/assembly')?records:[]}));}
it('starts with four understandable steps and keeps advanced tools unmounted',async()=>{history();render(<GuidedAnalysisWorkflow editor={editor()} projectId={793}><p>Complete advanced tools</p></GuidedAnalysisWorkflow>);await waitFor(()=>expect(screen.queryByText('Reading saved analysis — no calculation is running.')).toBeNull());expect(screen.getByRole('navigation',{name:'Analysis steps'}).children).toHaveLength(4);expect(screen.queryByText('Complete advanced tools')).toBeNull();fireEvent.click(screen.getByRole('button',{name:'Advanced mode'}));expect(screen.getByText('Complete advanced tools')).toBeVisible();fireEvent.click(screen.getByRole('button',{name:'Return to guided workflow'}));expect(screen.queryByText('Complete advanced tools')).toBeNull();expect(post).not.toHaveBeenCalled();});
it('does not authorize until both review and exact authorization are explicit',async()=>{const proposal={id:999,status:'AWAITING_AUTHORIZATION',model_revision_id:fixture.model_revision_id,result:{proposal:{summary:'Exact test review'},proposal_sha256:'a'.repeat(64)}};history([proposal,fixture]);post.mockResolvedValue({});render(<GuidedAnalysisWorkflow editor={editor()} projectId={793}>{null}</GuidedAnalysisWorkflow>);await waitFor(()=>expect(screen.queryByText('Reading saved analysis — no calculation is running.')).toBeNull());fireEvent.click(screen.getByRole('button',{name:'3 ANALYZE'}));await screen.findByLabelText('Authorize exact reviewed analysis');expect(screen.getByRole('button',{name:'Authorize and analyze'})).toBeDisabled();fireEvent.click(screen.getByLabelText('Review analytical assumptions'));fireEvent.click(screen.getByLabelText('Authorize exact reviewed analysis'));expect(post).not.toHaveBeenCalled();fireEvent.click(screen.getByRole('button',{name:'Authorize and analyze'}));await waitFor(()=>expect(post).toHaveBeenCalledWith('/api/projects/793/engineering/assembly/authorize-run',{proposal_id:999,proposal_sha256:'a'.repeat(64),authorize_solver:true}));});
it('restores view preferences without authorizing or running a calculation',async()=>{history();localStorage.setItem('geoai:analysis-guided:793',JSON.stringify({family:'structure',step:'results',mode:'deformation',caseName:''}));render(<GuidedAnalysisWorkflow editor={editor()} projectId={793}>{null}</GuidedAnalysisWorkflow>);await screen.findByRole('heading',{name:'Explore saved results'});expect(post).not.toHaveBeenCalled();expect(screen.queryByLabelText('Authorize exact reviewed analysis')).toBeNull();});
it('shows missing geometry for a fresh project and invents no input defaults',async()=>{get.mockResolvedValue({records:[]});const ed={...editor(),document:{components:[],metadata:{}}} as unknown as EditableModelEditor;render(<GuidedAnalysisWorkflow editor={ed} projectId={1}>{null}</GuidedAnalysisWorkflow>);await waitFor(()=>expect(screen.queryByText('Reading saved analysis — no calculation is running.')).toBeNull());expect(screen.getByRole('button',{name:'Continue to inputs'})).toBeDisabled();expect(screen.getAllByText(/Backend capability information unavailable/).length).toBeGreaterThan(0);expect(post).not.toHaveBeenCalled();});
it('does not show stale results or permit authorization while geometry is a draft',async()=>{const p={id:999,status:'AWAITING_AUTHORIZATION',model_revision_id:fixture.model_revision_id,result:{proposal:{summary:'Review'},proposal_sha256:'a'.repeat(64)}};history([p,{id:1000,model_revision_id:fixture.model_revision_id,status:'STALE',result:{run_id:'native'}},fixture]);render(<GuidedAnalysisWorkflow editor={{...editor(),dirty:true}} projectId={793}>{null}</GuidedAnalysisWorkflow>);await waitFor(()=>expect(screen.queryByText('Reading saved analysis — no calculation is running.')).toBeNull());fireEvent.click(screen.getByRole('button',{name:'3 ANALYZE'}));expect(screen.getByLabelText('Review analytical assumptions')).toBeDisabled();expect(screen.getByRole('button',{name:'Authorize and analyze'})).toBeDisabled();expect(screen.getByLabelText('Current analysis context')).toHaveTextContent('None current');expect(post).not.toHaveBeenCalled();});
it('renders server errors with a read-only retry and no automatic rerun',async()=>{get.mockRejectedValue(new Error('Saved evidence unavailable'));render(<GuidedAnalysisWorkflow editor={editor()} projectId={793}>{null}</GuidedAnalysisWorkflow>);await screen.findByRole('alert');expect(post).not.toHaveBeenCalled();fireEvent.click(screen.getByRole('button',{name:'Retry reading saved analysis'}));await waitFor(()=>expect(get.mock.calls.length).toBeGreaterThan(1));expect(post).not.toHaveBeenCalled();});

it('does not refetch histories when unchanged selected IDs arrive in a new array',async()=>{history();const ed=editor();const view=render(<GuidedAnalysisWorkflow editor={ed} projectId={793}>{null}</GuidedAnalysisWorkflow>);await waitFor(()=>expect(screen.queryByText('Reading saved analysis � no calculation is running.')).toBeNull());const reads=get.mock.calls.length;view.rerender(<GuidedAnalysisWorkflow editor={{...ed,selectedIds:[]}} projectId={793}>{null}</GuidedAnalysisWorkflow>);expect(get).toHaveBeenCalledTimes(reads);expect(post).not.toHaveBeenCalled();});

it('checks the chosen frame in one action and guides the user through the required input groups', async () => {
  history([]);
  const ed = editor();
  const graph = fixture.result.physical_to_analytical_graph;
  post.mockResolvedValue(graph);
  render(<GuidedAnalysisWorkflow editor={ed} projectId={793}>{null}</GuidedAnalysisWorkflow>);
  const start = screen.getByRole('button', { name: 'Continue to inputs' });
  await waitFor(() => expect(start).toBeEnabled());
  fireEvent.click(start);
  const check = screen.getByRole('button', { name: 'Check frame geometry' });
  expect(check).toBeDisabled();
  const memberIds = graph.members.map(member => member.component_id);
  const labels = ['Analysis Column 1', 'Analysis Beam', 'Analysis Column 2'];
  labels.forEach((label, index) => fireEvent.change(screen.getByLabelText(label, { exact: true }), { target: { value: memberIds[index] } }));
  await waitFor(() => expect(check).toBeEnabled());
  fireEvent.click(check);
  await screen.findByText('0 of 3 input groups complete');
  expect(post).toHaveBeenCalledExactlyOnceWith('/api/projects/793/engineering/assembly/preview', {
    model_revision_id: fixture.model_revision_id, component_ids: memberIds, allow_rigid_offsets: true,
  });
  const review = screen.getByRole('button', { name: 'Continue to review' });
  expect(review).toBeDisabled();
  expect(screen.getByRole('button', { name: /^Supports and joints/ })).toHaveAttribute('aria-expanded', 'false');
  const next = screen.getByRole('button', { name: 'Next: Supports and joints' });
  expect(next).toBeDisabled();
  fireEvent.click(screen.getByLabelText('Declare observed solid rectangular sections'));
  fireEvent.change(screen.getAllByLabelText('Material name')[0], { target: { value: 'Synthetic test material' } });
  fireEvent.change(screen.getByLabelText(graph.members[0].name + ' elastic modulus GPa'), { target: { value: '200' } });
  fireEvent.change(screen.getAllByLabelText('Material source or assumption')[0], { target: { value: 'Synthetic fixture declaration' } });
  fireEvent.click(screen.getByRole('button', { name: 'Use this material for all three members' }));
  expect(next).toBeEnabled();
  fireEvent.click(next);
  fireEvent.change(screen.getByLabelText('Guided base restraints'), { target: { value: 'both_column_bases_fixed' } });
  fireEvent.change(screen.getByLabelText('Guided support source'), { target: { value: 'Synthetic fixture support' } });
  fireEvent.click(screen.getByLabelText('Declare analytical joints'));
  fireEvent.change(screen.getByLabelText('Guided joint source'), { target: { value: 'Synthetic fixture joints' } });
  fireEvent.click(screen.getByRole('button', { name: 'Next: Applied loads' }));
  fireEvent.change(screen.getByLabelText('Guided total horizontal kN'), { target: { value: '20' } });
  fireEvent.change(screen.getByLabelText('Guided load source'), { target: { value: 'Synthetic fixture load' } });
  expect(screen.getByText('3 of 3 input groups complete')).toBeVisible();
  expect(review).toBeEnabled();
  expect(post).toHaveBeenCalledTimes(1);
});
