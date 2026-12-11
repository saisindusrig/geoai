"""Comprehensive tests for 3D Multi-Discipline BIM Coordination, IFC Federation, Auto-Resolution, and BCF 2.1 Export."""

from __future__ import annotations

import csv
import io
import xml.etree.ElementTree as ET
import zipfile
from types import SimpleNamespace

from app.core.security import create_access_token
from app.db.models import DesignScenario, ModelRevision, Project, User
from app.services.design.bim_coordination import (
    classify_bim_discipline,
    make_clash_key,
    run_bim_clash_detection,
)
from app.services.design.editable_model import geometry_spec_to_document
from app.services.design.universal_compiler import compile_universal_design
from app.services.design.universal_spec import UniversalStructuralSpec
from app.services.exports.bcf_export import build_bcf21_zip, build_coordination_csv
from app.services.exports.ifc_export import generate_ifc
from app.services.exports.ifc_import import parse_ifc_to_components


SAMPLE_MEP_IFC = """ISO-10303-21;
HEADER;
FILE_DESCRIPTION(('ViewDefinition [CoordinationView]'),'2;1');
FILE_NAME('mep_overlay.ifc','2026-12-11T10:00:00',('MEP Engineer'),('MEP Studio'),'StruvoCivil','Revit MEP','');
FILE_SCHEMA(('IFC4'));
ENDSEC;
DATA;
#1=IFCPROJECT('0xScRe48v5Q9_TestProj1',$,'MEP Overlay',$,$,$,$,$,$);
#10=IFCCARTESIANPOINT((0.,0.,0.));
#11=IFCDIRECTION((0.,0.,1.));
#12=IFCDIRECTION((1.,0.,0.));
#13=IFCAXIS2PLACEMENT3D(#10,#11,#12);
#14=IFCLOCALPLACEMENT($,#13);
#20=IFCCARTESIANPOINT((2.0,-3.0,4.0));
#21=IFCDIRECTION((0.,1.,0.));
#22=IFCDIRECTION((1.,0.,0.));
#23=IFCAXIS2PLACEMENT3D(#20,#21,#22);
#24=IFCLOCALPLACEMENT(#14,#23);
#25=IFCCIRCLEPROFILEDEF(.AREA.,'ChilledWaterPipe200',$,0.10);
#26=IFCEXTRUDEDAREASOLID(#25,#13,#11,6.0);
#27=IFCSHAPEREPRESENTATION($,'Body','SweptSolid',(#26));
#28=IFCPRODUCTDEFINITIONSHAPE($,$,(#27));
#29=IFCPIPESEGMENT('1hOScRe48v5Q9PipeSeg01',$,'CHW-Pipe-200mm','Chilled Water Main',$,#24,#28,'PIPE01',$);
#40=IFCCARTESIANPOINT((-2.0,0.0,3.58));
#41=IFCAXIS2PLACEMENT3D(#40,#11,#12);
#42=IFCLOCALPLACEMENT(#14,#41);
#43=IFCRECTANGLEPROFILEDEF(.AREA.,'SupplyDuct',$,0.40,3.0);
#44=IFCEXTRUDEDAREASOLID(#43,#13,#11,0.20);
#45=IFCSHAPEREPRESENTATION($,'Body','SweptSolid',(#44));
#46=IFCPRODUCTDEFINITIONSHAPE($,$,(#45));
#47=IFCDUCTSEGMENT('2hOScRe48v5Q9DuctSeg02',$,'HVAC-Supply-Duct-400x200','Supply Air',$,#42,#46,'DUCT01',$);
ENDSEC;
END-ISO-10303-21;
"""


def test_discipline_classifier_covers_native_and_ifc_elements():
    assert classify_bim_discipline({"category": "columns", "name": "Col C1"}) == "STR"
    assert classify_bim_discipline({"category": "girders", "name": "Main Girder"}) == "STR"
    assert classify_bim_discipline({"category": "rebar_cages", "name": "Pier Cage"}) == "DET"
    assert classify_bim_discipline({"category": "bolts_fasteners", "name": "M24 Bolt Cluster"}) == "DET"
    assert classify_bim_discipline({"category": "cladding", "name": "Curtain Facade"}) == "ARCH"
    assert classify_bim_discipline({"category": "excavation", "name": "Pit Excavation"}) == "GEO"
    assert classify_bim_discipline({"ifcType": "IFCPIPESEGMENT", "name": "CW-100"}) == "MEP"
    assert classify_bim_discipline({"ifcType": "IFCDUCTSEGMENT", "name": "SA-400"}) == "MEP"
    assert classify_bim_discipline({"ifcType": "IFCWALLSTANDARDCASE", "name": "Partition"}) == "ARCH"


