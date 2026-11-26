"""Explicit human-authored boxes → existing immutable proposal storage.

Validation is read-only. Creation records a manual source message and uses the
existing ProposalService writer in one transaction; no assistant run/provider,
model revision, site refresh, file generation or engineering calculation.
"""
import sqlalchemy as sa
from sqlalchemy.exc import SQLAlchemyError
from app.db.models import ModelRevision, DesignScenario, Project
from app.domain.ai3d import AI3DDesign
from app.domain.site_workspace import MessageContext
from app.domain.assistant_runtime import ProposalRequest
from app.services.assistant.storage import owned_row, table, insert, identity, digest, error, lock_project
from app.services.assistant.conversations import reject_secrets
from app.services.assistant.memory import MemoryService
from app.services.assistant.proposals import ProposalService
from app.services.site_profiles.service import SiteProfileService
from app.services.assistant.ai3d_validation import validate_saved_design
from app.services.assistant.draft_preview import build_candidate_document


def prepare_authoring(db,project_id,actor,body):
    """Never writes or runs site retrieval; all site inputs must already be saved."""
    raw=body.model_dump(mode="json",exclude={"review_hash"})
    reject_secrets(raw)
    project=db.get(Project,project_id);scenario=db.get(DesignScenario,body.scenario_id);base=db.get(ModelRevision,body.source_revision_id)
    if not project or not scenario or scenario.project_id!=project_id or not base or base.project_id!=project_id or base.design_scenario_id!=scenario.id:
        error(404,"NOT_FOUND","Requested saved project context is unavailable.")
    latest=db.query(ModelRevision).filter_by(project_id=project_id,design_scenario_id=scenario.id).order_by(ModelRevision.revision_number.desc()).first()
    if not latest or latest.id!=base.id:error(409,"STALE_AUTHORING_SOURCE","Reload the current saved model before authoring.")
    profile=owned_row(db,"site_profile_versions",project_id,body.site_profile_version_id)
    selected=owned_row(db,"site_selection_versions",project_id,body.site_selection_version_id)
    if profile["selection_version_id"]!=selected["id"]:error(409,"AUTHORING_SITE_MISMATCH","Select the profile for this exact saved site selection.")
    current=SiteProfileService().read(db,project_id,profile["profile_id"])
    if not current["current"] or not current.get("version") or current["version"]["id"]!=profile["id"]:
        error(409,"STALE_AUTHORING_SITE","Use the existing Site tools to refresh the profile. No refresh was started.")
    vid=identity("proposal-version",project_id,actor,body.client_request_id)
    # Divide by the exact unit ratio rather than multiply by an approximate
    # reciprocal (350 * .001 produces .35000000000000003 in IEEE-754).
    divisor={"m":1,"cm":100,"mm":1000}[body.units]
    try:
        spec=AI3DDesign.model_validate({"designId":f"manual-{vid}","sourceModelRevisionId":str(base.id),
            "siteSelection":{"id":selected["id"],"version":selected["version"],"contentHash":selected["content_hash"]},
            "systems":[{"id":"manual-boxes","assetType":"AI3D_DESIGN","semanticType":"CONCEPT","role":"CONCEPT"}],
            "objects":[{"objectId":b.id,"systemId":"manual-boxes","semanticType":b.role,"role":b.role,
                "parameters":{"primitiveType":"BOX","size":[v/divisor for v in b.dimensions],"center":[v/divisor for v in b.center],"headingDeg":b.heading_deg}} for b in body.boxes],
            "inputSource":"USER_PROVIDED","relationships":[],"constraints":[]})
    except ValueError:error(422,"INVALID_AUTHORED_BOXES","Enter finite positive dimensions up to 500 m and ENU centres within ±2000 m. All three dimensions, coordinates and yaw are required.")
    memory=[m["versionId"] for m in MemoryService().list(db,project_id,status="ACCEPTED") if m["assetId"] is None]
    context=MessageContext(selection=[],site_selection_version_id=selected["id"],site_profile_version_id=profile["id"],model_revision_id=str(base.id),scenario_id=str(scenario.id),memory_version_ids=sorted(memory),editor_dirty=False).model_dump(mode="json",by_alias=True)
    summary,_=validate_saved_design(db,project_id,context,spec)
    row={"id":identity(vid,"spec",0),"asset_id":identity(vid,"asset",0),"version":1,"content_hash":digest(spec.model_dump(mode="json",by_alias=True)),"payload":{"provenance":{"authoringSource":"HUMAN_TYPED"}}}
    source,candidate,generated=build_candidate_document(project,scenario,base,spec,summary,row,vid)
    input_hash=digest(raw)
    review_hash=digest({"input":input_hash,"context":context,"source":digest(source),"candidate":digest(candidate),"profile":profile["content_hash"]})
    return {"input":raw,"input_hash":input_hash,"review_hash":review_hash,"version_id":vid,"context":context,"spec":spec,
        "public":{"kind":"specialist_authoring_review","project_id":project_id,"scenario_id":scenario.id,"source_revision_id":base.id,"client_request_id":body.client_request_id,
            "review_hash":review_hash,"reserved_proposal_version_id":vid,"source_document":source,"candidate_document":candidate,"added_component_ids":[c["id"] for c in generated],"persisted":False,
            "warnings":["Human-entered conceptual geometry only. No AI inference or engineering approval.","Creating a proposal stores proposal/source metadata and concept-validation evidence only. Apply and Save remain separate."]}}


