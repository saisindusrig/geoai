"""Offline integration checks for the paid boundary, geometry and saved evidence."""
import asyncio
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from app.core.config import settings
from app.db.models import ModelRevision
from app.services.ai import design_planner as planner, providers, building_plan, orchestrator, gemini
from app.services.ai.provider import AssistantProviderError
from app.services.ai.response_metadata import response_metadata
from app.services.ai.strict_json import object_json
from app.services.assistant import site_provider, site_store, site_tools
from app.services.assistant.cad_evidence import Inspection, inspect_document
from app.services.design.generation_cache import clear_cache
from test_building_assistant import specification
from test_civicspan import _site
from test_native_catalog import sample
from test_site_assistant import assistant, frames, payload
from test_site_workspace import site_db


@pytest.mark.parametrize("value", [float("nan"), float("inf"), "NaN", True, "4 metres"])
def test_malformed_numbers_do_not_become_dimensions(value):
    with pytest.raises(ValueError):
        planner.parse_and_validate_plan({"project_type":"road","parameters":{"lane_width_m":value}}, "road")
    with pytest.raises(ValueError):
        planner.validate_inputs({"road_width_m":value}, None)


@pytest.mark.parametrize("text", ['{"a":1,"a":2}', '{"a":NaN}', '{"a":Infinity}', '{"a":1e999}', '[]', 'text {"a":2}'])
def test_reject_invalid_model_output(text):
    with pytest.raises(ValueError):
        object_json(text)
    assert response_metadata({"choices":[{"finish_reason":[]} ]},3500)["failure_class"]


def test_lane_recalculation_and_project_boundaries():
    for form, raw, expected in [
        ({"lane_width_m":3.1},{"lanes":4},12.4),
        ({"lanes":4,"road_width_m":14},{"lane_width_m":4},16),
        ({},{"lanes":12,"lane_width_m":3},30),
    ]:
        plan = planner.parse_and_validate_plan({"project_type":"road","parameters":raw},"road")
        params, changes = planner.apply_plan_parameters("road",form,plan)
        assert params["road_width_m"] == pytest.approx(expected)
        assert params["road_width_m"] == pytest.approx(params["lanes"]*params["lane_width_m"])
        if raw.get("lanes")==12:
            assert changes
    with pytest.raises(ValueError):
        planner.parse_and_validate_plan({"project_type":"road","parameters":{"floors":3}},"road")
    with pytest.raises(ValueError):
        planner.parse_and_validate_plan({"project_type":"building","parameters":{"floors":3}},"road")
    plan = planner.parse_and_validate_plan({"project_type":"flyover","parameters":{"clearance_m":1}},"flyover")
    assert any("clearance_m" in msg for msg in plan.warnings)


def test_beam_edges_and_connectivity(sample_boundary):
    ctx = {"origin":{"lng":77.595,"lat":12.972},"boundary":sample_boundary}
    def errors(y):
        spec = specification()
        spec["beams"][0].update(start=[-4,y],end=[4,y])
        return building_plan.validate_spec(building_plan.BuildingSpec.model_validate(spec), ctx)
    assert errors(-3)==[]
    assert any("footprint" in e for e in errors(3.98))
    assert any("Disconnected" in e for e in errors(0))
    assert any("overlapping" in e for e in errors(3))


def test_cloud_fallback_requires_consent(monkeypatch):
    monkeypatch.setattr(settings,"AI_PROVIDER","ollama")
    monkeypatch.setattr(settings,"OPENAI_API_KEY","fixture")
    monkeypatch.setattr(settings,"GEMINI_API_KEY","")
    monkeypatch.setattr(settings,"GOOGLE_AI_STUDIO_API_KEY","")
    monkeypatch.setattr(settings,"AI_ALLOW_CLOUD_FALLBACK",False)
    assert providers._provider_chain() == ["ollama"]
    cloud = AsyncMock(return_value=({"project_type":"road"}))
    monkeypatch.setattr(providers,"_openai_generate",cloud)
    monkeypatch.setattr(providers,"_ollama_generate_json",AsyncMock(side_effect=providers.OllamaError("offline")))
    with pytest.raises(AssistantProviderError):
        asyncio.run(providers.generate_plan_json("system","local data"))
    cloud.assert_not_awaited()
    monkeypatch.setattr(settings,"AI_ALLOW_CLOUD_FALLBACK",True)
    assert asyncio.run(providers.generate_plan_json("system","allowed"))[1]=="openai"
    monkeypatch.setattr(settings,"AI_PROVIDER","mock")
    assert providers.active_provider({"available":True,"configured_model_ready":True})=="mock"


def test_public_concept_never_spends_and_cloud_needs_identity(client,monkeypatch):
    monkeypatch.setattr(settings,"GEMINI_API_KEY","fixture")
    monkeypatch.setattr(settings,"AI_PROVIDER","gemini")
    send = AsyncMock(side_effect=AssertionError("unexpected dispatch"))
    monkeypatch.setattr(gemini,"_send",send)
    body = {"prompt":"A concept bridge","site":_site().model_dump()}
    assert client.post("/api/geoai/plan",json=body).status_code==200
    assert client.post("/api/geoai/plan",json={**body,"cloud":True}).status_code==401
    send.assert_not_awaited()