def test_hard_clash_soft_clearance_and_duplicate_detection():
    components = [
        # Primary steel/RC beam along X at z=4.0 (Z spans 3.70..4.30, Y spans -0.20..+0.20)
        {
            "id": "beam-b1",
            "name": "Floor Beam B1",
            "category": "beams",
            "geometry": {"kind": "box", "size": [10.0, 0.40, 0.60]},
            "transform": {"position": [0.0, 0.0, 4.0], "rotation_deg": [0, 0, 0], "scale": [1, 1, 1]},
        },
        # Supporting column at (-5, 0, 1.85) touching beam bottom at z=3.70 -> intentional STR joint (NO clash!)
        {
            "id": "col-c1",
            "name": "Column C1",
            "category": "columns",
            "geometry": {"kind": "box", "size": [0.50, 0.50, 3.70]},
            "transform": {"position": [-4.75, 0.0, 1.85], "rotation_deg": [0, 0, 0], "scale": [1, 1, 1]},
        },
        # Duplicate of Column C1 placed accidentally at identical coordinates -> DUPLICATE clash
        {
            "id": "col-c1-copy",
            "name": "Column C1 Copy",
            "category": "columns",
            "geometry": {"kind": "box", "size": [0.50, 0.50, 3.70]},
            "transform": {"position": [-4.75, 0.0, 1.85], "rotation_deg": [0, 0, 0], "scale": [1, 1, 1]},
        },
        # Hard-clashing MEP pipe running along Y straight through Beam B1 at x=2.0, z=4.0
        {
            "id": "mep-pipe-1",
            "name": "Fire Main Pipe 200mm",
            "category": "pipes",
            "discipline": "MEP",
            "geometry": {"kind": "cylinder", "start": [2.0, -3.0, 4.0], "end": [2.0, 3.0, 4.0], "radius_m": 0.10},
            "transform": {"position": [0, 0, 0], "rotation_deg": [0, 0, 0], "scale": [1, 1, 1]},
        },
        # Soft-clearance MEP duct passing 20 mm below Beam B1 soffit (top = 3.58 + 0.10 = 3.68 vs soffit 3.70 -> 20 mm < 45 mm)
        {
            "id": "mep-duct-1",
            "name": "Supply Duct 400x200",
            "category": "ducts",
            "discipline": "MEP",
            "geometry": {"kind": "box", "size": [0.40, 3.0, 0.20]},
            "transform": {"position": [-2.0, 0.0, 3.58], "rotation_deg": [0, 0, 0], "scale": [1, 1, 1]},
        },
    ]

    result = run_bim_clash_detection(components, hard_tolerance_mm=10.0, clearance_mm=45.0)
    assert result["clash_count"] == 3
    by_type = {c["clash_type"]: c for c in result["clashes"]}

    # 1. Hard STR x MEP clash
    hard = by_type["hard"]
    assert hard["discipline_a"] == "STR"
    assert hard["discipline_b"] == "MEP"
    assert hard["severity"] == "critical"
    assert hard["penetration_mm"] >= 200.0
    assert abs(hard["centroid_xyz"][0] - 2.0) < 0.05
    assert abs(hard["centroid_xyz"][1] - 0.0) < 0.05
    assert abs(hard["centroid_xyz"][2] - 4.0) < 0.05

    # 2. Soft clearance STR x MEP violation (20 mm gap < 45 mm required)
    clr = by_type["clearance"]
    assert clr["discipline_a"] == "STR"
    assert clr["discipline_b"] == "MEP"
    assert abs(clr["clearance_gap_mm"] - 20.0) < 1.0

    # 3. Duplicate column detection (while normal beam-column joint between beam-b1 and col-c1 is NOT flagged)
    dup = by_type["duplicate"]
    assert dup["discipline_a"] == "STR"
    assert {dup["component_a_id"], dup["component_b_id"]} == {"col-c1", "col-c1-copy"}


