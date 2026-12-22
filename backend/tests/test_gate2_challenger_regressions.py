"""Gate 2 Challenger Regression Tests for Uncovered Federated BIM Invariant Violations."""

from __future__ import annotations

from copy import deepcopy
from typing import Any
from unittest.mock import patch

from app.core.project_access import ALL_STUDIOS, upsert_project_member
from app.core.security import create_access_token
from app.db.models import Project, User
from app.services.cad_kernel.service import _load_current_cad_state
from app.services.cad_kernel.studio_parametric_sync import project_2d_delta_to_3d_working_model
from app.services.design.arch_catalog import build_arch_component
from app.services.design.structural_catalog import build_structural_component
from app.services.governance.revalidation_orchestrator import RevalidationOrchestrator


def _auth(user: User) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(user.id)}"}


def _seed_team(db_session):
    owner = User(id=301, name="Owner", email="g2reg-owner@test.local", role="admin", plan="admin")
    arch_ed = User(id=302, name="ArchEd", email="g2reg-arch@test.local", role="user", plan="free")
    str_ed = User(id=303, name="StrEd", email="g2reg-str@test.local", role="user", plan="free")
    str_ed2 = User(id=304, name="StrEd2", email="g2reg-str2@test.local", role="user", plan="free")
    rev_arch = User(id=305, name="ArchRev", email="g2reg-rev@test.local", role="user", plan="free")
    db_session.add_all([owner, arch_ed, str_ed, str_ed2, rev_arch])
    db_session.flush()

    proj = Project(
        user_id=owner.id,
        name="Gate2 Regression Project",
        project_type="building",
        center_lat=12.9716,
        center_lng=77.5946,
    )
    db_session.add(proj)
    db_session.flush()

    upsert_project_member(db_session, proj, arch_ed.id, "editor", ["architecture"])
    upsert_project_member(db_session, proj, str_ed.id, "editor", ["structural"])
    upsert_project_member(db_session, proj, str_ed2.id, "editor", ["structural"])
    upsert_project_member(db_session, proj, rev_arch.id, "reviewer", ["architecture"])
    db_session.commit()
    return {
        "project": proj,
        "owner": owner,
        "arch_ed": arch_ed,
        "str_ed": str_ed,
        "str_ed2": str_ed2,
        "rev_arch": rev_arch,
    }


def _arch_wall(cid: str = "arch-wall-1", *, x: float = 10.0) -> dict[str, Any]:
    comp = build_arch_component(
        catalog_id="arch_masonry_cavity_wall",
        component_id=cid,
        name=f"Wall {cid}",
        position_m=(x, 0.0, 1.5),
        dimension_overrides_mm={"length_mm": 4000.0, "thickness_mm": 230.0, "height_mm": 3000.0},
    )
    comp["visible"] = True
    return comp


def _str_col(cid: str = "str-col-1") -> dict[str, Any]:
    comp = build_structural_component(
        catalog_id="str_rcc_column",
        component_id=cid,
        variant_id="RCC-COL-400X400",
        position_m=(0.0, 0.0, 1.6),
    )
    comp["visible"] = True
    comp.setdefault("metadata", {})["rebar_cage"] = {"main_bars": "8-T16", "ties": "T8@150"}
    return comp


