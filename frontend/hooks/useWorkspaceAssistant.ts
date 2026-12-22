"use client";
import {useEffect,useLayoutEffect,useRef} from 'react';
import type {EditableModelEditor} from '@/hooks/useEditableModelEditor';
import {api} from '@/lib/api';
import {matchesWorkspace,outcome,projectAgentPreviewPath,type WorkspaceCommand} from '@/lib/workspace-assistant';
import {isPrimitive,primitiveStatus} from '@/lib/primitive-status';
export function useWorkspaceAssistant(editor:EditableModelEditor,projectId?:number,previewActive=false){
 const pending=useRef<WorkspaceCommand|null>(null),alive=useRef(true);
 const received=useRef(new Set<string>()), deferred=useRef(new Set<()=>void>());
 const latest=useRef({editor,projectId,previewActive});
 useLayoutEffect(()=>{latest.current={editor,projectId,previewActive};},[editor,projectId,previewActive]);
 useEffect(()=>{alive.current=true;const stops=deferred.current;return()=>{alive.current=false;pending.current=null;for(const stop of stops)stop();stops.clear();};},[]);
 useEffect(()=>{
  const receive=async(event:Event)=>{
   const command=(event as CustomEvent<WorkspaceCommand>).detail;
   if(!command||typeof command.actionId!=='string'||!command.actionId||!Array.isArray(command.componentIds)||!command.componentIds.every(id=>typeof id==='string')||!command.validation||typeof command.validation.name!=='string'||!command.validation.arguments||typeof command.validation.arguments!=='object'||!['open_project','select_components','focus_components','switch_workspace_view','show_saved_result','prepare_primitive_preview','prepare_beam_preview','cancel_primitive_preview'].includes(command.operation)){
    window.dispatchEvent(new CustomEvent('geoai:assistant-preview-status',{detail:'Malformed workspace proposal rejected. No action performed.'}));return;
   }
   if(!projectId||command.projectId!==projectId)return;
   const sourceDocument=editor.document;
   if(received.current.has(command.actionId))return;
   received.current.add(command.actionId);
   if(command.expiresAt&&Date.now()>command.expiresAt){outcome(command,false,'Workspace command expired. No action performed.');return;}
   const cancelling=command.operation==='cancel_primitive_preview';
   if(!matchesWorkspace(command,projectId,editor.baseRevision?.id,!cancelling&&(editor.dirty||editor.inspectorPending||previewActive||!!editor.aiPreview||!!editor.platformPreview||!!editor.comparison))){outcome(command,false,'Workspace revision or draft changed. No action performed.');return;}
   try{
    const current=command.agentRunId
     ? await api.get<WorkspaceCommand>(projectAgentPreviewPath(projectId,command.agentRunId))
     : await api.post<WorkspaceCommand>('/api/assistant/workspace/validate',{page:`/projects/${projectId}/workspace`,project_id:projectId,revision_id:editor.baseRevision?.id,selected_ids:editor.selectedIds,dirty:editor.dirty||editor.inspectorPending,name:command.validation.name,arguments:command.validation.arguments,action_id:command.actionId});
    const live=latest.current,e=live.editor;
    if((command.expiresAt&&Date.now()>command.expiresAt)||!alive.current||e.document!==sourceDocument||current.actionId!==command.actionId||current.projectId!==command.projectId||current.revisionId!==command.revisionId||current.operation!==command.operation||JSON.stringify(current.componentIds)!==JSON.stringify(command.componentIds)||current.documentHash!==command.documentHash||e.saving||e.loading||e.loadError||!matchesWorkspace(command,live.projectId??0,e.baseRevision?.id,!cancelling&&(e.dirty||e.inspectorPending||live.previewActive||!!e.aiPreview||!!e.platformPreview||!!e.comparison)))throw Error('Saved source changed.');
    if(cancelling){const p=e.platformPreview?.proposal;if(!p||e.platformPreview!==editor.platformPreview)throw Error('No matching temporary component preview is active. Applied or saved geometry was not removed.');primitiveStatus(p,'canceled','Canceled · temporary proposal removed. Nothing applied or saved.');e.setPlatformPreview(null);outcome(command,true,'Temporary component proposal cancelled. No model change was applied or saved.');return;}
    if(isPrimitive(command)){e.stagePrimitivePreview({...current,expiresAt:Date.now()+120000});return;}
    if(command.operation==='open_project'){outcome(command,true,`Opened ${command.projectName} · saved revision ${command.revisionId}.`);return;}
    if(command.operation==='select_components'){
     if(!command.componentIds.every(id=>e.document?.components.some(c=>c.id===id&&c.visible)))throw Error('The requested component is hidden or absent in the editor.');
     pending.current=command;e.selectMany(command.componentIds);window.dispatchEvent(new Event('geoai:selection-inspect'));return;
    }
    if(command.operation==='show_saved_result'){
     window.dispatchEvent(new Event('geoai:show-analysis'));
     // The guided panel can mount asynchronously; a bounded DOM observer only
     // delivers the exact command once the real receiver advertises readiness.
     let sent=false;
     const deliver=()=>{const l=latest.current;if(!alive.current||l.editor.document!==sourceDocument||!matchesWorkspace(command,l.projectId??0,l.editor.baseRevision?.id,l.editor.dirty||l.editor.inspectorPending)||command.expiresAt&&Date.now()>command.expiresAt){sent=true;outcome(command,false,'Workspace changed before results opened. No completion claimed.');return true;}if(!sent&&document.querySelector('[data-guided-workspace-ready="true"]')){sent=true;window.dispatchEvent(new CustomEvent('geoai:workspace-result',{detail:command}));return true;}return false;};
     if(!deliver()){let timer:number|undefined=undefined;const observer=new MutationObserver(()=>{if(deliver())stop();});const stop=()=>{observer.disconnect();window.clearTimeout(timer);deferred.current.delete(stop);};deferred.current.add(stop);observer.observe(document.body,{childList:true,subtree:true,attributes:true,attributeFilter:['data-guided-workspace-ready']});timer=window.setTimeout(()=>{stop();if(!sent)outcome(command,false,'Saved results panel is unavailable. Open Analyze / Results manually.');},8000);}return;
    }
    window.dispatchEvent(new CustomEvent('geoai:workspace-camera',{detail:command}));
   }catch(e){outcome(command,false,e instanceof Error?e.message:'Workspace validation failed.');}
  };
  window.addEventListener('geoai:workspace-command',receive);
  return()=>{window.removeEventListener('geoai:workspace-command',receive);};
 },[editor,projectId,previewActive]);
 useEffect(()=>{const c=pending.current;if(c&&((c.expiresAt&&Date.now()>c.expiresAt)||!matchesWorkspace(c,projectId??0,editor.baseRevision?.id,editor.dirty||editor.inspectorPending))){pending.current=null;outcome(c,false,'Workspace changed before selection confirmation.');return;}if(c&&c.componentIds.length===editor.selectedIds.length&&c.componentIds.every(id=>editor.selectedIds.includes(id))){pending.current=null;outcome(c,true,`Selected ${c.componentIds.map(id=>editor.document?.components.find(v=>v.id===id)?.name||id).join(', ')}.`);}},[editor.selectedIds,editor.document,editor.baseRevision?.id,editor.dirty,editor.inspectorPending,projectId]);
}