def test_diagonal_pipe_narrow_phase_avoids_aabb_false_positive():
    """A diagonal pipe whose 6x6x6 AABB overlaps a column's AABB must NOT false-positive clash when 3D clearance > 2 m."""
    components = [
        {
            "id": "col-corner",
            "name": "Corner Steel Column",
            "category": "columns",
            "geometry": {"kind": "box", "size": [0.40, 0.40, 4.0]},
            "transform": {"position": [5.0, 1.0, 2.0], "rotation_deg": [0, 0, 0], "scale": [1, 1, 1]},
        },
        {
            "id": "diag-pipe",
            "name": "Diagonal Storm Pipe",
            "category": "pipes",
            "discipline": "MEP",
            "geometry": {"kind": "cylinder", "start": [0.0, 0.0, 0.0], "end": [6.0, 6.0, 6.0], "radius_m": 0.12},
            "transform": {"position": [0, 0, 0], "rotation_deg": [0, 0, 0], "scale": [1, 1, 1]},
        },
    ]
    res = run_bim_clash_detection(components, hard_tolerance_mm=10.0, clearance_mm=50.0)
    assert res["clash_count"] == 0
    assert res["readiness_score"] == 100


def test_zero_false_positives_on_real_compiled_civil_structures():
    """Verify compiled StruvoCivil LOD 400 structures have zero false-positive clashes on legitimate joints & rebar."""
    archetypes = [
        ("building_steel_frame", "building", {"floors": 3, "width_m": 18.0, "depth_m": 12.0, "floor_height_m": 3.8}),
        ("industrial_truss_shed", "building", {"width_m": 24.0, "depth_m": 16.0, "floor_height_m": 7.5, "bay_count_x": 3}),
        ("building_rcc_frame", "building", {"floors": 3, "width_m": 18.0, "depth_m": 12.0, "floor_height_m": 3.5}),
        ("bridge_i_girder", "bridge", {"length_m": 50.0, "width_m": 11.0, "span_count": 2, "girder_count": 4}),
        ("bridge_i_girder", "bridge", {"length_m": 90.0, "width_m": 12.0, "span_count": 3, "span_length_m": 30.0, "clearance_m": 7.5, "girder_count": 4}),
    ]
    proj_stub = SimpleNamespace(id=1, project_type="building", origin_lng=77.59, origin_lat=12.97, center_lng=77.59, center_lat=12.97, offset_h_m=0.0)
    scen_stub = SimpleNamespace(id=1, input_parameters_json={})

    for arch, ptype, dims in archetypes:
        proj_stub.project_type = ptype
        spec = UniversalStructuralSpec(
            project_type=ptype,
            archetype=arch,
            dimensions=dims,
            layers={"include_rebar_detail": True, "include_outer_finishes": True},
        )
        geom_spec = compile_universal_design(spec)["geometry_spec"]
        doc = geometry_spec_to_document(proj_stub, scen_stub, geom_spec)
        res = run_bim_clash_detection(doc["components"], hard_tolerance_mm=10.0, clearance_mm=45.0)
        assert res["clash_count"] == 0, f"Unexpected false-positive clash in {arch}: {res['clashes'][:3]}"
        assert res["readiness_score"] == 100


def test_external_ifc_mep_federation_and_ifc4_roundtrip():
    fed_comps = parse_ifc_to_components(SAMPLE_MEP_IFC.encode("utf-8"), discipline="MEP", model_prefix="fed-mep")
    assert len(fed_comps) == 2
    by_type = {c["ifcType"]: c for c in fed_comps}
    assert by_type["IFCPIPESEGMENT"]["geometry"]["kind"] == "cylinder"
    assert abs(by_type["IFCPIPESEGMENT"]["geometry"]["radius_m"] - 0.10) < 1e-4
    assert by_type["IFCDUCTSEGMENT"]["geometry"]["kind"] == "box"

    # Clash federated IFC elements against structural beam at z=4.0
    beam = {
        "id": "str-beam-main",
        "name": "Main Steel Girder W610",
        "category": "beams",
        "geometry": {"kind": "box", "size": [10.0, 0.40, 0.60]},
        "transform": {"position": [0.0, 0.0, 4.0], "rotation_deg": [0, 0, 0], "scale": [1, 1, 1]},
    }
    res = run_bim_clash_detection([beam, *fed_comps], hard_tolerance_mm=10.0, clearance_mm=45.0)
    assert res["clash_count"] == 2
    assert res["matrix"]["STR"]["MEP"] == 2
    assert res["matrix"]["MEP"]["STR"] == 2

    # Verify StruvoCivil's own true-profile IFC4 export round-trips cleanly through parse_ifc_to_components
    spec = UniversalStructuralSpec(
        project_type="building",
        archetype="building_steel_frame",
        dimensions={"floors": 2, "width_m": 12.0, "depth_m": 10.0, "floor_height_m": 3.6},
    )
    geom_spec = compile_universal_design(spec)["geometry_spec"]
    proj_stub = SimpleNamespace(id=9, name="Roundtrip Steel", project_type="building", origin_lng=77.5, origin_lat=12.9, center_lng=77.5, center_lat=12.9, offset_h_m=0.0)
    scen_stub = SimpleNamespace(id=9, input_parameters_json={})
    doc = geometry_spec_to_document(proj_stub, scen_stub, geom_spec)
    ifc_bytes = generate_ifc(doc, project_name="Roundtrip Steel", revision_id=1)
    roundtrip_comps = parse_ifc_to_components(ifc_bytes, discipline="STR", model_prefix="rt")
    assert len(roundtrip_comps) >= 15


