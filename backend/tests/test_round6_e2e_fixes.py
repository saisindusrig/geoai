"""Focused regression tests for Round 6 Project #7 E2E root-cause fixes."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.api.routes.bim_coordination import _compute_issue_summary, _evaluate_connectivity_health
from app.domain.project_pipeline import (
    ConceptApproveRequest,
    ConceptDraftRequest,
    PartApproveRequest,
    PartExecuteRequest,
    PipelineZoneSpec,
    ZoneAddRequest,
)
from app.services.assistant.site_tools import ComposeMegaProject
from app.services.design.mega_project_composer import MegaProjectZoneSpec, _resolve_master_registry_id
from app.services.pipeline.command_service import ProjectCommandService


def test_compose_mega_project_diagnoses_zym_deg_typo() -> None:
    with pytest.raises(ValidationError, match="yaw_deg"):
        ComposeMegaProject.model_validate(
            {
                "spec": {
                    "project_title": "Test Hub",
                    "zones": [
                        {
                            "zone_id": "z1",
                            "title": "Main Warehouse",
                            "kind": "master_structure",
                            "brief_text": "PEB steel warehouse",
                            "zym_deg": 15.0,
                        }
                    ],
                }
            }
        )


def test_resolve_master_registry_id_rejects_hallucinated_id_with_hint() -> None:
    zone = MegaProjectZoneSpec(
        zone_id="z1",
        title="Logistics Warehouse",
        kind="master_structure",
        registry_id="STRUC-PEB-LOGISTICS-01",
        brief_text="PEB warehouse",
    )
    with pytest.raises(ValueError, match="STRUC-PEB-LOGISTICS-01"):
        _resolve_master_registry_id(zone)


def test_bim_coordination_penalizes_floating_members() -> None:
    components = [
        {
            "id": "ftg_1",
            "name": "Pad Footing",
            "category": "footings",
            "geometry": {"kind": "box", "size": [2.0, 2.0, 0.6]},
            "transform": {"position": [0.0, 0.0, -0.3], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
        },
        {
            "id": "col_float",
            "name": "Floating Column",
            "category": "columns",
            "geometry": {"kind": "box", "size": [0.4, 0.4, 3.0]},
            "transform": {"position": [0.0, 0.0, 5.0], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
        },
    ]
    conn = _evaluate_connectivity_health(components)
    assert conn["connectivityIssueCount"] >= 1
    assert "col_float" in conn["floatingComponentIds"]
    summary = _compute_issue_summary([], connectivity_health=conn)
    assert summary["readinessScore"] < 100
    assert summary["connectivityIssueCount"] == conn["connectivityIssueCount"]


def test_pipeline_add_zone_preserves_approved_parts(db_session) -> None:
    from app.db.models import Project, User

    user = db_session.query(User).first()
    if user is None:
        user = User(email="r6-test@struvocivil.local", name="R6 Owner")
        db_session.add(user)
        db_session.commit()
        db_session.refresh(user)
    project = Project(name="R6 Add Zone Test", project_type="building", user_id=user.id)
    db_session.add(project)
    db_session.commit()
    db_session.refresh(project)

    svc = ProjectCommandService()
    draft, etag = svc.draft_concept(
        db_session,
        project.id,
        user.id,
        ConceptDraftRequest(
            command_id="r6-draft",
            title="Warehouse Hub",
            zones=[
                PipelineZoneSpec(
                    zone_id="z1_main",
                    title="Main Warehouse",
                    typology="industrial",
                    origin_m=(0.0, 0.0, 0.0),
                    width_m=24.0,
                    depth_m=18.0,
                    height_m=9.0,
                    floors=1,
                    datum_elevation_m=0.0,
                    primary_studio="structural",
                )
            ],
        ),
    )
    _, etag = svc.approve_concept(
        db_session,
        project.id,
        user.id,
        ConceptApproveRequest(command_id="r6-approve-concept"),
        if_match=etag,
    )
    _, etag = svc.execute_part(
        db_session,
        project.id,
        user.id,
        PartExecuteRequest(command_id="r6-exec-1a", zone_id="z1_main", part_id="1a_foundations"),
        if_match=etag,
    )
    _, etag = svc.approve_part(
        db_session,
        project.id,
        user.id,
        PartApproveRequest(command_id="r6-approve-1a", zone_id="z1_main", part_id="1a_foundations"),
        if_match=etag,
    )

    added, etag = svc.add_zone(
        db_session,
        project.id,
        user.id,
        ZoneAddRequest(
            command_id="r6-add-civil",
            zone=PipelineZoneSpec(
                zone_id="z_civil_site",
                title="Civil Site & Access Road",
                typology="road",
                origin_m=(30.0, 0.0, 0.0),
                width_m=12.0,
                depth_m=45.0,
                height_m=4.0,
                floors=1,
                datum_elevation_m=0.0,
                primary_studio="civil",
            ),
        ),
        if_match=etag,
    )
    parts = added["pipeline"]["parts"]
    assert parts["z1_main:1a_foundations"]["state"] == "approved"
    assert parts["z_civil_site:4a_grading_retaining"]["state"] == "pending"
    assert "z_civil_site:4a_grading_retaining" in added["added_parts"]
    assert etag
