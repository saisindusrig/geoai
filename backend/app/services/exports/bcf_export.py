"""buildingSMART BCF 2.1 (.bcfzip) and Coordination Schedule CSV Exporters.

Generates standards-compliant BCF 2.1 archives interoperable with:
  - Autodesk Navisworks Manage & Revit (BCF Managers)
  - Trimble Tekla Structures & Quadri
  - Solibri Office & BIMcollab
"""

from __future__ import annotations

import csv
import io
import math
import uuid
import xml.etree.ElementTree as ET
import zipfile
from datetime import datetime, timezone
from typing import Any

_BCF_IFC_CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz_$"


def _deterministic_ifc_guid(seed: str) -> str:
    """Convert an arbitrary identifier into a strict 22-char buildingSMART Base64 IfcGloballyUniqueId."""
    if len(seed) == 22 and all(ch in _BCF_IFC_CHARS for ch in seed):
        return seed
    val = uuid.uuid5(uuid.NAMESPACE_OID, f"struvocivil-ifc-{seed}").int
    out: list[str] = []
    for idx in range(22):
        if idx == 21:
            # Top 2 bits of 128-bit UUID -> 0..3
            out.append(_BCF_IFC_CHARS[val % 4])
        else:
            out.append(_BCF_IFC_CHARS[val % 64])
        val //= 64
    return "".join(reversed(out))


def _iso_utc(val: Any) -> str:
    if isinstance(val, datetime):
        dt = val if val.tzinfo is not None else val.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    if isinstance(val, str) and val.strip():
        return val.strip()
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _bcf_status(status: str) -> str:
    mapping = {
        "open": "Open",
        "in_review": "In Progress",
        "resolved": "Resolved",
        "approved_exception": "Closed",
    }
    return mapping.get(str(status or "open").lower(), "Open")


def _bcf_priority(severity: str) -> str:
    mapping = {
        "critical": "Critical",
        "major": "Major",
        "minor": "Normal",
    }
    return mapping.get(str(severity or "major").lower(), "Major")


def _bcf_topic_type(clash_type: str) -> str:
    mapping = {
        "hard": "Clash",
        "clearance": "Clearance",
        "duplicate": "Duplicate",
        "manual": "Coordination",
    }
    return mapping.get(str(clash_type or "hard").lower(), "Clash")


def _xml_bytes(elem: ET.Element) -> bytes:
    ET.indent(elem, space="  ")
    body = ET.tostring(elem, encoding="utf-8", xml_declaration=True)
    return body