def test_shared_planner_budget_is_reserved_before_dispatch(tmp_path,monkeypatch):
    from app.services.ai.civicspan import plan_bridge, _fallback_plan
    for key,value in dict(GEMINI_API_KEY="fixture",AI_PROVIDER="gemini",GEMINI_BASE_URL="https://generativelanguage.googleapis.com/v1beta",
            ASSISTANT_INFERENCE_APPROVED=True,ASSISTANT_BUDGET_USD=0.00001,
            ASSISTANT_HISTORY_DB=str(tmp_path/"ledger.db")).items():
        monkeypatch.setattr(settings,key,value)
    async def fake(*args):
        state = site_store.snapshot(1)
        assert state["active_user"]==1 and state["accounted_usd"]>0
        plan = _fallback_plan("A concept bridge",_site())
        return {"candidates":[{"content":{"parts":[{"text":plan.model_dump_json()}]},"finishReason":"STOP"}]}
    dispatch = AsyncMock(side_effect=fake)
    monkeypatch.setattr(gemini,"_send",dispatch)
    with pytest.raises(HTTPException) as exc:
        asyncio.run(plan_bridge("A concept bridge",_site(),owner=1))
    assert exc.value.status_code==429
    dispatch.assert_not_awaited()
    monkeypatch.setattr(settings,"ASSISTANT_BUDGET_USD",1.0)
    _, provider = asyncio.run(plan_bridge("A concept bridge",_site(),owner=1))
    assert provider=="gemini" and dispatch.await_count==1
    assert site_store.snapshot(1)["accounted_usd"]>0
    assert site_store.history(1)==[]


def test_no_cached_failure_no_shared_mutation(monkeypatch):
    clear_cache()
    monkeypatch.setattr(settings,"AI_PROVIDER","ollama")
    fake = AsyncMock(side_effect=[RuntimeError("never-store-provider-diagnostic"),
        ({"project_type":"road","parameters":{"lanes":4}},"ollama","recorded")])
    monkeypatch.setattr(providers,"generate_plan_json",fake)
    def run():
        return asyncio.run(orchestrator._resolve_design(None, SimpleNamespace(id=12,project_type="road"),
            {"design_instructions":"add lanes","lane_width_m":3.1}, "balanced", orchestrator.StepTimer(),"test"))
    failed=run()
    assert failed[1]=="template-fallback" and "never-store" not in str(failed)
    successful=run()
    assert successful[3]["road_width_m"]==12.4
    successful[0]["preview_mode"]=True
    assert "preview_mode" not in run()[0] and fake.await_count==2
    clear_cache()


def test_native_inspection_uses_same_geometry_and_ifc_mapping():
    doc=sample()
    doc["components"][1]["transform"]["position"]=[1,2,3]
    original=deepcopy(doc)
    result=inspect_document(doc,Inspection(project_id=10,revision_id=1,display_unit="mm"),
                            SimpleNamespace(id=2,document_json={"components":doc["components"][:1]}))
    assert original==doc and result["changes"]["added"]["count"]==2
    assert result["contacts"][0]["kind"]=="intersection" and result["contacts"][0]["overlap_m3"]>0
    assert result["isolatedInSelection"]==["beam"]
    beam=result["items"][2]
    assert beam["cad"]["section"]["iy_m4"]>0
    assert beam["display"]["section"]["iy"] == pytest.approx(beam["cad"]["section"]["iy_m4"]*1e12)
    assert beam["display"]["centroid"]==pytest.approx([0,0,1000],abs=1e-7)
    assert beam["ifc4"]["entity"]=="IfcBeam"
    assert beam["ifc4"]["Pset_StruvoCivil_UniversalComponent"]["MomentOfInertiaYM4"]==beam["cad"]["section"]["iy_m4"]
    assert beam["stepPreflight"] and beam["ifcPreflight"] and beam["quantity"]["measured"]["mass_kg"]>0
    with pytest.raises(ValidationError):
        Inspection(project_id=10,revision_id=1,display_unit="kg")


def test_offline_cad_route_is_revision_bound(assistant):
    client,db,m,app=assistant
    m.setattr(settings,"ASSISTANT_INFERENCE_APPROVED",False)
    row=db.get(ModelRevision,1)
    row.document_json=sample()
    db.commit()
    request={"project_id":1,"revision_id":1,"component_ids":["plate"]}
    result=client.post("/api/assistant/inspect-cad",json=request)
    assert result.status_code==200,result.text
    assert result.json()["items"][0]["ifc4"]["entity"]=="IfcPlate"
    assert client.post("/api/assistant/inspect-cad",json={**request,"project_id":2}).status_code==404
    assert client.post("/api/assistant/inspect-cad",json={**request,"component_ids":["unknown"]}).status_code==409


def test_agent_proposal_requires_separate_approval_and_prevents_replay(assistant):
    client,db,m,app=assistant
    calls=[]
    async def stream(messages,model,tools):
        msg={"role":"assistant","content":"Review the requested build"}
        if tools:
            msg["tool_calls"]=[{"id":"p","function":{"name":"build_master_structure","arguments":'{"registry_id":"STRUC-06-002","brief_text":"Review a PSC I-girder bridge"}'}}]
        yield {"type":"completion","message":msg,"usage":None}
    m.setattr(site_provider,"stream",stream)
    m.setattr(site_tools,"execute",lambda *args: calls.append(args[0]) or {"ok":True})
    events=frames(client.post("/api/assistant/turn",json=payload(message='Build a bridge')))
    proposal=next(e["result"] for e in events if e["type"]=="tool_result")
    assert proposal["kind"]=="review_proposal" and not calls
    approval=dict(task_id=proposal["taskId"],proposal_id=proposal["proposalId"],approve=True,
                  project_id=1,revision_id=1,selected_ids=["beam"])
    path="/api/assistant/approve-proposal"
    assert client.post(path,json={**approval,"selected_ids":[]}).status_code==409
    assert client.post(path,json={**approval,"proposal_id":"0"*64}).status_code==404
    assert client.post(path,json=approval).status_code==200
    assert client.post(path,json=approval).status_code==409
    assert calls==["build_master_structure"]
