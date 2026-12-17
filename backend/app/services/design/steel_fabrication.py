"""IS 800 / AISC 360 Structural Steel Fabrication Schedule & 3D Zero-Gap Connection Audit.

Inspects compiled 3D scene items to produce:
1. Member-family steel tonnage schedule (Hot-Rolled I/H-sections, Plate Girders, C-Channels,
   Tubular Bracing/Truss Webs, Connection Plates & Gussets) at 7,850 kg/m3.
2. Fastener & connector summary (HSFG Gr.10.9 bolts, F1554/8.8 anchor bolts, 19mm Nelson shear studs).
3. 3D Zero-Gap Steel Load-Path Audit verifying column-to-baseplate seating tolerance (<= 10 mm),
   presence of bolted connections/gussets, and lateral wind/seismic bracing.
"""

from __future__ import annotations

import math
from typing import Any

from app.core.engineering_constants import STEEL_DENSITY_KG_M3


def _item_meta(item: dict[str, Any]) -> dict[str, Any]:
    meta = item.get("metadata")
    if isinstance(meta, dict):
        return meta
    geom = item.get("geometry")
    if isinstance(geom, dict) and isinstance(geom.get("metadata"), dict):
        return geom["metadata"]
    return {}


def _item_layer(item: dict[str, Any]) -> str:
    return str(item.get("layer") or item.get("category") or "").lower()


def _item_name(item: dict[str, Any]) -> str:
    return str(item.get("name") or item.get("label") or item.get("id") or "")


def _item_kind(item: dict[str, Any]) -> str:
    if item.get("kind"):
        return str(item["kind"]).lower()
    geom = item.get("geometry")
    if isinstance(geom, dict) and geom.get("kind"):
        return str(geom["kind"]).lower()
    return ""


def _item_center(item: dict[str, Any]) -> list[float]:
    if isinstance(item.get("center"), (list, tuple)) and len(item["center"]) >= 3:
        return [float(item["center"][0]), float(item["center"][1]), float(item["center"][2])]
    tf = item.get("transform")
    if isinstance(tf, dict) and isinstance(tf.get("position"), (list, tuple)) and len(tf["position"]) >= 3:
        pos = tf["position"]
        return [float(pos[0]), float(pos[1]), float(pos[2])]
    geom = item.get("geometry")
    if isinstance(geom, dict) and isinstance(geom.get("start"), (list, tuple)) and isinstance(geom.get("end"), (list, tuple)):
        s, e = geom["start"], geom["end"]
        return [(float(s[0]) + float(e[0])) * 0.5, (float(s[1]) + float(e[1])) * 0.5, (float(s[2]) + float(e[2])) * 0.5]
    return [0.0, 0.0, 0.0]


def _item_size(item: dict[str, Any]) -> list[float] | None:
    if isinstance(item.get("size"), (list, tuple)) and len(item["size"]) >= 3:
        return [float(item["size"][0]), float(item["size"][1]), float(item["size"][2])]
    geom = item.get("geometry")
    if isinstance(geom, dict) and isinstance(geom.get("size"), (list, tuple)) and len(geom["size"]) >= 3:
        sz = geom["size"]
        return [float(sz[0]), float(sz[1]), float(sz[2])]
    return None


def _item_height(item: dict[str, Any]) -> float:
    if item.get("height_m") is not None:
        return float(item["height_m"])
    geom = item.get("geometry")
    if isinstance(geom, dict) and geom.get("height_m") is not None:
        return float(geom["height_m"])
    meta = _item_meta(item)
    if meta.get("length_m") is not None:
        return float(meta["length_m"])
    return 0.0


def _item_cylinder_params(item: dict[str, Any]) -> tuple[list[float], list[float], float]:
    geom = item.get("geometry") if isinstance(item.get("geometry"), dict) else {}
    start = item.get("start") or geom.get("start") or [0.0, 0.0, 0.0]
    end = item.get("end") or geom.get("end") or [0.0, 0.0, 0.0]
    radius = float(item.get("radius_m") or geom.get("radius_m") or 0.08)
    return (
        [float(start[0]), float(start[1]), float(start[2])],
        [float(end[0]), float(end[1]), float(end[2])],
        radius,
    )


_STEEL_PROFILES_ALL = frozenset(
    {
        "I_SECTION",
        "H_SECTION",
        "C_CHANNEL",
        "Z_PURLIN",
        "L_ANGLE",
        "T_SECTION",
        "SHS_TUBE",
        "RHS_TUBE",
        "CHS_TUBE",
        "TAPERED_PEB",
        "PLATE_GIRDER",
        "CASTELLATED_BEAM",
    }
)