def build_bcf21_zip(project_name: str, issues: list[dict[str, Any]]) -> bytes:
    """Build a valid buildingSMART BCF 2.1 `.bcfzip` binary archive from coordination issues."""
    buf = io.BytesIO()
    safe_proj = (project_name or "StruvoCivil_Project").strip()

    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        # 1. Root bcf.version
        ver_el = ET.Element(
            "Version",
            {
                "xmlns:xsi": "http://www.w3.org/2001/XMLSchema-instance",
                "VersionId": "2.1",
            },
        )
        det_el = ET.SubElement(ver_el, "DetailedVersion")
        det_el.text = "2.1"
        zf.writestr("bcf.version", _xml_bytes(ver_el))

        # 2. One <topic_guid>/ folder per issue
        for index, issue in enumerate(issues, start=1):
            clash_key = str(issue.get("clash_key") or issue.get("id") or index)
            topic_guid = str(uuid.uuid5(uuid.NAMESPACE_OID, f"bcf-topic-{safe_proj}-{clash_key}"))
            vp_guid = str(uuid.uuid5(uuid.NAMESPACE_OID, f"bcf-viewpoint-{safe_proj}-{clash_key}"))

            centroid_raw = issue.get("centroid_xyz") or issue.get("centroid_xyz_json") or [0.0, 0.0, 0.0]
            cx = float(centroid_raw[0]) if isinstance(centroid_raw, (list, tuple)) and len(centroid_raw) >= 3 else 0.0
            cy = float(centroid_raw[1]) if isinstance(centroid_raw, (list, tuple)) and len(centroid_raw) >= 3 else 0.0
            cz = float(centroid_raw[2]) if isinstance(centroid_raw, (list, tuple)) and len(centroid_raw) >= 3 else 0.0

            # Isometric camera offset aimed directly at the 3D clash centroid
            cam_offset = (6.0, -6.0, 4.5)
            cam_pos = (cx + cam_offset[0], cy + cam_offset[1], cz + cam_offset[2])
            dir_raw = (-cam_offset[0], -cam_offset[1], -cam_offset[2])
            d_len = math.sqrt(dir_raw[0] ** 2 + dir_raw[1] ** 2 + dir_raw[2] ** 2) or 1.0
            cam_dir = (dir_raw[0] / d_len, dir_raw[1] / d_len, dir_raw[2] / d_len)
            # Orthonormal camera up vector in vertical plane containing cam_dir and +Z
            right_x = cam_dir[1] * 1.0 - cam_dir[2] * 0.0
            right_y = cam_dir[2] * 0.0 - cam_dir[0] * 1.0
            right_z = 0.0
            r_len = math.sqrt(right_x * right_x + right_y * right_y) or 1.0
            rx, ry, rz = right_x / r_len, right_y / r_len, right_z / r_len
            up_vec = (
                ry * cam_dir[2] - rz * cam_dir[1],
                rz * cam_dir[0] - rx * cam_dir[2],
                rx * cam_dir[1] - ry * cam_dir[0],
            )

            # ---- markup.bcf ----
            markup = ET.Element(
                "Markup",
                {"xmlns:xsi": "http://www.w3.org/2001/XMLSchema-instance"},
            )
            header = ET.SubElement(markup, "Header")
            h_file = ET.SubElement(header, "File", {"isExternal": "true"})
            ET.SubElement(h_file, "Filename").text = f"{safe_proj.replace(' ', '_')}.ifc"
            ET.SubElement(h_file, "Date").text = _iso_utc(issue.get("created_at"))

            topic = ET.SubElement(
                markup,
                "Topic",
                {
                    "Guid": topic_guid,
                    "TopicType": _bcf_topic_type(str(issue.get("clash_type") or "hard")),
                    "TopicStatus": _bcf_status(str(issue.get("status") or "open")),
                },
            )
            ET.SubElement(topic, "Title").text = str(issue.get("title") or f"Coordination Clash #{index}")
            ET.SubElement(topic, "Priority").text = _bcf_priority(str(issue.get("severity") or "major"))
            ET.SubElement(topic, "Index").text = str(index)
            disc_a = str(issue.get("discipline_a") or "STR")
            disc_b = str(issue.get("discipline_b") or "MEP")
            ET.SubElement(topic, "Labels").text = disc_a
            if disc_b != disc_a:
                ET.SubElement(topic, "Labels").text = disc_b
            ET.SubElement(topic, "CreationDate").text = _iso_utc(issue.get("created_at"))
            ET.SubElement(topic, "CreationAuthor").text = "StruvoCivil BIM Coordination"
            ET.SubElement(topic, "ModifiedDate").text = _iso_utc(issue.get("updated_at") or issue.get("created_at"))
            if issue.get("assigned_to"):
                ET.SubElement(topic, "AssignedTo").text = str(issue["assigned_to"])
            desc_text = str(issue.get("description") or "")
            pen_mm = float(issue.get("penetration_mm") or 0.0)
            ET.SubElement(topic, "Description").text = (
                f"{desc_text}\nClash Key: {clash_key} | Centroid (m): ({cx:.3f}, {cy:.3f}, {cz:.3f}) | Penetration: {pen_mm:.1f} mm"
            ).strip()

            comments = issue.get("comments") or issue.get("comments_json") or []
            if isinstance(comments, list):
                for c_idx, c_item in enumerate(comments):
                    if not isinstance(c_item, dict):
                        continue
                    c_guid = str(uuid.uuid5(uuid.NAMESPACE_OID, f"bcf-comment-{topic_guid}-{c_idx}"))
                    c_el = ET.SubElement(markup, "Comment", {"Guid": c_guid})
                    ET.SubElement(c_el, "Date").text = _iso_utc(c_item.get("createdAt") or c_item.get("created_at"))
                    ET.SubElement(c_el, "Author").text = str(c_item.get("author") or "BIM Coordinator")
                    ET.SubElement(c_el, "Comment").text = str(c_item.get("text") or "")
                    ET.SubElement(c_el, "Viewpoint", {"Guid": vp_guid})

            vps_el = ET.SubElement(markup, "Viewpoints", {"Guid": vp_guid})
            ET.SubElement(vps_el, "Viewpoint").text = "viewpoint.bcfv"

            zf.writestr(f"{topic_guid}/markup.bcf", _xml_bytes(markup))

            # ---- viewpoint.bcfv ----
            vis = ET.Element(
                "VisualizationInfo",
                {
                    "xmlns:xsi": "http://www.w3.org/2001/XMLSchema-instance",
                    "Guid": vp_guid,
                },
            )
            comps_el = ET.SubElement(vis, "Components")
            sel_el = ET.SubElement(comps_el, "Selection")
            comp_a_id = str(issue.get("component_a_id") or "")
            comp_b_id = str(issue.get("component_b_id") or "")
            for cid in (comp_a_id, comp_b_id):
                if cid:
                    ET.SubElement(
                        sel_el,
                        "Component",
                        {
                            "IfcGuid": _deterministic_ifc_guid(cid),
                            "OriginatingSystem": "StruvoCivil",
                            "AuthoringToolId": cid,
                        },
                    )
            ET.SubElement(comps_el, "Visibility", {"DefaultVisibility": "true"})
            coloring_el = ET.SubElement(comps_el, "Coloring")
            if comp_a_id:
                col_a = ET.SubElement(coloring_el, "Color", {"Color": "FFEF4444"})
                ET.SubElement(
                    col_a,
                    "Component",
                    {
                        "IfcGuid": _deterministic_ifc_guid(comp_a_id),
                        "OriginatingSystem": "StruvoCivil",
                        "AuthoringToolId": comp_a_id,
                    },
                )
            if comp_b_id:
                col_b = ET.SubElement(coloring_el, "Color", {"Color": "FFF59E0B"})
                ET.SubElement(
                    col_b,
                    "Component",
                    {
                        "IfcGuid": _deterministic_ifc_guid(comp_b_id),
                        "OriginatingSystem": "StruvoCivil",
                        "AuthoringToolId": comp_b_id,
                    },
                )

            pcam = ET.SubElement(vis, "PerspectiveCamera")
            cvp = ET.SubElement(pcam, "CameraViewPoint")
            ET.SubElement(cvp, "X").text = f"{cam_pos[0]:.4f}"
            ET.SubElement(cvp, "Y").text = f"{cam_pos[1]:.4f}"
            ET.SubElement(cvp, "Z").text = f"{cam_pos[2]:.4f}"

            cdir = ET.SubElement(pcam, "CameraDirection")
            ET.SubElement(cdir, "X").text = f"{cam_dir[0]:.6f}"
            ET.SubElement(cdir, "Y").text = f"{cam_dir[1]:.6f}"
            ET.SubElement(cdir, "Z").text = f"{cam_dir[2]:.6f}"

            cup = ET.SubElement(pcam, "CameraUpVector")
            ET.SubElement(cup, "X").text = f"{up_vec[0]:.6f}"
            ET.SubElement(cup, "Y").text = f"{up_vec[1]:.6f}"
            ET.SubElement(cup, "Z").text = f"{up_vec[2]:.6f}"

            ET.SubElement(pcam, "FieldOfView").text = "60.0"

            zf.writestr(f"{topic_guid}/viewpoint.bcfv", _xml_bytes(vis))

    return buf.getvalue()


