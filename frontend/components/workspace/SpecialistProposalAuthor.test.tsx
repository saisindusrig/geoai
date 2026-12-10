import {act,cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {afterEach,beforeEach,expect,it,vi} from 'vitest';
import {useEditableModelEditor} from '@/hooks/useEditableModelEditor';
import PersistentAssistant from './PersistentAssistant';
import AiEditReview from '@/components/model-editor/AiEditReview';
import EditorSaveStatus from '@/components/model-editor/EditorSaveStatus';
import {documentFromGeometrySpec} from '@/lib/editable-model';
import {syntheticSpecialist} from '@/lib/specialist-preview.test-fixture';
import {authoringReview,authoringCreated} from '@/lib/specialist-authoring.test-fixture';
import type {Project,DesignScenario} from '@/lib/types';
const api=vi.hoisted(()=>({get:vi.fn(),getOptional:vi.fn(),post:vi.fn()}));vi.mock('@/lib/api',()=>({api}));
const project={id:91001,project_type:'building',center_lat:0,center_lng:0} as Project,scenario={id:92001} as DesignScenario;
const doc=documentFromGeometrySpec(project,scenario.id,{objects:[{kind:'box',name:'SYNTHETIC original',layer:'column',size:[.3,.4,3],center:[0,0,1.5]}]});
function Workspace(){const editor=useEditableModelEditor({project,scenario,localSandbox:false,onSaved:vi.fn()});return <><PersistentAssistant projectId={project.id} revisionId={editor.baseRevision?.id??null} selectedIds={[]} dirty={editor.dirty} editor={editor}/><AiEditReview editor={editor}/><EditorSaveStatus editor={editor}/><button disabled={!editor.dirty||editor.saving||editor.saveUnconfirmed||!!editor.platformPreview} onClick={()=>void editor.save().catch(()=>{})}>Save reviewed draft</button><p>Draft component count: {editor.document?.components.length??0}</p></>;}
beforeEach(()=>{vi.resetAllMocks();api.getOptional.mockResolvedValue({id:1,project_id:project.id,scenario_id:scenario.id,revision_number:1,document:structuredClone(doc)});api.get.mockImplementation(async path=>String(path).endsWith('/site-profiles')?{profiles:[{id:'profile',current:true,version:{id:'synthetic-profile',projectId:String(project.id),selectionVersion:{id:'synthetic-selection'}}}]}:String(path).includes('/proposals/versions/')?authoringCreated(doc).proposal:{revisions:[]});api.post.mockImplementation(async(path,body)=>String(path).endsWith('/specialist-proposals/validate')?authoringReview(doc,body):String(path).endsWith('/specialist-proposals')?authoringCreated(doc,body):String(path).endsWith('/draft-preview')?syntheticSpecialist(doc):String(path).endsWith('/approve')?{status:'APPROVED'}:{id:2,project_id:project.id,scenario_id:scenario.id,revision_number:2,document:body.document,impact:null});});afterEach(cleanup);
async function enter(){render(<Workspace/>);await screen.findByText('Draft component count: 1');fireEvent.click(screen.getByText('Create a box proposal'));fireEvent.change(screen.getByLabelText('Proposal title'),{target:{value:'Synthetic manual boxes'}});fireEvent.click(screen.getByRole('button',{name:'Load saved site profiles'}));await screen.findByRole('option',{name:/profile · saved version/});fireEvent.change(screen.getByLabelText('Saved site profile'),{target:{value:'profile'}});fireEvent.change(screen.getByLabelText('Input units'),{target:{value:'mm'}});for(const [field,value] of Object.entries({width:'300',depth:'400',height:'3000',east:'5000',north:'0',up:'1500',yaw:'0'}))fireEvent.change(screen.getByLabelText(`Box 1 ${field}`),{target:{value}});}
async function validate(){await enter();fireEvent.click(screen.getByRole('button',{name:'Validate and review geometry'}));await screen.findByRole('button',{name:'Create proposal version'});}
it('authors a new typed proposal then requires renderer confirmation, approval, Apply and separate exact Save',async()=>{
 await validate();expect(screen.getByText('Draft component count: 1')).toBeVisible();expect(screen.queryByRole('button',{name:'Approve concept and Apply to draft'})).toBeNull();expect(screen.getByRole('button',{name:'Save reviewed draft'})).toBeDisabled();expect(api.post).toHaveBeenCalledOnce();expect(api.post.mock.calls[0][1].boxes[0].dimensions).toEqual([300,400,3000]);
 fireEvent.click(screen.getByRole('button',{name:'Create proposal version'}));fireEvent.click(await screen.findByRole('button',{name:'Review proposal'}));expect(screen.getByText('Draft component count: 1')).toBeVisible();expect(api.post).toHaveBeenCalledTimes(2);fireEvent.click(screen.getByRole('button',{name:'Generate draft preview'}));await screen.findByRole('region',{name:'Specialist candidate review'});const apply=screen.getByRole('button',{name:'Approve concept and Apply to draft'});fireEvent.click(screen.getByLabelText('I reviewed this candidate, its dimensions and conceptual limitations.'));expect(apply).toBeDisabled();act(()=>window.dispatchEvent(new CustomEvent('geoai:specialist-preview-rendered',{detail:{candidateId:'a'.repeat(64),projectId:project.id,scenarioId:scenario.id,revisionId:1,ok:true}})));fireEvent.click(apply);await screen.findByText('Draft component count: 2');expect(api.post.mock.calls.some(([path])=>String(path).endsWith('/model-revisions'))).toBe(false);fireEvent.click(screen.getByRole('button',{name:'Save reviewed draft'}));await screen.findByText('Saved in revision 2');expect(api.post.mock.calls.at(-1)![1].specialist_preview.proposal_version_id).toBe('synthetic-proposal');expect(api.post.mock.calls.some(([path])=>String(path).endsWith('/build'))).toBe(false);
});
it('cancels an authoring review without creating records or changing the draft',async()=>{await validate();fireEvent.click(screen.getByRole('button',{name:'Cancel authoring'}));expect(screen.queryByRole('button',{name:'Create proposal version'})).toBeNull();expect(screen.getByText('Draft component count: 1')).toBeVisible();expect(api.post).toHaveBeenCalledOnce();expect(screen.getByRole('button',{name:'Save reviewed draft'})).toBeDisabled();});
it('rejects missing dimensions without sending a proposal request',async()=>{await enter();fireEvent.change(screen.getByLabelText('Box 1 width'),{target:{value:''}});fireEvent.click(screen.getByRole('button',{name:'Validate and review geometry'}));expect(await screen.findByRole('alert')).toHaveTextContent('all finite dimensions');expect(api.post).not.toHaveBeenCalled();});
it('explicitly retries the same creation key and prevents silent model save after storage failure',async()=>{await validate();api.post.mockRejectedValueOnce(Error('Synthetic storage unavailable'));fireEvent.click(screen.getByRole('button',{name:'Create proposal version'}));await screen.findByText('Synthetic storage unavailable');expect(screen.getByRole('button',{name:'Edit inputs'})).toBeDisabled();fireEvent.click(screen.getByRole('button',{name:'Retry same proposal creation'}));await screen.findByRole('button',{name:'Review proposal'});expect(api.post.mock.calls[1][1]).toEqual(api.post.mock.calls[2][1]);expect(screen.getByText('Draft component count: 1')).toBeVisible();expect(screen.getByRole('button',{name:'Save reviewed draft'})).toBeDisabled();});
it('does not use stale or foreign saved site profiles or start a retrieval',async()=>{api.get.mockImplementation(async path=>String(path).endsWith('/site-profiles')?{profiles:[{id:'old',current:false,version:{id:'v',projectId:String(project.id),selectionVersion:{id:'s'}}},{id:'foreign',current:true,version:{id:'v2',projectId:'999',selectionVersion:{id:'s'}}}]}:{revisions:[]});render(<Workspace/>);await screen.findByText('Draft component count: 1');fireEvent.click(screen.getByText('Create a box proposal'));fireEvent.click(screen.getByRole('button',{name:'Load saved site profiles'}));await waitFor(()=>expect(screen.getByText(/No current saved site profile is available/)).toBeVisible());expect(screen.getAllByRole('option').some(o=>o.textContent?.includes('foreign'))).toBe(false);expect(api.post).not.toHaveBeenCalled();});
it('warns before reload while authoring fields are unsent',async()=>{await enter();const event=new Event('beforeunload',{cancelable:true});window.dispatchEvent(event);expect(event.defaultPrevented).toBe(true);expect(api.post).not.toHaveBeenCalled();});
it('ignores a canceled delayed validation without storing or applying',async()=>{await enter();let finish!:(value:ReturnType<typeof authoringReview>)=>void;api.post.mockImplementationOnce((_path,request)=>new Promise(resolve=>{finish=()=>resolve(authoringReview(doc,request));}));fireEvent.click(screen.getByRole('button',{name:'Validate and review geometry'}));fireEvent.click(screen.getByRole('button',{name:'Cancel request'}));await act(async()=>finish(authoringReview(doc)));expect(screen.queryByRole('button',{name:'Create proposal version'})).toBeNull();expect(screen.getByText('Draft component count: 1')).toBeVisible();expect(api.post).toHaveBeenCalledOnce();});

async function enableAi(){
 fireEvent.click(screen.getByText('Optional Nebius-assisted review'));
 api.get.mockResolvedValueOnce({available:true,message:'Configured; provider health unverified'});
 fireEvent.click(screen.getByRole('button',{name:'Check specialist AI availability'}));
 await screen.findByText('Configured; provider health unverified');
 fireEvent.change(screen.getByLabelText('AI review instruction'),{target:{value:'Review these explicit conceptual column dimensions'}});
}
it('keeps unavailable AI separate from working deterministic authoring',async()=>{
 await enter();fireEvent.click(screen.getByText('Optional Nebius-assisted review'));
 api.get.mockResolvedValueOnce({available:false,message:'AI unavailable — awaiting activation'});
 fireEvent.click(screen.getByRole('button',{name:'Check specialist AI availability'}));await screen.findByText('AI unavailable — awaiting activation');
 expect(screen.getByRole('button',{name:'Request Nebius review'})).toBeDisabled();expect(api.post).not.toHaveBeenCalled();
 fireEvent.click(screen.getByRole('button',{name:'Validate and review geometry'}));await screen.findByRole('button',{name:'Create proposal version'});
 expect(api.post.mock.calls[0][0]).toMatch(/\/validate$/);
});
it('uses mocked Nebius review only on explicit request and leaves model/persistence untouched',async()=>{
 await enter();await enableAi();
 api.post.mockImplementationOnce((_path,body)=>({request:body.request,review:authoringReview(doc,body.request),provider:'nebius',model:'zai-org/GLM-5.3-Flash',persisted:false}));
 fireEvent.click(screen.getByRole('button',{name:'Request Nebius review'}));await screen.findByRole('button',{name:'Create proposal version'});
 expect(api.post.mock.calls[0][0]).toMatch(/\/suggest$/);expect(api.post.mock.calls[0][1].request.boxes[0].dimensions).toEqual([300,400,3000]);
 expect(screen.getByText('Draft component count: 1')).toBeVisible();expect(screen.getByRole('button',{name:'Save reviewed draft'})).toBeDisabled();expect(api.post).toHaveBeenCalledOnce();
});
it('blocks a provider response for a different revision rather than falling back',async()=>{
 await enter();await enableAi();api.post.mockImplementationOnce((_path,body)=>({request:{...body.request,source_revision_id:999},review:authoringReview(doc,body.request),provider:'nebius',model:'zai-org/GLM-5.3-Flash',persisted:false}));
 fireEvent.click(screen.getByRole('button',{name:'Request Nebius review'}));expect(await screen.findByRole('alert')).toHaveTextContent('source identity');expect(api.post).toHaveBeenCalledOnce();expect(screen.queryByRole('button',{name:'Create proposal version'})).toBeNull();
});
it('preserves inputs after AI failure, permits explicit retry, and never silently invokes manual mode',async()=>{
 await enter();await enableAi();api.post.mockRejectedValueOnce(Error('AI unavailable — retry manually'));
 fireEvent.click(screen.getByRole('button',{name:'Request Nebius review'}));await screen.findByText('AI unavailable — retry manually');
 expect(screen.getByText('AI review failed · inputs retained · no automatic retry, Apply or Save.')).toBeVisible();
 expect(screen.getByLabelText('Box 1 width')).toHaveValue('300');expect(api.post).toHaveBeenCalledOnce();
 api.post.mockImplementationOnce((_path,body)=>({request:body.request,review:authoringReview(doc,body.request),provider:'nebius',model:'zai-org/GLM-5.3-Flash',persisted:false}));
 fireEvent.click(screen.getByRole('button',{name:'Request Nebius review'}));await screen.findByRole('button',{name:'Create proposal version'});
 expect(api.post.mock.calls[0][1].request.client_request_id).not.toBe(api.post.mock.calls[1][1].request.client_request_id);expect(api.post.mock.calls.every(([p])=>String(p).endsWith('/suggest'))).toBe(true);
});