def test_bcf21_zip_and_csv_exporter_schema_integrity():
    sample_issues = [
        {
            "id": 101,
            "clash_key": make_clash_key("beam-b1", "pipe-p1", "hard"),
            "title": "STR×MEP Hard Clash: Beam B1 vs Pipe P1",
            "description": "200mm chilled water pipe penetrates web of Beam B1.",
            "discipline_a": "STR",
            "discipline_b": "MEP",
            "clash_type": "hard",
            "severity": "critical",
            "status": "in_review",
            "assigned_to": "MEP Coordinator",
            "component_a_id": "beam-b1",
            "component_b_id": "pipe-p1",
            "component_a_name": "Beam B1",
            "component_b_name": "Pipe P1",
            "centroid_xyz": [2.0, 0.0, 4.0],
            "penetration_mm": 200.0,
            "comments": [
                {"author": "Lead Structural PE", "text": "Provide 250mm reinforced web sleeve.", "createdAt": "2026-12-11T12:00:00Z"}
            ],
        }
    ]

    bcf_bytes = build_bcf21_zip("Metro Station Concourse", sample_issues)
    with zipfile.ZipFile(io.BytesIO(bcf_bytes), "r") as zf:
        names = zf.namelist()
        assert "bcf.version" in names
        ver_root = ET.fromstring(zf.read("bcf.version"))
        assert ver_root.attrib.get("VersionId") == "2.1"

        markup_files = [n for n in names if n.endswith("/markup.bcf")]
        vp_files = [n for n in names if n.endswith("/viewpoint.bcfv")]
        assert len(markup_files) == 1
        assert len(vp_files) == 1

        markup_root = ET.fromstring(zf.read(markup_files[0]))
        topic = markup_root.find("Topic")
        assert topic is not None
        assert topic.attrib["TopicStatus"] == "In Progress"
        assert topic.findtext("Priority") == "Critical"
        assert topic.findtext("AssignedTo") == "MEP Coordinator"
        comment_el = markup_root.find("Comment")
        assert comment_el is not None
        assert "250mm reinforced web sleeve" in (comment_el.findtext("Comment") or "")

        vp_root = ET.fromstring(zf.read(vp_files[0]))
        sel_comps = vp_root.findall("./Components/Selection/Component")
        assert len(sel_comps) == 2
        for sc in sel_comps:
            assert len(sc.attrib["IfcGuid"]) == 22
        cam_x = float(vp_root.findtext("./PerspectiveCamera/CameraViewPoint/X") or "0")
        assert abs(cam_x - 8.0) < 1e-3  # 2.0 + 6.0 isometric offset

    csv_bytes = build_coordination_csv(sample_issues)
    rows = list(csv.reader(io.StringIO(csv_bytes.decode("utf-8"))))
    assert len(rows) == 2
    assert rows[0][0] == "Issue ID"
    assert rows[1][2] == "in_review"
    assert rows[1][11] == "200.0"