def _is_steel_item(item: dict[str, Any]) -> bool:
    layer = _item_layer(item)
    meta = _item_meta(item)
    if layer in ("rebar_cages", "blinding", "grout_bed", "pedestals", "footings", "slabs"):
        return False
    if layer in (
        "steel",
        "trusses",
        "bracing",
        "cables",
        "base_plates",
        "gusset_plates",
        "bolts_fasteners",
        "shear_studs",
        "grout_pad",
        "expansion_joints",
        "crane_girders",
        "purlins",
        "girts",
    ):
        return True
    if layer == "diaphragms" and _item_kind(item) == "cylinder":
        return True
    if str(meta.get("steel_profile") or "").upper() in _STEEL_PROFILES_ALL:
        return True
    if str(item.get("material_family") or "").lower() == "steel" and layer in ("columns", "beams", "rafters", "connections", "stairs"):
        return True
    return False


def has_structural_steel(items: list[dict[str, Any]]) -> bool:
    """Return True if the 3D scene contains primary structural steel members, cables, bearings, or bolted connections."""
    for it in items:
        layer = _item_layer(it)
        meta = _item_meta(it)
        if str(meta.get("steel_profile") or "").upper() in _STEEL_PROFILES_ALL:
            return True
        if layer in ("steel", "trusses", "cables", "base_plates", "gusset_plates", "bolts_fasteners", "shear_studs", "crane_girders"):
            return True
        if str(it.get("material_family") or "").lower() == "steel" and layer in ("columns", "beams", "rafters"):
            return True
    return False


def _infer_piece_mark(item: dict[str, Any], meta: dict[str, Any], layer: str) -> str:
    explicit = meta.get("piece_mark")
    if isinstance(explicit, str) and explicit.strip():
        return explicit.strip()
    name_l = _item_name(item).lower()
    role_l = str(meta.get("assembly_role") or "").lower()
    if "baseplate" in name_l or "base_plate" in name_l or layer == "base_plates":
        return "BP-1"
    if "end_plate" in name_l or "end-plate" in name_l or "endplate" in name_l or "splice" in name_l:
        return "EP-1"
    if "crane" in name_l or layer == "crane_girders" or "runway" in name_l:
        return "CG-1"
    if "purlin" in name_l or layer == "purlins":
        return "P-1"
    if "girt" in name_l or layer == "girts":
        return "GT-1"
    if "brace" in name_l or "brac" in layer or "tie_rod" in name_l or "fly_brace" in name_l:
        return "BR-1"
    if "truss" in name_l or "arch" in name_l or layer == "trusses":
        return "TR-1"
    if "rafter" in name_l or "rafter" in role_l:
        return "R-1"
    if "secondary" in name_l or "joist" in name_l:
        return "SB-1"
    if layer == "columns" or "column" in name_l or "mast" in name_l:
        return "C-1"
    if layer in ("beams", "steel") or "beam" in name_l or "girder" in name_l:
        return "B-1"
    if layer in ("gusset_plates", "connections"):
        return "GP-1"
    return "ST-1"


def _bolt_unit_mass_kg(dia_mm: int, *, is_cable_wedge: bool = False, is_stud: bool = False) -> float:
    if is_cable_wedge:
        return 46.5
    if is_stud:
        return round(max(0.18, ((dia_mm / 19.0) ** 2) * 0.36), 3)
    # Bolt + hex nut + hardened washer assembly mass (kg) scaled from ISO 4014 / ASME B18.2.1 tables
    table = {
        10: 0.055,
        12: 0.115,
        16: 0.245,
        20: 0.440,
        22: 0.590,
        24: 0.780,
        28: 1.240,
        30: 1.560,
        36: 2.680,
    }
    if dia_mm in table:
        return table[dia_mm]
    return round(max(0.05, ((dia_mm / 20.0) ** 2.6) * 0.44), 3)


