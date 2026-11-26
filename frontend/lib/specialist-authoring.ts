import type {EditableModelDocument} from './types';
import type {ProposalView} from './generated/stage1';
import {sameSavedDocument} from './revision-comparison';
import {verifyAppendOnlyCandidate} from './specialist-preview';
export type AuthoredBox={id:string;role:'BOX'|'COLUMN'|'BEAM';dimensions:number[];center:number[];heading_deg:number};
export type AuthoringRequest={client_request_id:string;scenario_id:number;source_revision_id:number;site_selection_version_id:string;site_profile_version_id:string;title:string;units:'m'|'cm'|'mm';boxes:AuthoredBox[]};
export type AuthoringReview={kind:'specialist_authoring_review';project_id:number;scenario_id:number;source_revision_id:number;client_request_id:string;reserved_proposal_version_id:string;review_hash:string;source_document:EditableModelDocument;candidate_document:EditableModelDocument;added_component_ids:string[];persisted:false;warnings:string[]};
export type AuthoringCreated={project_id:number;scenario_id:number;source_revision_id:number;client_request_id:string;proposal:ProposalView;model_persisted:false;deduplicated:boolean};
export function verifyAuthoringReview(p:AuthoringReview,source:EditableModelDocument,request:AuthoringRequest){
 if(!p||p.kind!=='specialist_authoring_review'||p.project_id!==source.project_id||p.scenario_id!==request.scenario_id||p.source_revision_id!==request.source_revision_id||p.client_request_id!==request.client_request_id||p.persisted!==false||!p.review_hash||!/^[a-f0-9]{64}$/.test(p.review_hash)||!p.reserved_proposal_version_id||!/^[A-Za-z0-9_.:-]{1,128}$/.test(p.reserved_proposal_version_id)||!Array.isArray(p.warnings)||!p.warnings.every(v=>typeof v==='string')||!sameSavedDocument(source,p.source_document))throw Error('Authoring review did not confirm the active saved context. Nothing stored or applied.');
 verifyAppendOnlyCandidate(source,p.candidate_document,p.added_component_ids,p.reserved_proposal_version_id);
 return structuredClone(p);
}