def validate_authoring(db,project_id,actor,body):
    with db.no_autoflush:return prepare_authoring(db,project_id,actor,body)["public"]


def create_authored_proposal(db,project_id,actor,body):
    try:
        lock_project(db,project_id)
        raw=body.model_dump(mode="json",exclude={"review_hash"})
        reject_secrets(raw)
        vid=identity("proposal-version",project_id,actor,body.client_request_id)
        t=table("design_proposal_versions")
        existing=db.execute(sa.select(t).where(t.c.id==vid,t.c.project_id==project_id)).mappings().first()
        rationale=f"Human-entered conceptual boxes. Authoring input SHA256: {digest(raw)}"
        if existing:
            if existing["payload"]["request"]["rationale"]!=rationale:error(409,"IDEMPOTENCY_CONFLICT","This creation key already belongs to different inputs. No duplicate proposal created.")
            view=ProposalService().read(db,project_id,vid)
            # Release the serialization lock without committing a replay's no-op write.
            db.rollback()
            return {"project_id":project_id,"scenario_id":body.scenario_id,"source_revision_id":body.source_revision_id,"client_request_id":body.client_request_id,"proposal":view,"model_persisted":False,"deduplicated":True}
        prepared=prepare_authoring(db,project_id,actor,body)
        if prepared["review_hash"]!=body.review_hash:error(409,"AUTHORING_REVIEW_CHANGED","Inputs or saved evidence changed. Review them again before creating a proposal.")
        cid=identity("manual-specialist-source",project_id,actor,body.client_request_id);mid=identity(cid,body.client_request_id)
        # A typed manual command source, not a retired chat or assistant run.
        insert(db,"project_conversations",id=cid,project_id=project_id,title=body.title,created_by=actor,next_sequence=2)
        insert(db,"conversation_messages",id=mid,project_id=project_id,conversation_id=cid,sequence=1,role="USER",parts=[{"kind":"TEXT","text":"Create a conceptual layout from these explicitly entered independent boxes."}],context=prepared["context"],client_request_id=body.client_request_id)
        request=ProposalRequest(client_request_id=body.client_request_id,message_id=mid,title=body.title,rationale=rationale,
            assets=[{"assetType":"AI3D_DESIGN","name":body.title,"ai3dDesign":prepared["spec"].model_dump(mode="json",by_alias=True)}],
            assumptions=["Human-entered conceptual boxes; no material strengths, supports, loads, connectivity or engineering adequacy are established."])
        view=ProposalService().create(db,project_id,actor,request,commit=False)
        if view["id"]!=vid or view["status"]!="READY_FOR_REVIEW" or not view["current"]:error(409,"AUTHORING_VALIDATION_BLOCKED","Proposal did not become current and reviewable. No model revision saved.")
        db.commit()
        return {"project_id":project_id,"scenario_id":body.scenario_id,"source_revision_id":body.source_revision_id,"client_request_id":body.client_request_id,"proposal":view,"model_persisted":False,"deduplicated":False}
    except SQLAlchemyError:
        db.rollback();error(503,"AUTHORING_STORAGE_UNAVAILABLE","Existing proposal/version schemas and authenticated database storage must be qualified before creation. No model revision was requested.")
    except Exception:
        db.rollback();raise
