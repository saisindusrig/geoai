import type {EditableModelDocument} from './types';
import type {ApplicationApproval} from './generated/stage1';
import {sameSavedDocument} from './revision-comparison';
import {validateAttachments} from './platform-attachments';
export type SpecialistRequest={scenario_id:number;source_revision_id:number;proposal_hash:string;dependency_hash:string;validation_hash:string;require_approved?:boolean};
export type SpecialistBinding=SpecialistRequest&{proposal_version_id:string;candidate_id:string;candidate_hash:string;source_hash:string};
export type SpecialistCandidate={kind:'specialist_draft_preview';candidate_id:string;candidate_hash:string;source_hash:string;project_id:number;scenario_id:number;source_revision_id:number;proposal_version_id:string;source_document:EditableModelDocument;candidate_document:EditableModelDocument;added_component_ids:string[];approval:ApplicationApproval;binding:SpecialistBinding;persisted:false;warnings:string[];validation:{geometry:'SCREENED';engineering:'UNVALIDATED'}};
export const specialistRequest=(b:SpecialistRequest,approved:boolean):SpecialistRequest=>({scenario_id:b.scenario_id,source_revision_id:b.source_revision_id,proposal_hash:b.proposal_hash,dependency_hash:b.dependency_hash,validation_hash:b.validation_hash,require_approved:approved});
export async function boundedSpecialistRequest<T>(promise:Promise<T>,timeout=15000,message='Specialist request timed out. No draft change confirmed. Concept approval may have been recorded; inspect before retrying.'):Promise<T>{
 let timer:ReturnType<typeof setTimeout>|undefined;
 try{return await Promise.race([promise,new Promise<T>((_resolve,reject)=>{timer=setTimeout(()=>reject(Error(message)),timeout);})]);}
 finally{clearTimeout(timer);}
}
export function verifySpecialistCandidate(p:SpecialistCandidate,source:EditableModelDocument,revision:number,version:string,request:SpecialistRequest){
 const fail=()=>{throw Error('Specialist candidate identity or geometry is invalid. Nothing applied.');};
 if(!p||p.kind!=='specialist_draft_preview'||p.persisted!==false||p.project_id!==source.project_id||p.scenario_id!==source.scenario_id||p.source_revision_id!==revision||p.proposal_version_id!==version||![p.candidate_id,p.candidate_hash,p.source_hash].every(v=>typeof v==='string'&&/^[a-f0-9]{64}$/.test(v))||!sameSavedDocument(source,p.source_document)||!p.candidate_document||p.validation?.engineering!=='UNVALIDATED'||p.validation?.geometry!=='SCREENED'||!Array.isArray(p.warnings)||!p.warnings.every(w=>typeof w==='string'))return fail();
 verifyAppendOnlyCandidate(source,p.candidate_document,p.added_component_ids,version);
 const a=p.approval,b=p.binding;
 if(!a||!b||a.proposalVersionId!==version||a.expectedModelRevisionId!==String(revision)||a.alternativeId!==null||!Array.isArray(a.acknowledgedAssumptionVersionIds)||!a.acknowledgedAssumptionVersionIds.every(v=>typeof v==='string')||typeof a.clientRequestId!=='string'||a.proposalHash!==request.proposal_hash||a.dependencyHash!==request.dependency_hash||a.validationHash!==request.validation_hash||b.proposal_hash!==request.proposal_hash||b.dependency_hash!==request.dependency_hash||b.validation_hash!==request.validation_hash||b.scenario_id!==source.scenario_id||b.source_revision_id!==revision||b.proposal_version_id!==version||b.candidate_id!==p.candidate_id||b.candidate_hash!==p.candidate_hash||b.source_hash!==p.source_hash||b.require_approved!==true)return fail();
 return structuredClone(p);
}

export function verifyAppendOnlyCandidate(source:EditableModelDocument,candidate:EditableModelDocument,addedIds:string[],version:string){
 const fail=()=>{throw Error('Invalid append-only conceptual geometry. Nothing applied.');};
 if(!candidate||!Array.isArray(candidate.components))return fail();
 const added=candidate.components.slice(source.components.length);
 if(!added||!added.length||added.length>20||!Array.isArray(addedIds)||new Set(addedIds).size!==added.length||addedIds.length!==added.length)return fail();
 const ids=new Set(source.components.map(c=>c.id));
 for(const c of added){
  if(!c||typeof c.id!=='string'||!c.id||c.id.length>128||typeof c.name!=='string'||!c.name.trim()||typeof c.category!=='string'||ids.has(c.id)||!addedIds.includes(c.id)||c.locked||!c.visible||c.parent_id!==null||c.quantity?.included!==false||c.metadata?.draftProposalVersionId!==version||c.metadata?.engineeringStatus!=='UNVALIDATED'||c.metadata?.approvalId||c.geometry?.kind!=='box'||!Array.isArray(c.geometry.size)||c.geometry.size.length!==3||!c.geometry.size.every(v=>Number.isFinite(v)&&v>0&&v<=500)||![c.transform?.position,c.transform?.rotation_deg,c.transform?.scale].every(v=>Array.isArray(v)&&v.length===3&&v.every(Number.isFinite))||c.transform.position.some(v=>Math.abs(v)>2000)||c.transform.rotation_deg.some(v=>Math.abs(v)>360)||JSON.stringify(c.transform.scale)!=='[1,1,1]'||!c.material||typeof c.material.name!=='string'||!/^#[a-f0-9]{6}$/i.test(c.material.color)||![c.material.roughness,c.material.metalness].every(v=>Number.isFinite(v)&&v>=0&&v<=1))return fail();
  ids.add(c.id);
 }
 const expected=structuredClone(source);expected.components.push(...added);if(expected.structural_layout)delete expected.structural_layout.approval;
 if(!sameSavedDocument(expected,candidate)||validateAttachments(expected).length)return fail();

}
