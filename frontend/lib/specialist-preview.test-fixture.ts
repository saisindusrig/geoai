/** New synthetic display objects only. No historical JSON or verified calculations. */
import type {EditableModelDocument} from './types';
import {boxComponent} from './supervised-primitive';
import type {SpecialistCandidate} from './specialist-preview';
export const specialistHashes={proposal_hash:'1'.repeat(64),dependency_hash:'2'.repeat(64),validation_hash:'3'.repeat(64)};
export function syntheticSpecialist(source:EditableModelDocument,revision=1,version='synthetic-proposal'):SpecialistCandidate{
 const added=boxComponent('column','synthetic-design:column',[.3,.4,3],[5,0,1.5]);added.quantity={included:false};added.metadata={draftProposalVersionId:version,engineeringStatus:'UNVALIDATED'};
 const candidate=structuredClone(source);candidate.components.push(added);if(candidate.structural_layout)delete candidate.structural_layout.approval;
 const binding={...specialistHashes,scenario_id:source.scenario_id!,source_revision_id:revision,require_approved:true,proposal_version_id:version,candidate_id:'a'.repeat(64),candidate_hash:'b'.repeat(64),source_hash:'c'.repeat(64)};
 return {kind:'specialist_draft_preview',...binding,project_id:source.project_id!,source_document:structuredClone(source),candidate_document:candidate,added_component_ids:[added.id],approval:{proposalVersionId:version,proposalHash:specialistHashes.proposal_hash,dependencyHash:specialistHashes.dependency_hash,validationHash:specialistHashes.validation_hash,alternativeId:null,acknowledgedAssumptionVersionIds:['synthetic-assumption'],expectedModelRevisionId:String(revision),clientRequestId:'synthetic-approval'},binding,persisted:false,validation:{geometry:'SCREENED',engineering:'UNVALIDATED'},warnings:['SYNTHETIC TEST DISPLAY ONLY · no engineering calculation.']};
}
