// @vitest-environment jsdom
import {act,cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {afterEach,beforeEach,expect,it,vi} from 'vitest';
import CostPage from './page';
const m=vi.hoisted(()=>({project:31,scenario:1,get:vi.fn(),select:vi.fn()}));
vi.mock('next/navigation',()=>({useParams:()=>({id:String(m.project)})}));
vi.mock('@/hooks/useProjectData',()=>({useProjectData:()=>({project:{id:m.project},scenario:m.scenario?{id:m.scenario}:null,scenarios:[],scenarioSummaries:[],selectScenario:m.select,estimate:{id:99,design_scenario_id:1,line_items:[{item_name:'Old estimate'}]},calc:null,summaryStats:{},loading:false,load:vi.fn()})}));
vi.mock('@/lib/api',()=>({api:{getOptional:m.get},authRequired:()=>true,getAuthToken:()=>null}));
vi.mock('@/components/project-results/ProjectResultShell',()=>({default:({children}:{children:React.ReactNode})=><div>{children}</div>}));
vi.mock('@/components/ui/download-button',()=>({DownloadButton:({path,children}:{path:string;children:React.ReactNode})=><button data-path={path}>{children}</button>}));
const estimate=(scenario:number,name:string)=>({id:scenario,design_scenario_id:scenario,line_items:[{item_name:name,category:'structure',quantity:1,rate:25,unit:'m3'}]});
function deferred<T>(){let resolve!:(v:T)=>void;const promise=new Promise<T>(r=>{resolve=r});return{promise,resolve};}
beforeEach(()=>{vi.clearAllMocks();m.project=31;m.scenario=1;m.get.mockResolvedValue(null)});
afterEach(cleanup);
it('hides the previous scenario immediately and does not replace missing data with the hook fallback',async()=>{
 m.get.mockResolvedValueOnce(estimate(1,'SYNTHETIC first cost'));const view=render(<CostPage/>);await screen.findByText('SYNTHETIC first cost');
 const second=deferred<unknown>();m.get.mockReturnValueOnce(second.promise);m.scenario=2;view.rerender(<CostPage/>);
 expect(screen.queryByText('SYNTHETIC first cost')).toBeNull();expect(screen.getByRole('status')).toHaveTextContent('Loading costs');
 await act(async()=>{second.resolve(null)});expect(await screen.findByText('No cost data yet')).toBeVisible();expect(screen.queryByText('Old estimate')).toBeNull();
});
it('shows a retryable load failure with no stale estimate and exports the selected scenario only',async()=>{
 m.get.mockRejectedValueOnce(new Error('SYNTHETIC offline'));render(<CostPage/>);expect(await screen.findByRole('alert')).toHaveTextContent('SYNTHETIC offline');
 m.get.mockResolvedValueOnce(estimate(1,'SYNTHETIC recovered'));fireEvent.click(screen.getByRole('button',{name:'Retry cost data'}));await screen.findByText('SYNTHETIC recovered');
 expect(screen.getByRole('button',{name:'Export CSV'})).toHaveAttribute('data-path','/api/projects/31/exports/csv?scenario_id=1');
});
it('rejects an estimate returned for the wrong scenario',async()=>{m.scenario=2;m.get.mockResolvedValue(estimate(1,'Wrong source'));render(<CostPage/>);expect(await screen.findByRole('alert')).toHaveTextContent('does not match');expect(screen.queryByText('Wrong source')).toBeNull()});
it('does not request project-latest costs when no scenario is selected',async()=>{m.scenario=0;render(<CostPage/>);await screen.findByText('No cost data yet');expect(m.get).not.toHaveBeenCalled()});
it('ignores a late estimate response from the prior project',async()=>{
 const old=deferred<unknown>();m.get.mockReturnValueOnce(old.promise);const view=render(<CostPage/>);await waitFor(()=>expect(m.get).toHaveBeenCalledTimes(1));m.project=32;m.get.mockResolvedValueOnce(estimate(1,'Current project'));view.rerender(<CostPage/>);await screen.findByText('Current project');await act(async()=>{old.resolve(estimate(1,'Prior project'))});expect(screen.queryByText('Prior project')).toBeNull();
});

it('renders null-rate BOQ rows as Unknown (rate missing) with Partial planning total', async () => {
 m.get.mockResolvedValueOnce({
  id: 1,
  design_scenario_id: 1,
  line_items: [
   { item_code: 'C1', item_name: 'Concrete M25', category: 'structure', quantity: 2, rate: 500, amount: 1000, unit: 'm3', pricing_status: 'priced' },
   { item_code: 'U1', item_name: 'Unknown fixture', category: 'finishing', quantity: 3, rate: null, amount: null, unit: 'nos', pricing_status: 'unknown' },
  ],
  cost_summary: {
   direct_cost: 1000,
   contingency_percent: 10,
   contingency: 100,
   design_survey_approval: 60,
   total_low: 986,
   total_medium: 1160,
   total_high: 1508,
   currency: 'INR',
   unpriced_item_count: 1,
   unpriced_item_codes: ['U1'],
   total_status: 'PARTIAL_EXCLUSIONS',
  },
 });
 render(<CostPage />);
 await screen.findByText('Unknown fixture');
 expect(screen.getByText('Partial planning total')).toBeVisible();
 expect(screen.getAllByText('Unknown (rate missing)').length).toBe(2);
 expect(screen.getByText(/Partial subtotal/)).toBeVisible();
});
