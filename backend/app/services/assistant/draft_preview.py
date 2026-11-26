"""Read-only adapter around the existing generic specialist, never its build worker.

Only append-only independent BOX concepts on a current saved, unprotected model.
No locks, inserts, commits, files, jobs, provider calls or engineering results.
"""
from copy import deepcopy
from app.db.models import ModelRevision, Project, DesignScenario
from app.domain.ai3d import AI3DDesign
from app.domain.model_frame import same_model_frame, browser_json_numbers
from app.services.assistant.storage import owned_row, error, digest
from app.services.assistant.proposals import ProposalService
from app.services.assistant.ai3d_validation import validate_saved_design
from app.services.assistant.ai3d_executor import candidate_components
from app.services.design.editable_model import validate_document
from app.services.design.structural_layout import validate_layout


def preview_candidate(db, project_id, version_id, request):
    # Prevent ORM query autoflush even if a caller accidentally supplied a dirty
    # session. This path must never be a transaction owner or a write worker.
    with db.no_autoflush:
        return _preview_candidate(db,project_id,version_id,request)


def _preview_candidate(db, project_id, version_id, request):
    view=ProposalService().read(db,project_id,version_id)
    if not view["current"] or view["status"] not in {"READY_FOR_REVIEW","APPROVED"} or not view.get("validation") or view["validation"].get("status")!="PASSED":
        error(409,"PREVIEW_NOT_CURRENT","Review a current validated proposal. Nothing generated or saved.")
    if (request.proposal_hash,request.dependency_hash,request.validation_hash)!=(view["contentHash"],view["dependencyHash"],view["validationHash"]):
        error(409,"PREVIEW_IDENTITY_MISMATCH","Proposal evidence changed. Review the current proposal.")
    content=view["content"];context=content["context"];contract=content["contract"]
    if context.get("editorDirty") or context.get("modelRevisionId")!=str(request.source_revision_id) or context.get("scenarioId")!=str(request.scenario_id) or contract.get("sourceScenarioId")!=str(request.scenario_id) or contract.get("sourceModelRevisionId")!=str(request.source_revision_id):
        error(409,"PREVIEW_CONTEXT_MISMATCH","Proposal does not match the current saved editor context.")
    scenario=db.get(DesignScenario,request.scenario_id)
    base=db.get(ModelRevision,request.source_revision_id)
    if not scenario or scenario.project_id!=project_id or not base or base.project_id!=project_id or base.design_scenario_id!=scenario.id:
        error(404,"NOT_FOUND","Requested saved context is unavailable.")
    latest=db.query(ModelRevision).filter_by(project_id=project_id,design_scenario_id=scenario.id).order_by(ModelRevision.revision_number.desc()).first()
    if not latest or latest.id!=base.id:error(409,"STALE_PREVIEW_SOURCE","Saved model changed. Request a new preview.")
    ids=contract["assetSpecificationVersionIds"]
    if len(ids)!=1 or contract.get("parentVersionId") or view["alternatives"]:
        error(422,"DRAFT_PREVIEW_UNSUPPORTED","Only one independent append-only specification without alternatives is supported.")
    row=owned_row(db,"asset_specification_versions",project_id,ids[0])
    raw=row["payload"]
    if raw.get("assetType")!="AI3D_DESIGN" or not raw.get("ai3dDesign"):
        error(422,"DRAFT_PREVIEW_UNSUPPORTED","Use the existing specialist workflow for this design type. No build was invoked.")
    try:spec=AI3DDesign.model_validate(raw["ai3dDesign"])
    except ValueError:error(422,"DRAFT_SPEC_INVALID","Saved specialist specification is invalid; no candidate created.")
    check_bounded_spec(spec,base)
    project=db.get(Project,project_id)
    if request.require_approved:ProposalService().assert_build_current(db,project_id,version_id,str(base.id))
    summary,validation=validate_saved_design(db,project_id,context,spec)
    source,candidate,generated=build_candidate_document(project,scenario,base,spec,summary,row,version_id)
    # Recheck after bounded generation, without mutating proposal state or locking.
    end=ProposalService().read(db,project_id,version_id)
    latest=db.query(ModelRevision).filter_by(project_id=project_id,design_scenario_id=scenario.id).order_by(ModelRevision.revision_number.desc()).first()
    if not latest or latest.id!=base.id or not end["current"] or end["status"] not in {"READY_FOR_REVIEW","APPROVED"} or (end["contentHash"],end["dependencyHash"],end["validationHash"])!=(view["contentHash"],view["dependencyHash"],view["validationHash"]):error(409,"STALE_PREVIEW_SOURCE","Source changed during generation. Nothing saved.")
    source_hash=digest(source);candidate_hash=digest(candidate)
    candidate_id=digest({"project":project_id,"scenario":scenario.id,"revision":base.id,"proposal":version_id,"proposalHash":view["contentHash"],"sourceHash":source_hash,"candidateHash":candidate_hash})
    return {"kind":"specialist_draft_preview","candidate_id":candidate_id,"candidate_hash":candidate_hash,"source_hash":source_hash,
        "project_id":project_id,"scenario_id":scenario.id,"source_revision_id":base.id,"proposal_version_id":version_id,
        "source_document":source,"candidate_document":candidate,"added_component_ids":[c["id"] for c in generated],
        "approval":{"proposalVersionId":version_id,"proposalHash":view["contentHash"],"dependencyHash":view["dependencyHash"],"validationHash":view["validationHash"],"alternativeId":None,"acknowledgedAssumptionVersionIds":contract["assumptionVersionIds"],"expectedModelRevisionId":str(base.id),"clientRequestId":f"draft-{candidate_id}"},
        "binding":{"scenario_id":scenario.id,"source_revision_id":base.id,"proposal_hash":view["contentHash"],"dependency_hash":view["dependencyHash"],"validation_hash":view["validationHash"],"require_approved":True,"proposal_version_id":version_id,"candidate_id":candidate_id,"candidate_hash":candidate_hash,"source_hash":source_hash},
        "validation":{"geometry":"SCREENED","engineering":"UNVALIDATED"},"persisted":False,"warnings":["Conceptual geometry only. No structural connectivity, capacity or code approval.","Review the preview, approve and Apply, then explicitly Save this exact candidate.",*[f"Review assumption: {text}" for text in content.get("request",{}).get("assumptions",[])],*[f"Preview assumption: {a.field} = {a.value}. {a.reason}" for a in spec.assumptions],f"Unqualified: {', '.join(spec.unknowns)}"]}


