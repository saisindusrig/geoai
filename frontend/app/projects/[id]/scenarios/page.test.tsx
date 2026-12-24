// @vitest-environment jsdom
import {act,cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {afterEach,beforeEach,expect,it,vi} from 'vitest';
import ScenarioPage from './page';
const m=vi.hoisted(()=>({project:31,push:vi.fn(),select:vi.fn(),post:vi.fn()}));
vi.mock('next/navigation',()=>({useParams:()=>({id:String(m.project)}),useRouter:()=>({push:m.push})}));
vi.mock('@/hooks/useProjectData',()=>({useProjectData:()=>({project:{id:m.project},scenarioSummaries:[{scenario_id:1,name:'SYNTHETIC Draft',status:'draft'},{scenario_id:2,name:'SYNTHETIC A',status:'completed'},{scenario_id:3,name:'SYNTHETIC B',status:'completed'}],selectScenario:m.select,summaryStats:{},loading:false,load:vi.fn()})}));
vi.mock('@/lib/api',()=>({api:{post:m.post},authRequired:()=>true,getAuthToken:()=>null}));
vi.mock('@/components/project-results/ProjectResultShell',()=>({default:({children}:{children:React.ReactNode})=><div>{children}</div>}));
vi.mock('@/components/workspace/ScenarioComparePanel',()=>({default:()=> <div>SYNTHETIC comparison result</div>}));
beforeEach(()=>{vi.clearAllMocks();localStorage.clear();m.project=31;m.select.mockResolvedValue(true);m.post.mockResolvedValue({})});afterEach(cleanup);
it('shows drafts without AI generation and navigates only after scenario selection is confirmed',async()=>{render(<ScenarioPage/>);expect(screen.getByText('SYNTHETIC Draft')).toBeVisible();expect(screen.getByRole('checkbox',{name:'Compare SYNTHETIC Draft'})).toBeDisabled();fireEvent.click(screen.getAllByRole('button',{name:'View in studio'})[0]);await waitFor(()=>expect(m.push).toHaveBeenCalledWith('/projects/31/workspace'));expect(m.select).toHaveBeenCalledWith(expect.objectContaining({scenario_id:1}))});
it('respects canceled scenario changes without navigating',async()=>{m.select.mockResolvedValue(false);render(<ScenarioPage/>);fireEvent.click(screen.getAllByRole('button',{name:'View in studio'})[0]);await waitFor(()=>expect(m.select).toHaveBeenCalled());expect(m.push).not.toHaveBeenCalled()});
it('retains the page and offers the actual failure when scenario selection fails',async()=>{m.select.mockRejectedValue(new Error('SYNTHETIC scenario unavailable'));render(<ScenarioPage/>);fireEvent.click(screen.getAllByRole('button',{name:'View in studio'})[0]);expect(await screen.findByRole('alert')).toHaveTextContent('scenario unavailable');expect(m.push).not.toHaveBeenCalled()});
it('does not submit duplicate scenario opens',async()=>{let resolve!:(value:boolean)=>void;m.select.mockReturnValue(new Promise<boolean>(r=>{resolve=r}));render(<ScenarioPage/>);const button=screen.getAllByRole('button',{name:'View in studio'})[0];fireEvent.click(button);fireEvent.click(button);expect(m.select).toHaveBeenCalledTimes(1);await act(async()=>resolve(true));expect(m.push).toHaveBeenCalledTimes(1)});
it('clears comparison after changing selection and ignores late results after changing project',async()=>{
 let resolve!:(value:unknown)=>void;m.post.mockReturnValue(new Promise(r=>{resolve=r}));const view=render(<ScenarioPage/>);fireEvent.click(screen.getByRole('checkbox',{name:'Compare SYNTHETIC A'}));fireEvent.click(screen.getByRole('checkbox',{name:'Compare SYNTHETIC B'}));fireEvent.click(screen.getByRole('button',{name:'Compare 2'}));await waitFor(()=>expect(m.post).toHaveBeenCalledTimes(1));m.project=32;view.rerender(<ScenarioPage/>);await act(async()=>resolve({}));expect(screen.queryByText('SYNTHETIC comparison result')).toBeNull();expect(screen.getByRole('checkbox',{name:'Compare SYNTHETIC A'})).not.toBeChecked();
});
