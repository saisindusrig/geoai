"use client";
import {useEffect,useLayoutEffect,useRef} from 'react';
import type {EditableModelEditor} from './useEditableModelEditor';
import type {ToolResult} from '@/lib/site-assistant';
import {api} from '@/lib/api';
import {attachmentOf} from '@/lib/platform-attachments';

/** Position-only bridge to the existing inspector, never a model writer. */
export function useAssistantPositionPreview(editor:EditableModelEditor,projectId:number|undefined,openInspector:()=>void){
 const live=useRef({editor,projectId,openInspector}),sequence=useRef(0);
 useLayoutEffect(()=>{live.current={editor,projectId,openInspector};});
 useEffect(()=>{
  let timer:number|undefined;
  const report=(message:string)=>window.dispatchEvent(new CustomEvent('geoai:assistant-preview-status',{detail:message}));
  const cancel=()=>{sequence.current++;window.clearTimeout(timer);};
  const receive=async(event:Event)=>{
   cancel();const request=sequence.current;
   const proposal=(event as CustomEvent<ToolResult>).detail;
   const source=live.current.editor, id=live.current.projectId;
   const valid=()=>{const e=live.current.editor;return request===sequence.current&&live.current.projectId===id&&e.document===source.document&&e.baseRevision?.id===source.baseRevision?.id&&!e.dirty&&!e.inspectorPending&&!e.loading&&!e.loadError&&!e.saving&&!e.comparison&&!e.platformPreview&&!e.aiPreview;};
   if(!proposal||!id||proposal.projectId!==id||proposal.revisionId!==source.baseRevision?.id||!valid()){report('Preview rejected: editor state has changed. Request a fresh preview.');return;}
   const original=source.document?.components.find(c=>c.id===proposal.componentId);
   if(!original||original.locked||!original.visible||attachmentOf(original)||!proposal.documentHash||!Array.isArray(proposal.after)||proposal.after.length!==3||!proposal.after.every(v=>Number.isFinite(v)&&Math.abs(v)<=100000)||JSON.stringify(original.transform.position)!==JSON.stringify(proposal.before)){report('Preview rejected: invalid position or unavailable independent object.');return;}
   try{
    const response=await api.post<{project:{documentHash:string;stale:boolean}}>('/api/assistant/context',{page:`/projects/${id}/workspace`,project_id:id,revision_id:proposal.revisionId,selected_ids:[original.id],dirty:false});
    if(!valid())return;
    if(response.project?.stale||response.project?.documentHash!==proposal.documentHash)throw Error('Saved source changed.');
    live.current.editor.selectMany([original.id]);live.current.openInspector();
    let attempts=0;
    const deliver=()=>{
     if(!valid())return;
     if(window.document.querySelector('[aria-label="Component edit form"]')?.getAttribute('data-component-id')===original.id)window.dispatchEvent(new CustomEvent('geoai:assistant-preview-ready',{detail:proposal}));
     else if(++attempts<30)timer=window.setTimeout(deliver,50);
     else report('Inspector unavailable. Open Inspect and request the preview again.');
    };
    timer=window.setTimeout(deliver,50);
   }catch{if(valid())report('Saved source verification failed. No model change applied.');}
  };
  window.addEventListener('geoai:assistant-position-preview',receive);
  window.addEventListener('geoai:assistant-preview-cancel',cancel);
  return()=>{cancel();window.removeEventListener('geoai:assistant-position-preview',receive);window.removeEventListener('geoai:assistant-preview-cancel',cancel);};
 },[]);
}