def verify_candidate_save(db,project_id,scenario_id,binding,document,base_revision_id):
    if scenario_id!=binding.scenario_id or base_revision_id!=binding.source_revision_id:error(409,"DRAFT_SAVE_MISMATCH","Candidate does not match this save context.")
    approved=binding.model_copy(update={"require_approved":True})
    candidate=preview_candidate(db,project_id,binding.proposal_version_id,approved)
    if (candidate["candidate_id"],candidate["candidate_hash"],candidate["source_hash"])!=(binding.candidate_id,binding.candidate_hash,binding.source_hash) or digest(document)!=candidate["candidate_hash"]:
        error(409,"DRAFT_SAVE_MISMATCH","Reviewed candidate changed. Nothing saved; request a new preview.")
    return candidate


def build_candidate_document(project,scenario,base,spec,summary,row,version_id):
    """Shared nonpersisting assembly/screening for authored and stored proposals."""
    project_id=base.project_id
    check_bounded_spec(spec,base)
    source=deepcopy(base.document_json)
    if not project:error(404,"NOT_FOUND","Requested saved context is unavailable.")
    if validate_document(source,project_id=project_id,scenario_id=scenario.id,project_type=project.project_type) or source.get("units")!="metric" or len(source["components"])+len(spec.objects)>500 or any(c.get("locked") or c.get("parent_id") or c.get("geometry",{}).get("kind")!="box" or any(any(k in key.lower() for k in ("cad","drawing","parametric","attachment")) for key in c.get("metadata",{})) for c in source["components"]) or any(any(k in key.lower() for k in ("cad","drawing","parametric","attachment")) for key in source.get("metadata",{})):
        error(422,"PROTECTED_PREVIEW_SOURCE","Use existing reviewed tools for this source model.")
    if not same_model_frame(summary["origin"],source["origin"]):error(409,"PREVIEW_FRAME_MISMATCH","Saved placement and model frame must be reconciled first.")
    generated=browser_json_numbers(candidate_components(project,scenario,spec,summary,row,version_id,approved=False))
    original_ids={c["id"] for c in source["components"]}
    if len({c["id"] for c in generated})!=len(generated) or original_ids.intersection(c["id"] for c in generated):error(422,"COMPONENT_ID_CONFLICT","Existing objects cannot be replaced by this preview.")
    candidate=deepcopy(source);candidate["components"].extend(generated)
    candidate.setdefault("structural_layout",{}).pop("approval",None)
    for c in generated:
        c["metadata"].pop("approvalId",None)
        c["metadata"]["engineeringStatus"]="UNVALIDATED"
        c["metadata"]["draftProposalVersionId"]=version_id
    errors=validate_document(candidate,project_id=project_id,scenario_id=scenario.id,project_type=project.project_type)
    screening=validate_layout(candidate)
    if errors or not screening["passed"]:error(422,"DRAFT_VALIDATION_FAILED","Candidate failed existing geometry/layout screening; no revision created.")
    return source,candidate,generated


def check_bounded_spec(spec,base):
    if spec.source_model_revision_id!=str(base.id) or spec.relationships or spec.terrain_dependencies or len(spec.objects)>20 or any(o.parameters.primitive_type!="BOX" or o.parent_id or o.template_only for o in spec.objects):
        error(422,"DRAFT_PREVIEW_UNSUPPORTED","Preview supports 1–20 independent conceptual boxes only; no inferred connections or terrain placement.")