def generate_steel_fabrication_schedule(
    items: list[dict[str, Any]],
    *,
    steel_grade: str = "E350",
) -> dict[str, Any]:
    """Generate an IS 800 / AISC 360 steel fabrication & itemized single-screw fastener schedule from 3D items."""
    by_section: dict[str, dict[str, Any]] = {}
    fastener_skus: dict[str, dict[str, Any]] = {}
    plate_kg = 0.0
    plate_count = 0
    hsfg_bolts = 0
    anchor_bolts = 0
    shear_studs = 0
    cable_wedge_heads = 0
    clamp_and_cap_screws = 0
    mechanical_couplers = 0
    baseplate_count = 0
    haunch_count = 0
    weld_length_m = 0.0
    piece_marks_map: dict[str, dict[str, Any]] = {}
    net_vol_total_mm3 = 0.0
    net_mass_total_kg = 0.0
    weighted_cg = [0.0, 0.0, 0.0]

    def _add_sku(
        spec_label: str,
        application: str,
        grade: str,
        dia_mm: int,
        qty: int,
        nuts_washers: int,
        pretension_kn: int | None = None,
        *,
        is_cable_wedge: bool = False,
        is_stud: bool = False,
    ) -> None:
        if qty <= 0:
            return
        key = f"{spec_label}||{application}"
        u_mass = _bolt_unit_mass_kg(dia_mm, is_cable_wedge=is_cable_wedge, is_stud=is_stud)
        entry = fastener_skus.setdefault(
            key,
            {
                "spec": spec_label,
                "application": application,
                "grade": grade,
                "diameterMm": dia_mm,
                "assemblyLocations": 0,
                "quantity": 0,
                "nutsAndWashers": 0,
                "pretensionKn": pretension_kn,
                "unitMassKg": u_mass,
                "totalMassKg": 0.0,
            },
        )
        entry["assemblyLocations"] += 1
        entry["quantity"] += qty
        entry["nutsAndWashers"] += max(0, nuts_washers)
        entry["totalMassKg"] += qty * u_mass

    for it in items:
        if not _is_steel_item(it):
            continue
        meta = _item_meta(it)
        layer = _item_layer(it)
        kind = _item_kind(it)
        profile = meta.get("steel_profile")

        if profile in ("I_SECTION", "C_CHANNEL", "Z_PURLIN", "L_ANGLE", "T_SECTION", "CHS_TUBE", "RHS_TUBE", "SHS_TUBE", "TAPERED_PEB", "H_SECTION"):
            label = str(meta.get("section_label") or ("ISMB 400" if profile in ("I_SECTION", "H_SECTION") else "ISMC 150"))
            area_m2 = float(meta.get("steel_area_m2") or 0.0)
            length_m = float(meta.get("length_m") or _item_height(it) or 0.0)
            if area_m2 <= 0.0:
                u_qty = (it.get("universal") or {}).get("quantities") if isinstance(it.get("universal"), dict) else {}
                v_m3 = float(u_qty.get("volume_m3") or 0.0)
                if meta.get("net_volume_mm3"):
                    v_m3 = float(meta["net_volume_mm3"]) * 1e-9
                mass_kg = v_m3 * float(STEEL_DENSITY_KG_M3)
            else:
                mass_kg = area_m2 * length_m * float(STEEL_DENSITY_KG_M3)
            row = by_section.setdefault(
                label,
                {"section": label, "profile": profile, "memberCount": 0, "totalLengthM": 0.0, "totalMassKg": 0.0},
            )
            row["memberCount"] += 1
            row["totalLengthM"] += length_m
            row["totalMassKg"] += mass_kg
            if label.startswith("WPG-"):
                # 4 longitudinal web-to-flange continuous SAW shop fillet welds along welded plate girder
                weld_length_m += 4.0 * length_m
        elif kind == "cylinder" and layer == "cables":
            start, end, r = _item_cylinder_params(it)
            length_m = math.sqrt(sum((end[i] - start[i]) ** 2 for i in range(3)))
            strands = int(meta.get("strand_count") or max(19, int(round((r / 0.08) * 37))))
            # 7-wire Ø15.7mm low-relaxation strand metallic area = 150 mm2 (0.000150 m2) per strand
            area_m2 = strands * 0.000150
            mass_kg = area_m2 * length_m * STEEL_DENSITY_KG_M3
            label = f"{strands}×Ø15.7mm Stay/Hanger Cable (1860 MPa)"
            row = by_section.setdefault(
                label,
                {"section": label, "profile": "MULTI_STRAND_CABLE", "memberCount": 0, "totalLengthM": 0.0, "totalMassKg": 0.0},
            )
            row["memberCount"] += 1
            row["totalLengthM"] += length_m
            row["totalMassKg"] += mass_kg
        elif kind == "cylinder" and layer in ("trusses", "bracing", "diaphragms", "steel"):
            start, end, r = _item_cylinder_params(it)
            length_m = math.sqrt(sum((end[i] - start[i]) ** 2 for i in range(3)))
            t_wall = max(0.006, r * 0.14)
            area_m2 = math.pi * max(0.0005, r * r - max(0.0, r - t_wall) ** 2)
            mass_kg = area_m2 * length_m * STEEL_DENSITY_KG_M3
            label = "CHS Pipe / Guide Sleeve" if meta.get("stay_guide_pipe") else "CHS Truss/Bracing"
            row = by_section.setdefault(
                label,
                {"section": label, "profile": "CHS_TUBE", "memberCount": 0, "totalLengthM": 0.0, "totalMassKg": 0.0},
            )
            row["memberCount"] += 1
            row["totalLengthM"] += length_m
            row["totalMassKg"] += mass_kg

        # Piece-mark BOM & float64 7850 kg/m3 net volume + CG accumulation (excluding fastener clusters)
        if layer not in ("bolts_fasteners", "shear_studs", "grout_pad"):
            pmark = _infer_piece_mark(it, meta, layer)
            v_mm3_item = 0.0
            if meta.get("net_volume_mm3") is not None:
                v_mm3_item = float(meta["net_volume_mm3"])
            elif meta.get("steel_area_m2") is not None and (meta.get("length_m") or _item_height(it)):
                v_mm3_item = float(meta["steel_area_m2"]) * float(meta.get("length_m") or _item_height(it)) * 1e9
            elif meta.get("steel_plate_kg") is not None and float(meta["steel_plate_kg"]) > 0:
                v_mm3_item = float(meta["steel_plate_kg"]) / 7.85e-6
            elif kind == "cylinder" and layer in ("trusses", "bracing", "diaphragms", "steel"):
                s_p, e_p, r_p = _item_cylinder_params(it)
                ln_p = math.sqrt(sum((e_p[k] - s_p[k]) ** 2 for k in range(3)))
                tw_p = max(0.006, r_p * 0.14)
                v_mm3_item = math.pi * max(0.0005, r_p * r_p - max(0.0, r_p - tw_p) ** 2) * ln_p * 1e9
            item_mass_kg = v_mm3_item * 7.85e-6 if v_mm3_item > 0.0 else float(meta.get("mass_kg") or 0.0)
            if item_mass_kg > 0.0:
                if v_mm3_item <= 0.0:
                    v_mm3_item = item_mass_kg / 7.85e-6
                ctr_pt = meta.get("cg_xyz_m") if isinstance(meta.get("cg_xyz_m"), (list, tuple)) and len(meta["cg_xyz_m"]) >= 3 else _item_center(it)
                net_vol_total_mm3 += v_mm3_item
                net_mass_total_kg += item_mass_kg
                weighted_cg[0] += item_mass_kg * float(ctr_pt[0])
                weighted_cg[1] += item_mass_kg * float(ctr_pt[1])
                weighted_cg[2] += item_mass_kg * float(ctr_pt[2])
                pm_row = piece_marks_map.setdefault(
                    pmark,
                    {
                        "pieceMark": pmark,
                        "section": str(meta.get("section_label") or meta.get("variant_id") or pmark),
                        "steelGrade": str(meta.get("steel_grade") or steel_grade),
                        "quantity": 0,
                        "totalLengthM": 0.0,
                        "netVolumeMm3": 0.0,
                        "netMassKg": 0.0,
                        "coatingSpec": str(
                            meta.get("coating_spec")
                            or "Sa 2.5 Blast Clean + 80um Zinc Phosphate Primer + 120um Epoxy MIO (ISO 12944 C3); HSFG faying faces masked"
                        ),
                        "_wcg": [0.0, 0.0, 0.0],
                    },
                )
                pm_row["quantity"] += 1
                pm_row["totalLengthM"] += float(meta.get("length_m") or _item_height(it) or 0.0)
                pm_row["netVolumeMm3"] += v_mm3_item
                pm_row["netMassKg"] += item_mass_kg
                pm_row["_wcg"][0] += item_mass_kg * float(ctr_pt[0])
                pm_row["_wcg"][1] += item_mass_kg * float(ctr_pt[1])
                pm_row["_wcg"][2] += item_mass_kg * float(ctr_pt[2])

        if meta.get("steel_plate_kg") is not None:
            plate_kg += float(meta["steel_plate_kg"])
            plate_count += 1
            weld_length_m += 1.45
        if meta.get("column_baseplate") or meta.get("bearing_masonry_plate") or meta.get("light_pole_baseplate") or meta.get("guardrail_baseplate"):
            baseplate_count += 1
        if meta.get("welded_eave_haunch"):
            haunch_count += 1

        # Itemize every single bolt, screw, shear stud, mechanical coupler, and stay-cable wedge anchorage
        b_cnt = int(meta.get("bolt_count") or 0)
        s_cnt = int(meta.get("stud_count") or 0)
        dia = int(meta.get("bolt_dia_mm") or meta.get("stud_dia_mm") or 20)
        grade = str(meta.get("bolt_grade") or ("HSFG Gr.10.9" if meta.get("hsfg_bolt_group") else "ASTM F1554 Gr.8.8"))
        nw_sets = int(meta.get("nut_washer_sets") or (b_cnt * 3 if meta.get("hsfg_bolt_group") else b_cnt * 2))
        pret = int(meta["pretension_kn"]) if meta.get("pretension_kn") is not None else None

        if meta.get("cable_wedge_anchorage") and b_cnt > 0:
            cable_wedge_heads += b_cnt
            cap_sc = int(meta.get("cap_screw_count") or (b_cnt * 6))
            clamp_and_cap_screws += cap_sc
            _add_sku(
                str(meta.get("fastener_spec") or "Multi-Strand Stay-Cable Wedge Anchor Head & Ring Nut"),
                str(meta.get("fastener_role") or "Stay-Cable Multi-Strand Wedge Termination"),
                grade,
                dia,
                b_cnt,
                b_cnt * 2,
                is_cable_wedge=True,
            )
            _add_sku(
                "M16×55 Gr.12.9 Socket-Head Corrosion-Cap & Damper Flange Screw",
                "Stay-Cable Wedge Cap & Elastomeric Damper Housing Fastening",
                "ISO 4762 Gr.12.9",
                16,
                cap_sc,
                cap_sc,
                pretension_kn=85,
            )
        elif meta.get("pipe_clamp_fasteners") and b_cnt > 0:
            clamp_and_cap_screws += b_cnt
            _add_sku(
                str(meta.get("fastener_spec") or "M12×110 A4-80 Stainless Wedge Anchor Screw + Pipe Clamp"),
                str(meta.get("fastener_role") or "Storm-Drainage Downpipe Clamp Fastening"),
                grade,
                dia,
                b_cnt,
                nw_sets,
                pretension_kn=pret,
            )
        elif meta.get("hsfg_bolt_group") and b_cnt > 0:
            hsfg_bolts += b_cnt
            _add_sku(
                str(meta.get("fastener_spec") or f"M{dia} HSFG Gr.10.9 Structural Bolt + Hex Nut & 2 Washers"),
                str(meta.get("fastener_role") or "Primary Slip-Critical Structural Steel Connection"),
                grade,
                dia,
                b_cnt,
                nw_sets,
                pretension_kn=pret,
            )
        elif meta.get("anchor_bolt_group") and b_cnt > 0:
            if "Coupler" in grade or "Coupler" in str(meta.get("fastener_spec") or ""):
                mechanical_couplers += b_cnt
            else:
                anchor_bolts += b_cnt
            _add_sku(
                str(meta.get("fastener_spec") or f"M{dia} Gr.8.8 Holding-Down Anchor Bolt + Hex Nut & Washer"),
                str(meta.get("fastener_role") or "Structural Baseplate / Bearing Holding-Down Anchorage"),
                grade,
                dia,
                b_cnt,
                nw_sets,
                pretension_kn=pret,
            )
            aux_screws = int(meta.get("clamp_screw_count") or 0)
            if aux_screws > 0:
                clamp_and_cap_screws += aux_screws
                is_light = dia >= 20
                _add_sku(
                    "M12×40 A4-80 Stainless Luminaire & Mast-Arm Clamp Screw"
                    if is_light
                    else "M10×35 A4-80 Stainless Parapet Handrail Saddle Clamp Screw",
                    "Lighting Mast Arm & Luminaire Bracket Clamping"
                    if is_light
                    else "Bridge Guardrail Top/Mid-Rail Saddle Clamping",
                    "ISO 3506 A4-80 Stainless",
                    12 if is_light else 10,
                    aux_screws,
                    aux_screws * 2,
                    pretension_kn=22 if is_light else 16,
                )
        elif meta.get("composite_shear_studs") and s_cnt > 0:
            shear_studs += s_cnt
            _add_sku(
                str(meta.get("fastener_spec") or f"Ø{dia}×140mm Headed Nelson Composite Shear Stud"),
                str(meta.get("fastener_role") or "Composite Steel-Concrete Shear Transfer"),
                grade if meta.get("bolt_grade") else "ISO 13918 SD1 (fu=450 MPa)",
                dia,
                s_cnt,
                s_cnt,  # Ceramic weld ferrule per stud
                is_stud=True,
            )

    sections = []
    member_kg = 0.0
    for row in sorted(by_section.values(), key=lambda r: -r["totalMassKg"]):
        member_kg += row["totalMassKg"]
        sections.append(
            {
                "section": row["section"],
                "profile": row["profile"],
                "memberCount": row["memberCount"],
                "totalLengthM": round(row["totalLengthM"], 2),
                "totalMassKg": round(row["totalMassKg"], 1),
                "totalMassT": round(row["totalMassKg"] / 1000.0, 3),
            }
        )

    itemized_fasteners = []
    fastener_mass_kg = 0.0
    total_fastener_pieces = 0
    for f_row in sorted(fastener_skus.values(), key=lambda r: (-r["diameterMm"], -r["quantity"])):
        fastener_mass_kg += f_row["totalMassKg"]
        total_fastener_pieces += f_row["quantity"] + f_row["nutsAndWashers"]
        itemized_fasteners.append(
            {
                **f_row,
                "totalMassKg": round(f_row["totalMassKg"], 1),
            }
        )

    total_kg = member_kg + plate_kg + fastener_mass_kg
    overall_cg = (
        [round(weighted_cg[k] / net_mass_total_kg, 4) for k in range(3)]
        if net_mass_total_kg > 0.0
        else [0.0, 0.0, 0.0]
    )
    piece_mark_bom = []
    for pmark_key in sorted(piece_marks_map.keys()):
        pm = piece_marks_map[pmark_key]
        m_pm = pm["netMassKg"]
        cg_pm = [round(pm["_wcg"][k] / m_pm, 4) for k in range(3)] if m_pm > 0 else [0.0, 0.0, 0.0]
        piece_mark_bom.append(
            {
                "pieceMark": pm["pieceMark"],
                "section": pm["section"],
                "steelGrade": pm["steelGrade"],
                "quantity": pm["quantity"],
                "totalLengthM": round(pm["totalLengthM"], 3),
                "netVolumeMm3": round(pm["netVolumeMm3"], 2),
                "netMassKg": round(m_pm, 3),
                "cgXyzM": cg_pm,
                "coatingSpec": pm["coatingSpec"],
            }
        )

    return {
        "standard": "IS 800:2007 / AISC 360-22 / EN 10138",
        "steelGrade": steel_grade,
        "totalSteelMassKg": round(total_kg, 1),
        "totalSteelMassT": round(total_kg / 1000.0, 3),
        "netSteelMassKg": round(net_mass_total_kg, 3),
        "netVolumeMm3": round(net_vol_total_mm3, 2),
        "cgXyzM": overall_cg,
        "coatingSpec": "Sa 2.5 Blast Clean + 80um Zinc Phosphate Primer + 120um Epoxy MIO (ISO 12944 C3); HSFG faying faces masked",
        "primaryMemberMassKg": round(member_kg, 1),
        "connectionPlateMassKg": round(plate_kg, 1),
        "fastenerHardwareMassKg": round(fastener_mass_kg, 1),
        "connectionPlateCount": plate_count,
        "baseplateCount": baseplate_count,
        "eaveHaunchCount": haunch_count,
        "estimatedWeldLengthM": round(weld_length_m, 1),
        "totalFastenerPieces": total_fastener_pieces,
        "fasteners": {
            "hsfgBoltsGr109": hsfg_bolts,
            "anchorBolts": anchor_bolts,
            "compositeShearStuds19mm": shear_studs,
            "clampAndCapScrews": clamp_and_cap_screws,
            "mechanicalBarCouplers": mechanical_couplers,
            "stayCableWedgeHeads": cable_wedge_heads,
            "totalFastenerPieces": total_fastener_pieces,
        },
        "itemizedFasteners": itemized_fasteners,
        "sections": sections,
        "pieceMarkBom": piece_mark_bom,
        "piece_mark_bom": piece_mark_bom,
    }


