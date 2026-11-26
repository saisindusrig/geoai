"use client";
import type {EditableModelEditor} from '@/hooks/useEditableModelEditor';
import {Button} from '@/components/ui/button';
import {COMPONENT_SIZES} from '@/lib/local-sandbox';
export default function ManualComponentControls({editor,onInspect}:{editor:EditableModelEditor;onInspect:()=>void}){
 const protectedSource=editor.document?.components.some(c=>c.locked||c.parent_id||!['box','cylinder'].includes(c.geometry.kind));
 const disabled=!editor.document||protectedSource||editor.loading||!!editor.loadError||editor.saving||editor.saveConflict||editor.saveUnconfirmed||editor.inspectorPending||!!editor.platformPreview||!!editor.aiPreview||!!editor.comparison;
 return <details className="m-3 rounded border border-border p-3 text-xs"><summary>Create conceptual component</summary>
 <p className="my-2 text-muted-foreground">Existing box primitives · metres / local ENU · no materials, connections or engineering adequacy declared. Adding changes the draft only. Inspect → Preview → Apply field changes, then Save model separately.</p>
 {(['column','beam'] as const).map(kind=><Button key={kind} size="sm" variant="secondary" className="mb-2 w-full" disabled={disabled} onClick={()=>{editor.addStructuralComponent(kind);onInspect();}}>Add conceptual {kind} to draft ({COMPONENT_SIZES[kind].join(' × ')} m)</Button>)}
 </details>;
}
