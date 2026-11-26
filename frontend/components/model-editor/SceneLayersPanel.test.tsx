import {useState} from 'react';
import {cleanup,fireEvent,render,screen} from '@testing-library/react';
import {afterEach,expect,it} from 'vitest';
import SceneLayersPanel from './SceneLayersPanel';
import type {EditableModelEditor} from '@/hooks/useEditableModelEditor';
import type {EditableModelDocument} from '@/lib/types';
afterEach(cleanup);
function Harness({projectId=1,pending=false}:{projectId?:number;pending?:boolean}){const [doc,setDoc]=useState({project_id:1,components:[{id:'a',name:'column-nw',category:'column',visible:true,locked:false,geometry:{kind:'box',size:[1,1,2]},transform:{position:[0,0,0],rotation_deg:[0,0,0],scale:[1,1,1]},material:{name:'Concept',color:'#808080',roughness:.5,metalness:0}},{id:'b',name:'column-se',category:'column',visible:false,locked:false,geometry:{kind:'box',size:[1,1,2]},transform:{position:[4,0,0],rotation_deg:[0,0,0],scale:[1,1,1]},material:{name:'Concept',color:'#808080',roughness:.5,metalness:0}}]} as EditableModelDocument);const [selectedIds,selectMany]=useState(['a']);return <SceneLayersPanel editor={{document:{...doc,project_id:projectId},inspectorPending:pending,selectedIds,commit:setDoc,selectMany,select:(id:string)=>selectMany([id]),dirty:false} as unknown as EditableModelEditor}/>;}
it('searches readable names and IDs, filters selected members and preserves the original hidden state on restore',()=>{render(<Harness/>);fireEvent.change(screen.getByLabelText('Search scene components'),{target:{value:'Column NW'}});expect(screen.getByRole('button',{name:'Column NW'})).toBeVisible();fireEvent.change(screen.getByLabelText('Component filter'),{target:{value:'selected'}});expect(screen.queryByRole('button',{name:'Column SE'})).toBeNull();fireEvent.click(screen.getByRole('button',{name:'Hide Column NW'}));expect(screen.getByText('2 objects · 0 visible · 2 hidden')).toBeVisible();fireEvent.click(screen.getByRole('button',{name:'Restore previous visibility'}));expect(screen.getByText('2 objects · 1 visible · 1 hidden')).toBeVisible();});
it('isolates and restores through inspector events without revealing originally hidden components',()=>{render(<Harness/>);fireEvent(window,new CustomEvent('geoai:layer-action',{detail:'isolate'}));fireEvent(window,new CustomEvent('geoai:layer-action',{detail:'restore'}));expect(screen.getByText('2 objects · 1 visible · 1 hidden')).toBeVisible();});
it('does not reuse a visibility snapshot in another project with matching object IDs',()=>{
 const view=render(<Harness projectId={1}/>);fireEvent(window,new CustomEvent('geoai:layer-action',{detail:'isolate'}));
 expect(screen.getByRole('button',{name:'Restore previous visibility'})).toBeInTheDocument();
 view.rerender(<Harness projectId={2}/>);expect(screen.queryByRole('button',{name:'Restore previous visibility'})).toBeNull();
});
it('preserves inspector drafts by rejecting conflicting layer mutations',()=>{
 render(<Harness pending/>);fireEvent(window,new CustomEvent('geoai:layer-action',{detail:'hide'}));
 fireEvent.click(screen.getByRole('button',{name:'Hide Column NW'}));
 expect(screen.getByText('2 objects · 1 visible · 1 hidden')).toBeInTheDocument();expect(screen.getByRole('status')).toHaveTextContent('Resolve pending');
});