def test_bim_coordination_api_end_to_end_and_auto_resolution(client, db_session):
    user = User(email="bim.coord@struvocivil.test", name="BIM Lead", password_hash="x")
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)

    project = Project(user_id=user.id, name="Concourse BIM Project", project_type="building")
    db_session.add(project)
    db_session.commit()
    db_session.refresh(project)

    scen = DesignScenario(project_id=project.id, name="Rev1", input_parameters_json={}, status="completed")
    db_session.add(scen)
    db_session.commit()
    db_session.refresh(scen)

    # Revision 1: Structural beam at z = 4.0 m
    doc_v1 = {
        "schema_version": 1,
        "project_id": project.id,
        "scenario_id": scen.id,
        "project_type": "building",
        "units": "metric",
        "components": [
            {
                "id": "str-girder-g1",
                "name": "Primary Girder G1",
                "category": "beams",
                "visible": True,
                "locked": False,
                "geometry": {"kind": "box", "size": [10.0, 0.40, 0.60]},
                "transform": {"position": [0.0, 0.0, 4.0], "rotation_deg": [0, 0, 0], "scale": [1, 1, 1]},
                "material": {"name": "Structural Steel", "color": "#475569", "roughness": 0.4, "metalness": 0.8},
            }
        ],
    }
    rev1 = ModelRevision(project_id=project.id, design_scenario_id=scen.id, revision_number=1, document_json=doc_v1)
    db_session.add(rev1)
    db_session.commit()

    token = create_access_token(user.id)
    headers = {"Authorization": f"Bearer {token}"}

    # 1. Federate external MEP IFC model
    fed_res = client.post(
        f"/api/projects/{project.id}/bim-coordination/federate-ifc",
        headers=headers,
        json={
            "filename": "revit_mep_level1.ifc",
            "discipline": "MEP",
            "ifc_text": SAMPLE_MEP_IFC,
            "offset_xyz": [0.0, 0.0, 0.0],
        },
    )
    assert fed_res.status_code == 200, fed_res.text
    fed_json = fed_res.json()
    assert fed_json["componentCount"] == 2

    # 2. Run 3D clash detection -> detects 1 hard clash + 1 clearance clash
    run1 = client.post(
        f"/api/projects/{project.id}/bim-coordination/run",
        headers=headers,
        json={"hard_tolerance_mm": 10.0, "clearance_mm": 45.0},
    )
    assert run1.status_code == 200, run1.text
    r1_data = run1.json()
    assert r1_data["activeClashCount"] == 2
    assert r1_data["newClashCount"] == 2
    assert r1_data["matrix"]["STR"]["MEP"] == 2
    assert r1_data["readinessScore"] < 100

    hard_issue = next(i for i in r1_data["issues"] if i["clashType"] == "hard")

    # 3. Triage issue: assign to MEP Lead, move to in_review, post coordination comment
    patch_res = client.patch(
        f"/api/projects/{project.id}/bim-coordination/issues/{hard_issue['id']}",
        headers=headers,
        json={
            "status": "in_review",
            "assigned_to": "R. Sharma (MEP Lead)",
            "comment": "Rerouting CHW-Pipe-200mm or raising girder soffit by 1.5m.",
        },
    )
    assert patch_res.status_code == 200
    patched_issue = patch_res.json()["issue"]
    assert patched_issue["status"] == "in_review"
    assert patched_issue["assignedTo"] == "R. Sharma (MEP Lead)"
    assert len(patched_issue["comments"]) == 1

    # 4. Export BCF 2.1 (.bcfzip) and CSV
    bcf_dl = client.get(f"/api/projects/{project.id}/bim-coordination/export.bcfzip", headers=headers)
    assert bcf_dl.status_code == 200
    with zipfile.ZipFile(io.BytesIO(bcf_dl.content), "r") as zf:
        assert "bcf.version" in zf.namelist()
        markups = [n for n in zf.namelist() if n.endswith("/markup.bcf")]
        assert len(markups) == 2

    csv_dl = client.get(f"/api/projects/{project.id}/bim-coordination/export.csv", headers=headers)
    assert csv_dl.status_code == 200
    assert "R. Sharma (MEP Lead)" in csv_dl.text

    # 5. Create Revision 2 where Primary Girder G1 is raised to z = 5.5 m (clearing both clashes!)
    doc_v2 = {
        **doc_v1,
        "components": [
            {
                **doc_v1["components"][0],
                "transform": {"position": [0.0, 0.0, 5.5], "rotation_deg": [0, 0, 0], "scale": [1, 1, 1]},
            }
        ],
    }
    rev2 = ModelRevision(project_id=project.id, design_scenario_id=scen.id, revision_number=2, document_json=doc_v2)
    db_session.add(rev2)
    db_session.commit()

    # 6. Re-run clash detection -> both clashes MUST auto-resolve and readinessScore jumps to 100!
    run2 = client.post(
        f"/api/projects/{project.id}/bim-coordination/run",
        headers=headers,
        json={"hard_tolerance_mm": 10.0, "clearance_mm": 45.0},
    )
    assert run2.status_code == 200
    r2_data = run2.json()
    assert r2_data["autoResolvedCount"] == 2
    assert r2_data["activeClashCount"] == 0
    assert r2_data["readinessScore"] == 100
    resolved_hard = next(i for i in r2_data["issues"] if i["id"] == hard_issue["id"])
    assert resolved_hard["status"] == "resolved"
    # Coordinator's original comment AND the auto-resolution comment are both preserved!
    assert len(resolved_hard["comments"]) == 2
    assert "Auto-resolved in Revision #2" in resolved_hard["comments"][-1]["text"]