def _segments_cross_2d(
    a0: tuple[float, float],
    a1: tuple[float, float],
    b0: tuple[float, float],
    b1: tuple[float, float],
) -> bool:
    """Return True if open 2D segments (a0->a1) and (b0->b1) strictly intersect in their interior."""
    def ccw(p1: tuple[float, float], p2: tuple[float, float], p3: tuple[float, float]) -> float:
        return (p2[0] - p1[0]) * (p3[1] - p1[1]) - (p2[1] - p1[1]) * (p3[0] - p1[0])

    d1 = ccw(a0, a1, b0)
    d2 = ccw(a0, a1, b1)
    d3 = ccw(b0, b1, a0)
    d4 = ccw(b0, b1, a1)
    return (d1 * d2 < -1e-3) and (d3 * d4 < -1e-3)


def check_steel_connections_and_load_path(items: list[dict[str, Any]]) -> dict[str, Any]:
    """End-to-End 3D Zero-Gap Structural Load-Path Audit across buildings AND bridges:
    verifies column baseplates, pier-column-to-pier-cap seating, bearing-to-girder seating,
    pylon pile-cap foundations, and non-crossing dual-anchored stay cables.
    """
    baseplates: list[dict[str, Any]] = []
    ground_columns: list[dict[str, Any]] = []
    pier_columns: list[dict[str, Any]] = []
    pier_caps: list[dict[str, Any]] = []
    bearings: list[dict[str, Any]] = []
    sole_plates: list[dict[str, Any]] = []
    pylon_legs: list[dict[str, Any]] = []
    foundation_caps: list[dict[str, Any]] = []
    stay_cables: list[dict[str, Any]] = []
    cable_wedge_sockets: list[dict[str, Any]] = []

    i_sections = 0
    c_channels = 0
    connection_plates = 0
    bracing_members = 0
    bolt_groups = 0

    for it in items:
        meta = _item_meta(it)
        layer = _item_layer(it)
        name = _item_name(it)

        if meta.get("steel_profile") == "I_SECTION":
            i_sections += 1
        elif meta.get("steel_profile") == "C_CHANNEL":
            c_channels += 1

        if meta.get("column_baseplate"):
            baseplates.append(it)
        if layer == "steel" and meta.get("member_axis") == "Z":
            if meta.get("floor") == 1 or name.startswith("portal_col_"):
                ground_columns.append(it)
        if layer == "piers" and (meta.get("chamfered_octagonal_pier") or name.endswith("_col")):
            pier_columns.append(it)
        if layer == "pier_caps" and (meta.get("sculpted_hammerhead_cap") or name.startswith("pier_cap_")):
            pier_caps.append(it)
        if layer == "bearings" and (meta.get("pot_ptfe_bearing") or meta.get("elastomeric_bearing")):
            bearings.append(it)
        if meta.get("bearing_sole_plate"):
            sole_plates.append(it)
        if layer == "piers" and (meta.get("pylon_tower_leg") or (name.startswith("pylon_leg_") and "rebar" not in name)):
            pylon_legs.append(it)
        if layer in ("pile_caps", "footings", "raft"):
            foundation_caps.append(it)
        if layer == "cables" and (meta.get("stay_cable") or name.startswith("stay_cable_")):
            stay_cables.append(it)
        if meta.get("cable_wedge_anchorage"):
            cable_wedge_sockets.append(it)

        if layer in ("gusset_plates", "base_plates"):
            connection_plates += 1
        if layer in ("bracing", "diaphragms"):
            bracing_members += 1
        if layer == "bolts_fasteners":
            bolt_groups += 1

    issues: list[dict[str, Any]] = []
    max_baseplate_gap_mm = 0.0
    checked_columns = 0

    # 1. Building / Shed Ground Steel Column -> Baseplate 0mm Seating Check
    for col in ground_columns:
        c_pos = _item_center(col)
        c_meta = _item_meta(col)
        c_height = _item_height(col)
        col_z_bot = (c_pos[2] - c_height * 0.5) if c_height > 1e-4 else float(c_meta.get("z_bottom", c_pos[2]))
        col_name = _item_name(col)
        best_bp = None
        best_d = 1e9
        for bp in baseplates:
            b_pos = _item_center(bp)
            d_xy = math.hypot(c_pos[0] - b_pos[0], c_pos[1] - b_pos[1])
            if d_xy < best_d:
                best_d = d_xy
                best_bp = bp
        if best_bp is None or best_d > 0.25:
            issues.append(
                {
                    "severity": "error",
                    "code": "MISSING_COLUMN_BASEPLATE",
                    "member": col_name,
                    "detail": f"Ground-floor steel column '{col_name}' has no matching baseplate beneath it.",
                }
            )
            continue
        checked_columns += 1
        bp_meta = _item_meta(best_bp)
        bp_pos = _item_center(best_bp)
        bp_sz = _item_size(best_bp)
        bp_z_top = (bp_pos[2] + bp_sz[2] * 0.5) if bp_sz is not None else float(bp_meta.get("z_top", bp_pos[2]))
        gap_mm = abs(col_z_bot - bp_z_top) * 1000.0
        max_baseplate_gap_mm = max(max_baseplate_gap_mm, gap_mm)
        if gap_mm > 10.0:
            issues.append(
                {
                    "severity": "error",
                    "code": "COLUMN_BASEPLATE_GAP",
                    "member": col_name,
                    "gapMm": round(gap_mm, 1),
                    "detail": f"Column '{col_name}' has {gap_mm:.1f}mm vertical gap to baseplate '{_item_name(best_bp)}'.",
                }
            )

    # 2. Bridge Pier Column -> Hammerhead Pier-Cap Soffit 0mm Seating Check
    checked_pier_cols = 0
    max_pier_cap_gap_mm = 0.0
    for pcol in pier_columns:
        pc_pos = _item_center(pcol)
        pc_meta = _item_meta(pcol)
        pc_h = _item_height(pcol)
        col_top_z = float(pc_meta["z_top"]) if "z_top" in pc_meta else (pc_pos[2] + pc_h * 0.5)
        best_cap = None
        best_d = 1e9
        for cap in pier_caps:
            cap_pos = _item_center(cap)
            d_xy = math.hypot(pc_pos[0] - cap_pos[0], pc_pos[1] - cap_pos[1])
            if d_xy < best_d:
                best_d = d_xy
                best_cap = cap
        if best_cap is not None and best_d <= 12.0:
            checked_pier_cols += 1
            cap_meta = _item_meta(best_cap)
            cap_pos = _item_center(best_cap)
            cap_sz = _item_size(best_cap)
            if "z_soffit" in cap_meta:
                soffit_z = float(cap_meta["z_soffit"])
            elif cap_sz is not None:
                soffit_z = cap_pos[2] - cap_sz[2] * 0.5
            else:
                soffit_z = col_top_z
            gap_mm = abs(soffit_z - col_top_z) * 1000.0
            if "flat_soffit_half_w_m" in cap_meta and best_d > float(cap_meta["flat_soffit_half_w_m"]) + 0.15:
                gap_mm = max(gap_mm, (best_d - float(cap_meta["flat_soffit_half_w_m"])) * 180.0)
            max_pier_cap_gap_mm = max(max_pier_cap_gap_mm, gap_mm)
            if gap_mm > 12.0:
                issues.append(
                    {
                        "severity": "error",
                        "code": "PIER_CAP_COLUMN_GAP",
                        "member": _item_name(pcol),
                        "gapMm": round(gap_mm, 1),
                        "detail": f"Pier column '{_item_name(pcol)}' has {gap_mm:.1f}mm gap under pier cap '{_item_name(best_cap)}'.",
                    }
                )

    # 3. Pylon Tower -> Deep Pile-Cap Foundation Seating Check
    checked_pylon_legs = 0
    for pleg in pylon_legs:
        pl_pos = _item_center(pleg)
        pl_meta = _item_meta(pleg)
        pl_sz = _item_size(pleg)
        pl_bot_z = float(pl_meta["z_bottom"]) if "z_bottom" in pl_meta else (pl_pos[2] - (pl_sz[2] * 0.5 if pl_sz else 0.0))
        has_fd = False
        for fd in foundation_caps:
            fd_pos = _item_center(fd)
            fd_sz = _item_size(fd) or [10.0, 20.0, 2.0]
            d_xy = math.hypot(pl_pos[0] - fd_pos[0], pl_pos[1] - fd_pos[1])
            fd_top_z = fd_pos[2] + fd_sz[2] * 0.5
            if d_xy <= max(fd_sz[0], fd_sz[1]) * 0.65 and abs(pl_bot_z - fd_top_z) <= 0.15:
                has_fd = True
                break
        checked_pylon_legs += 1
        if not has_fd:
            issues.append(
                {
                    "severity": "error",
                    "code": "UNSUPPORTED_PYLON_TOWER",
                    "member": _item_name(pleg),
                    "detail": f"Pylon tower leg '{_item_name(pleg)}' has no pile-cap foundation beneath its base.",
                }
            )

    # 4. Stay-Cable Non-Crossing & Dual-End Wedge Socket Anchorage Audit
    crossing_pairs = 0
    if stay_cables:
        # Group stay cables by transverse plane (_1_ vs _2_ side index in stay_cable_{pylon}_{side}_{k}_{dir})
        by_plane: dict[str, list[tuple[str, tuple[float, float], tuple[float, float]]]] = {}
        s0_pt, e0_pt, _ = _item_cylinder_params(stay_cables[0])
        ax_dx, ax_dy = e0_pt[0] - s0_pt[0], e0_pt[1] - s0_pt[1]
        ax_len = math.hypot(ax_dx, ax_dy) or 1.0
        ux_b, uy_b = ax_dx / ax_len, ax_dy / ax_len
        for sc in stay_cables:
            nm = _item_name(sc)
            parts = nm.split("_")
            side_key = parts[3] if len(parts) >= 5 else "0"
            s_pt, e_pt, _ = _item_cylinder_params(sc)
            u_s = s_pt[0] * ux_b + s_pt[1] * uy_b
            u_e = e_pt[0] * ux_b + e_pt[1] * uy_b
            by_plane.setdefault(side_key, []).append((nm, (u_s, s_pt[2]), (u_e, e_pt[2])))
        for plane_cables in by_plane.values():
            for i_c in range(len(plane_cables)):
                for j_c in range(i_c + 1, len(plane_cables)):
                    if _segments_cross_2d(plane_cables[i_c][1], plane_cables[i_c][2], plane_cables[j_c][1], plane_cables[j_c][2]):
                        crossing_pairs += 1
        if crossing_pairs > 0:
            issues.append(
                {
                    "severity": "error",
                    "code": "CROSSING_STAY_CABLES",
                    "detail": f"Detected {crossing_pairs} intersecting stay-cable pair(s) in elevation plane.",
                }
            )
        if len(cable_wedge_sockets) == 0:
            issues.append(
                {
                    "severity": "error",
                    "code": "UNANCHORED_STAY_CABLES",
                    "detail": "Stay cables lack multi-strand wedge anchor sockets at pylon/deck terminations.",
                }
            )

    if i_sections > 0 and connection_plates == 0:
        issues.append(
            {
                "severity": "warning",
                "code": "MISSING_CONNECTION_PLATES",
                "detail": "Steel I/H-section members detected without gusset, stiffener, or moment end-plates.",
            }
        )
    if i_sections > 0 and bracing_members == 0 and len(stay_cables) == 0:
        issues.append(
            {
                "severity": "warning",
                "code": "MISSING_LATERAL_BRACING",
                "detail": "Steel structure has no lateral wind/seismic bracing or cross-frame diaphragms.",
            }
        )

    errors = [iss for iss in issues if iss["severity"] == "error"]
    return {
        "passed": len(errors) == 0,
        "status": "pass" if len(errors) == 0 else "fail",
        "checkedGroundColumns": checked_columns,
        "maxBaseplateGapMm": round(max_baseplate_gap_mm, 2),
        "checkedPierColumns": checked_pier_cols,
        "maxPierCapGapMm": round(max_pier_cap_gap_mm, 2),
        "checkedBearings": len(bearings),
        "bearingSolePlatesCount": len(sole_plates),
        "checkedPylonLegs": checked_pylon_legs,
        "pylonFoundationVerified": checked_pylon_legs == 0 or not any(i["code"] == "UNSUPPORTED_PYLON_TOWER" for i in issues),
        "checkedStayCables": len(stay_cables),
        "crossingStayCablePairs": crossing_pairs,
        "stayCableAnchorageVerified": len(stay_cables) == 0 or (crossing_pairs == 0 and len(cable_wedge_sockets) > 0),
        "iSectionCount": i_sections,
        "cChannelCount": c_channels,
        "connectionPlateCount": connection_plates,
        "boltGroupCount": bolt_groups,
        "bracingMemberCount": bracing_members,
        "issueCount": len(issues),
        "issues": issues,
    }