def build_coordination_csv(issues: list[dict[str, Any]]) -> bytes:
    """Build a UTF-8 CSV BIM Coordination Clash & Issue Schedule."""
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(
        [
            "Issue ID",
            "Clash Key",
            "Status",
            "Severity",
            "Clash Type",
            "Discipline A",
            "Discipline B",
            "Component A ID",
            "Component A Name",
            "Component B ID",
            "Component B Name",
            "Penetration (mm)",
            "Centroid X (m)",
            "Centroid Y (m)",
            "Centroid Z (m)",
            "Assigned To",
            "Title",
            "Description",
            "Comments Count",
            "Updated At",
        ]
    )
    for idx, issue in enumerate(issues, start=1):
        c_xyz = issue.get("centroid_xyz") or issue.get("centroid_xyz_json") or [0.0, 0.0, 0.0]
        cx = float(c_xyz[0]) if isinstance(c_xyz, (list, tuple)) and len(c_xyz) >= 3 else 0.0
        cy = float(c_xyz[1]) if isinstance(c_xyz, (list, tuple)) and len(c_xyz) >= 3 else 0.0
        cz = float(c_xyz[2]) if isinstance(c_xyz, (list, tuple)) and len(c_xyz) >= 3 else 0.0
        comments = issue.get("comments") or issue.get("comments_json") or []
        writer.writerow(
            [
                issue.get("id") or idx,
                issue.get("clash_key") or "",
                issue.get("status") or "open",
                issue.get("severity") or "major",
                issue.get("clash_type") or "hard",
                issue.get("discipline_a") or "STR",
                issue.get("discipline_b") or "MEP",
                issue.get("component_a_id") or "",
                issue.get("component_a_name") or "",
                issue.get("component_b_id") or "",
                issue.get("component_b_name") or "",
                f"{float(issue.get('penetration_mm') or 0.0):.1f}",
                f"{cx:.3f}",
                f"{cy:.3f}",
                f"{cz:.3f}",
                issue.get("assigned_to") or "",
                issue.get("title") or "",
                issue.get("description") or "",
                len(comments) if isinstance(comments, list) else 0,
                _iso_utc(issue.get("updated_at") or issue.get("created_at")),
            ]
        )
    return out.getvalue().encode("utf-8")
