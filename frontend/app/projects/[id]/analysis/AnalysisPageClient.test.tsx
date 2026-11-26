// @vitest-environment jsdom
import {act,cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {afterEach,beforeEach,expect,it,vi} from 'vitest';
import Analysis from './AnalysisPageClient';
const m=vi.hoisted(()=>({project:31,get:vi.fn(),post:vi.fn(),load:vi.fn()}));
vi.mock('next/navigation',()=>({useParams:()=>({id:String(m.project)})}));
vi.mock('next/dynamic',()=>({default:()=>()=> <div>Map surface</div>}));
vi.mock('@/hooks/useProjectData',()=>({useProjectData:()=>({project:{id:m.project},summaryStats:{},loading:false,load:m.load})}));
vi.mock('@/lib/api',()=>({api:{getOptional:m.get,post:m.post}}));
vi.mock('@/components/project-results/ProjectResultShell',()=>({default:({children}:{children:React.ReactNode})=><div>{children}</div>}));
beforeEach(()=>{vi.clearAllMocks();m.project=31;m.get.mockResolvedValue(null);vi.stubEnv('NEXT_PUBLIC_LOCAL_SYNTHETIC','false')});afterEach(()=>{cleanup();vi.unstubAllEnvs()});
it('explains the local execution restriction and makes no analysis POST',async()=>{vi.stubEnv('NEXT_PUBLIC_LOCAL_SYNTHETIC','true');render(<Analysis/>);await screen.findByText(/Site analysis execution is unavailable/);const button=screen.getByRole('button',{name:'Run Site Analysis'});expect(button).toBeDisabled();fireEvent.click(button);expect(m.post).not.toHaveBeenCalled()});
it('offers retry for a failed saved-analysis read without claiming zero area or site safety',async()=>{m.get.mockRejectedValueOnce(new Error('SYNTHETIC read failure'));render(<Analysis/>);expect(await screen.findByRole('alert')).toHaveTextContent('No analysis conclusion');m.get.mockResolvedValueOnce({area_sqm:null,perimeter_m:null,risks_json:[]});fireEvent.click(screen.getByRole('button',{name:'Retry saved analysis'}));await screen.findByText('No risk findings supplied. This does not establish site safety.');expect(screen.queryByText('0 m²')).toBeNull()});
it('suppresses late results after leaving the source project',async()=>{
 let resolve!:(v:unknown)=>void;m.get.mockResolvedValue({risks_json:[]});m.post.mockReturnValue(new Promise(r=>{resolve=r}));const view=render(<Analysis/>);await waitFor(()=>expect(screen.getByRole('button',{name:'Run Site Analysis'})).toBeEnabled());fireEvent.click(screen.getByRole('button',{name:'Run Site Analysis'}));fireEvent.click(screen.getByRole('button',{name:'Analyzing site…'}));expect(m.post).toHaveBeenCalledTimes(1);m.project=32;m.get.mockResolvedValue(null);view.rerender(<Analysis/>);await act(async()=>resolve({risks_json:['OLD PROJECT RISK']}));expect(screen.queryByText('OLD PROJECT RISK')).toBeNull();expect(m.load).not.toHaveBeenCalled();
});