def test_2d_entity_lock_blocks_3d_draft_via_cad2d_entity_id(client, db_session):
    """2D CadEntityLock on entity_id must block 3D PUT /draft on synced component with different element_uid."""
    t = _seed_team(db_session)
    pid = t["project"].id

    r_doc = client.get(f"/api/v2/projects/{pid}/studios/structural/cad2d/document", headers=_auth(t["str_ed"]))
    assert r_doc.status_code == 200
    cad_etag = r_doc.json()["cad_etag"]

    r_add = client.post(
        f"/api/v2/projects/{pid}/studios/structural/cad2d/commands",
        headers={**_auth(t["str_ed"]), "If-Match": cad_etag},
        json={
            "commands": [
                {
                    "op": "add_structural_column",
                    "entity_id": "sc-local-1",
                    "element_uid": "uid-str-col-1",
                    "center": [0.0, 0.0],
                }
            ]
        },
    )
    assert r_add.status_code == 200

    cad_state = _load_current_cad_state(db_session, pid, studio_id="structural")
    project_2d_delta_to_3d_working_model(db_session, pid, "structural", cad_state["document"], t["str_ed"].id)
    db_session.commit()

    r_wm = client.get(f"/api/v2/projects/{pid}/studios/structural/working-model", headers=_auth(t["str_ed2"]))
    assert r_wm.status_code == 200
    wm_etag = r_wm.headers["etag"]
    wm_comps = r_wm.json()["authoritative_doc"]["components"]
    assert len(wm_comps) == 1
    assert wm_comps[0]["id"] == "uid-str-col-1"
    assert wm_comps[0]["metadata"]["cad2d_entity_id"] == "sc-local-1"

    # Acquire 2D lock using the 2D entity_id ("sc-local-1")
    r_lk = client.post(
        f"/api/v2/projects/{pid}/studios/structural/cad2d/locks/acquire",
        headers=_auth(t["str_ed"]),
        json={"target_kind": "entity", "target_id": "sc-local-1", "studio_id": "structural"},
    )
    assert r_lk.status_code == 200

    mod_comps = deepcopy(wm_comps)
    mod_comps[0]["transform"]["position"] = [2.0, 0.0, 1.8]
    r_draft = client.put(
        f"/api/v2/projects/{pid}/studios/structural/draft",
        headers={**_auth(t["str_ed2"]), "If-Match": wm_etag},
        json={"components": mod_comps},
    )
    assert r_draft.status_code == 409
    assert r_draft.json()["detail"]["code"] == "LEASE_CONFLICT"


def test_editor_cannot_overwrite_approved_studio_after_other_studio_publishes(client, db_session):
    """Approved studio slice must remain protected even after another studio advances federated head_rev."""
    t = _seed_team(db_session)
    pid = t["project"].id

    r_wm = client.get(f"/api/v2/projects/{pid}/studios/architecture/working-model", headers=_auth(t["arch_ed"]))
    etag = r_wm.headers["etag"]
    r_d = client.put(
        f"/api/v2/projects/{pid}/studios/architecture/draft",
        headers={**_auth(t["arch_ed"]), "If-Match": etag},
        json={"components": [_arch_wall("arch-wall-1", x=10.0)]},
    )
    assert r_d.status_code == 200
    etag = r_d.headers["etag"]

    with patch.object(RevalidationOrchestrator, "schedule_after_publish", return_value=[]):
        r_p = client.post(
            f"/api/v2/projects/{pid}/studios/architecture/publish",
            headers={**_auth(t["arch_ed"]), "If-Match": etag},
            json={"comment": "arch v1"},
        )
        assert r_p.status_code == 200

        r_app = client.post(
            f"/api/v2/projects/{pid}/studios/architecture/approve",
            headers=_auth(t["rev_arch"]),
            json={"note": "Approved rev 1"},
        )
        assert r_app.status_code == 200
        arch_etag = r_app.headers["etag"]

        # Structural publishes a newer federated revision (architecture is not downstream of structural)
        r_swm = client.get(f"/api/v2/projects/{pid}/studios/structural/working-model", headers=_auth(t["str_ed"]))
        s_etag = r_swm.headers["etag"]
        r_sd = client.put(
            f"/api/v2/projects/{pid}/studios/structural/draft",
            headers={**_auth(t["str_ed"]), "If-Match": s_etag},
            json={"components": [_str_col("str-col-1")]},
        )
        assert r_sd.status_code == 200
        s_etag = r_sd.headers["etag"]
        r_sp = client.post(
            f"/api/v2/projects/{pid}/studios/structural/publish",
            headers={**_auth(t["str_ed"]), "If-Match": s_etag},
            json={"comment": "str v1"},
        )
        assert r_sp.status_code == 200

    # Arch editor saves a local draft and attempts to publish over the approved slice
    r_ad = client.put(
        f"/api/v2/projects/{pid}/studios/architecture/draft",
        headers={**_auth(t["arch_ed"]), "If-Match": arch_etag},
        json={"components": [_arch_wall("arch-wall-1", x=14.0)]},
    )
    assert r_ad.status_code == 200
    arch_etag = r_ad.headers["etag"]

    with patch.object(RevalidationOrchestrator, "schedule_after_publish", return_value=[]):
        r_pub = client.post(
            f"/api/v2/projects/{pid}/studios/architecture/publish",
            headers={**_auth(t["arch_ed"]), "If-Match": arch_etag},
            json={"confirm_reopen_approved": False},
        )
    assert r_pub.status_code == 409
    assert r_pub.json()["detail"]["code"] == "APPROVED_SLICE_REOPEN_REQUIRED"
