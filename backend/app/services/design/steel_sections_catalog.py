"""IS 808:1989 / SP 6(1):1964 / IS 1161:2014 / IS 4923:1997 / IS 801 Cold-Formed Steel Section Catalog.

All section geometric properties are stored in IEEE-754 float64 SI units:
  area_mm2 [mm^2], depth_mm/width_mm/tf_mm/tw_mm/r* [mm], I* [mm^4], Z* [mm^3], Iw [mm^6], mass_kg_m [kg/m].
"""

from __future__ import annotations

import math
from typing import Final, Literal

from app.services.design.steel_constants import STEEL_RHO_KG_M3
from app.services.governance.models import StrictModel

CatalogEditionLiteral = Literal[
    "SP6_1964",
    "IS808_1989",
    "IS1161_2014",
    "IS4923_1997",
    "IS801_COLD",
]

SectionFamilyLiteral = Literal[
    "ISMB",
    "ISHB",
    "ISWB",
    "ISMC",
    "ISA",
    "CHS",
    "SHS",
    "RHS",
    "Z_PURLIN",
    "C_GIRT",
    "WELDED_I",
]


class SteelSectionProfile(StrictModel):
    designation: str
    family: SectionFamilyLiteral
    catalog_edition: CatalogEditionLiteral
    mass_kg_m: float
    area_mm2: float
    depth_mm: float
    width_mm: float
    tf_mm: float
    tw_mm: float
    root_radius_mm: float = 0.0
    toe_radius_mm: float = 0.0
    flange_taper_deg: float = 90.0
    izz_mm4: float
    iyy_mm4: float
    rzz_mm: float
    ryy_mm: float
    zez_mm3: float
    zpz_mm3: float
    zey_mm3: float
    zpy_mm3: float
    it_mm4: float
    iw_mm6: float = 0.0
    cyy_mm: float = 0.0
    shear_center_e0_mm: float = 0.0
    iuu_mm4: float = 0.0
    ivv_mm4: float = 0.0
    ruu_mm: float = 0.0
    rvv_mm: float = 0.0
    cz_mm: float = 0.0
    lip_mm: float = 0.0
    coating: str | None = None
    default_grade: str = "E250BR"


def _compute_i_torsion_warping(
    depth_mm: float, width_mm: float, tf_mm: float, tw_mm: float, iyy_mm4: float
) -> tuple[float, float]:
    """Open thin-walled Saint-Venant It (mm^4) and Vlasov warping Iw (mm^6)."""
    hw = max(1.0, depth_mm - tf_mm)
    it = (2.0 * width_mm * (tf_mm**3) + (depth_mm - 2.0 * tf_mm) * (tw_mm**3)) / 3.0
    iw = iyy_mm4 * (hw**2) / 4.0
    return it, iw


def _make_i(
    designation: str,
    family: SectionFamilyLiteral,
    edition: CatalogEditionLiteral,
    mass_kg_m: float,
    area_cm2: float,
    d_mm: float,
    bf_mm: float,
    tf_mm: float,
    tw_mm: float,
    r1_mm: float,
    izz_cm4: float,
    iyy_cm4: float,
    rzz_mm: float,
    ryy_mm: float,
    zez_cm3: float,
    zpz_cm3: float,
    zey_cm3: float | None = None,
    zpy_cm3: float | None = None,
    it_cm4: float | None = None,
    iw_mm6: float | None = None,
    flange_taper_deg: float = 98.0,
) -> SteelSectionProfile:
    iyy_mm4 = iyy_cm4 * 1e4
    it_auto, iw_auto = _compute_i_torsion_warping(d_mm, bf_mm, tf_mm, tw_mm, iyy_mm4)
    zey_val = zey_cm3 * 1e3 if zey_cm3 is not None else iyy_mm4 / (0.5 * bf_mm)
    zpy_val = zpy_cm3 * 1e3 if zpy_cm3 is not None else (0.5 * bf_mm * bf_mm * tf_mm + 0.25 * max(1.0, d_mm - 2.0 * tf_mm) * tw_mm * tw_mm)
    return SteelSectionProfile(
        designation=designation,
        family=family,
        catalog_edition=edition,
        mass_kg_m=mass_kg_m,
        area_mm2=area_cm2 * 100.0,
        depth_mm=d_mm,
        width_mm=bf_mm,
        tf_mm=tf_mm,
        tw_mm=tw_mm,
        root_radius_mm=r1_mm,
        toe_radius_mm=round(r1_mm * 0.5, 2),
        flange_taper_deg=flange_taper_deg,
        izz_mm4=izz_cm4 * 1e4,
        iyy_mm4=iyy_mm4,
        rzz_mm=rzz_mm,
        ryy_mm=ryy_mm,
        zez_mm3=zez_cm3 * 1e3,
        zpz_mm3=zpz_cm3 * 1e3,
        zey_mm3=zey_val,
        zpy_mm3=zpy_val,
        it_mm4=(it_cm4 * 1e4) if it_cm4 is not None else it_auto,
        iw_mm6=iw_mm6 if iw_mm6 is not None else iw_auto,
    )


def _make_channel(
    designation: str,
    edition: CatalogEditionLiteral,
    mass_kg_m: float,
    area_cm2: float,
    d_mm: float,
    bf_mm: float,
    tf_mm: float,
    tw_mm: float,
    r1_mm: float,
    cyy_mm: float,
    izz_cm4: float,
    iyy_cm4: float,
    rzz_mm: float,
    ryy_mm: float,
    zez_cm3: float,
    zpz_cm3: float,
) -> SteelSectionProfile:
    iyy_mm4 = iyy_cm4 * 1e4
    hw = max(1.0, d_mm - tf_mm)
    e0 = (3.0 * (bf_mm**2) * tf_mm) / (6.0 * bf_mm * tf_mm + hw * tw_mm)
    it, iw = _compute_i_torsion_warping(d_mm, bf_mm, tf_mm, tw_mm, iyy_mm4)
    zey_mm3 = iyy_mm4 / max(1.0, bf_mm - cyy_mm)
    zpy_mm3 = zey_mm3 * 1.35
    return SteelSectionProfile(
        designation=designation,
        family="ISMC",
        catalog_edition=edition,
        mass_kg_m=mass_kg_m,
        area_mm2=area_cm2 * 100.0,
        depth_mm=d_mm,
        width_mm=bf_mm,
        tf_mm=tf_mm,
        tw_mm=tw_mm,
        root_radius_mm=r1_mm,
        toe_radius_mm=round(r1_mm * 0.5, 2),
        flange_taper_deg=96.0,
        izz_mm4=izz_cm4 * 1e4,
        iyy_mm4=iyy_mm4,
        rzz_mm=rzz_mm,
        ryy_mm=ryy_mm,
        zez_mm3=zez_cm3 * 1e3,
        zpz_mm3=zpz_cm3 * 1e3,
        zey_mm3=zey_mm3,
        zpy_mm3=zpy_mm3,
        it_mm4=it,
        iw_mm6=iw,
        cyy_mm=cyy_mm,
        shear_center_e0_mm=e0,
    )


def _make_angle(
    designation: str,
    mass_kg_m: float,
    area_cm2: float,
    leg_a_mm: float,
    leg_b_mm: float,
    t_mm: float,
    r1_mm: float,
    cz_mm: float,
    izz_cm4: float,
    iyy_cm4: float,
    iuu_cm4: float,
    ivv_cm4: float,
    rvv_mm: float,
) -> SteelSectionProfile:
    area_mm2 = area_cm2 * 100.0
    izz_mm4 = izz_cm4 * 1e4
    iyy_mm4 = iyy_cm4 * 1e4
    iuu_mm4 = iuu_cm4 * 1e4
    ivv_mm4 = ivv_cm4 * 1e4
    rzz_mm = math.sqrt(izz_mm4 / area_mm2)
    ryy_mm = math.sqrt(iyy_mm4 / area_mm2)
    ruu_mm = math.sqrt(iuu_mm4 / area_mm2)
    zez_mm3 = izz_mm4 / max(1.0, leg_a_mm - cz_mm)
    zey_mm3 = iyy_mm4 / max(1.0, leg_b_mm - cz_mm)
    it_mm4 = ((leg_a_mm + leg_b_mm - t_mm) * (t_mm**3)) / 3.0
    return SteelSectionProfile(
        designation=designation,
        family="ISA",
        catalog_edition="SP6_1964",
        mass_kg_m=mass_kg_m,
        area_mm2=area_mm2,
        depth_mm=leg_a_mm,
        width_mm=leg_b_mm,
        tf_mm=t_mm,
        tw_mm=t_mm,
        root_radius_mm=r1_mm,
        toe_radius_mm=round(r1_mm * 0.5, 2),
        flange_taper_deg=90.0,
        izz_mm4=izz_mm4,
        iyy_mm4=iyy_mm4,
        rzz_mm=rzz_mm,
        ryy_mm=ryy_mm,
        zez_mm3=zez_mm3,
        zpz_mm3=zez_mm3 * 1.5,
        zey_mm3=zey_mm3,
        zpy_mm3=zey_mm3 * 1.5,
        it_mm4=it_mm4,
        iw_mm6=0.0,
        iuu_mm4=iuu_mm4,
        ivv_mm4=ivv_mm4,
        ruu_mm=ruu_mm,
        rvv_mm=rvv_mm,
        cz_mm=cz_mm,
    )


def _make_chs(designation: str, od_mm: float, t_mm: float, grade: str = "YSt310") -> SteelSectionProfile:
    di = od_mm - 2.0 * t_mm
    area = 0.25 * math.pi * (od_mm**2 - di**2)
    mass = area * 1e-6 * STEEL_RHO_KG_M3
    i_val = (math.pi / 64.0) * (od_mm**4 - di**4)
    r_val = math.sqrt(i_val / area)
    ze = i_val / (0.5 * od_mm)
    zp = ((od_mm**3) - (di**3)) / 6.0
    it = 2.0 * i_val  # Bredt-Batho closed circular torsion J = 2I
    return SteelSectionProfile(
        designation=designation,
        family="CHS",
        catalog_edition="IS1161_2014",
        mass_kg_m=round(mass, 3),
        area_mm2=round(area, 2),
        depth_mm=od_mm,
        width_mm=od_mm,
        tf_mm=t_mm,
        tw_mm=t_mm,
        root_radius_mm=0.0,
        toe_radius_mm=0.0,
        flange_taper_deg=90.0,
        izz_mm4=i_val,
        iyy_mm4=i_val,
        rzz_mm=r_val,
        ryy_mm=r_val,
        zez_mm3=ze,
        zpz_mm3=zp,
        zey_mm3=ze,
        zpy_mm3=zp,
        it_mm4=it,
        iw_mm6=0.0,
        default_grade=grade,
    )


def _make_box(
    designation: str,
    family: Literal["SHS", "RHS"],
    d_mm: float,
    b_mm: float,
    t_mm: float,
    *,
    mass_override: float | None = None,
    area_override_cm2: float | None = None,
    izz_override_cm4: float | None = None,
    iyy_override_cm4: float | None = None,
    zpz_override_cm3: float | None = None,
    grade: str = "YSt310",
) -> SteelSectionProfile:
    # IS 4923 corner radius allowance ~ 2t outer / t inner
    area = area_override_cm2 * 100.0 if area_override_cm2 is not None else (2.0 * t_mm * (d_mm + b_mm - 2.0 * t_mm) - (4.0 - math.pi) * (t_mm**2))
    mass = mass_override if mass_override is not None else (area * 1e-6 * STEEL_RHO_KG_M3)
    di = d_mm - 2.0 * t_mm
    bi = b_mm - 2.0 * t_mm
    izz = izz_override_cm4 * 1e4 if izz_override_cm4 is not None else (b_mm * (d_mm**3) - bi * (di**3)) / 12.0
    iyy = iyy_override_cm4 * 1e4 if iyy_override_cm4 is not None else (d_mm * (b_mm**3) - di * (bi**3)) / 12.0
    rzz = math.sqrt(izz / area)
    ryy = math.sqrt(iyy / area)
    zez = izz / (0.5 * d_mm)
    zey = iyy / (0.5 * b_mm)
    zpz = zpz_override_cm3 * 1e3 if zpz_override_cm3 is not None else (b_mm * (d_mm**2) - bi * (di**2)) / 4.0
    zpy = (d_mm * (b_mm**2) - di * (bi**2)) / 4.0
    am = (d_mm - t_mm) * (b_mm - t_mm)
    perim_m = 2.0 * ((d_mm - t_mm) + (b_mm - t_mm))
    it = (4.0 * (am**2) * t_mm) / perim_m  # Bredt-Batho closed box torsion
    return SteelSectionProfile(
        designation=designation,
        family=family,
        catalog_edition="IS4923_1997",
        mass_kg_m=round(mass, 3),
        area_mm2=round(area, 2),
        depth_mm=d_mm,
        width_mm=b_mm,
        tf_mm=t_mm,
        tw_mm=t_mm,
        root_radius_mm=round(1.5 * t_mm, 2),
        toe_radius_mm=round(1.5 * t_mm, 2),
        flange_taper_deg=90.0,
        izz_mm4=izz,
        iyy_mm4=iyy,
        rzz_mm=rzz,
        ryy_mm=ryy,
        zez_mm3=zez,
        zpz_mm3=zpz,
        zey_mm3=zey,
        zpy_mm3=zpy,
        it_mm4=it,
        iw_mm6=0.0,
        default_grade=grade,
    )


def _make_cold_formed(
    designation: str,
    family: Literal["Z_PURLIN", "C_GIRT"],
    d_mm: float,
    b_mm: float,
    lip_mm: float,
    t_mm: float,
    coating: str = "Z275",
) -> SteelSectionProfile:
    # Midline strip area & moments for cold-formed lipped Z or C section
    area = t_mm * (d_mm + 2.0 * b_mm + 2.0 * lip_mm - 4.0 * t_mm)
    mass = area * 1e-6 * STEEL_RHO_KG_M3
    hd = d_mm * 0.5 - t_mm * 0.5
    izz = (t_mm * (d_mm**3)) / 12.0 + 2.0 * (b_mm * t_mm * (hd**2)) + 2.0 * (lip_mm * t_mm * ((hd - lip_mm * 0.5) ** 2))
    iyy = 2.0 * (t_mm * (b_mm**3) / 12.0 + b_mm * t_mm * ((b_mm * 0.5) ** 2)) + 2.0 * (lip_mm * t_mm * (b_mm**2))
    if family == "C_GIRT":
        iyy *= 0.45
    rzz = math.sqrt(izz / area)
    ryy = math.sqrt(iyy / area)
    zez = izz / (0.5 * d_mm)
    zey = iyy / max(1.0, b_mm)
    it = ((d_mm + 2.0 * b_mm + 2.0 * lip_mm) * (t_mm**3)) / 3.0
    iw = iyy * ((d_mm - t_mm) ** 2) / 4.0
    return SteelSectionProfile(
        designation=designation,
        family=family,
        catalog_edition="IS801_COLD",
        mass_kg_m=round(mass, 3),
        area_mm2=round(area, 2),
        depth_mm=d_mm,
        width_mm=b_mm,
        tf_mm=t_mm,
        tw_mm=t_mm,
        root_radius_mm=round(1.5 * t_mm, 2),
        toe_radius_mm=round(1.0 * t_mm, 2),
        flange_taper_deg=90.0,
        izz_mm4=izz,
        iyy_mm4=iyy,
        rzz_mm=rzz,
        ryy_mm=ryy,
        zez_mm3=zez,
        zpz_mm3=zez * 1.15,
        zey_mm3=zey,
        zpy_mm3=zey * 1.25,
        it_mm4=it,
        iw_mm6=iw,
        lip_mm=lip_mm,
        coating=coating,
        default_grade="E350",
    )


def _build_catalog() -> list[SteelSectionProfile]:
    items: list[SteelSectionProfile] = [
        # ----------------------------------------------------------------------
        # SP 6(1):1964 / IS 808:1964 ISMB 150..600
        # ----------------------------------------------------------------------
        _make_i("ISMB 150", "ISMB", "SP6_1964", 14.9, 19.00, 150.0, 80.0, 7.6, 4.8, 9.0, 726.4, 52.6, 61.8, 16.6, 96.9, 110.5),
        _make_i("ISMB 175", "ISMB", "SP6_1964", 19.3, 24.62, 175.0, 90.0, 8.6, 5.5, 10.0, 1272.0, 85.0, 71.9, 18.6, 145.4, 166.1),
        _make_i("ISMB 200", "ISMB", "SP6_1964", 25.4, 32.33, 200.0, 100.0, 10.8, 5.7, 11.0, 2235.4, 150.0, 83.2, 21.5, 223.5, 253.86),
        _make_i("ISMB 225", "ISMB", "SP6_1964", 31.2, 39.72, 225.0, 110.0, 11.8, 6.5, 12.0, 3441.8, 218.3, 93.1, 23.4, 305.9, 348.3),
        _make_i("ISMB 250", "ISMB", "SP6_1964", 37.3, 47.55, 250.0, 125.0, 12.5, 6.9, 13.0, 5131.6, 334.5, 103.9, 26.5, 410.5, 465.7),
        _make_i("ISMB 300", "ISMB", "SP6_1964", 44.2, 56.26, 300.0, 140.0, 13.1, 7.7, 14.0, 8603.6, 453.9, 123.7, 28.4, 573.6, 651.74),
        _make_i("ISMB 350", "ISMB", "SP6_1964", 52.4, 66.71, 350.0, 140.0, 14.2, 8.1, 14.0, 13630.3, 537.7, 142.9, 28.4, 778.9, 889.6, it_cm4=32.8, iw_mm6=1.51e11),
        _make_i("ISMB 400", "ISMB", "SP6_1964", 61.6, 78.46, 400.0, 140.0, 16.0, 8.9, 14.0, 20458.4, 622.1, 161.5, 28.2, 1022.9, 1176.18),
        _make_i("ISMB 450", "ISMB", "SP6_1964", 72.4, 92.27, 450.0, 150.0, 17.4, 9.4, 15.0, 30390.8, 834.0, 181.5, 30.1, 1350.7, 1533.4),
        _make_i("ISMB 500", "ISMB", "SP6_1964", 86.9, 110.74, 500.0, 180.0, 17.2, 10.2, 17.0, 45218.3, 1369.8, 202.1, 35.2, 1808.7, 2074.67),
        _make_i("ISMB 550", "ISMB", "SP6_1964", 103.7, 132.11, 550.0, 190.0, 19.3, 11.2, 18.0, 64893.6, 1833.8, 221.6, 37.3, 2359.8, 2712.0),
        _make_i("ISMB 600", "ISMB", "SP6_1964", 122.6, 156.21, 600.0, 210.0, 20.8, 12.0, 20.0, 91813.0, 2651.0, 242.4, 41.2, 3060.4, 3510.63),
        # ----------------------------------------------------------------------
        # SP 6(1):1964 ISHB 150..450
        # ----------------------------------------------------------------------
        _make_i("ISHB 150", "ISHB", "SP6_1964", 27.1, 34.48, 150.0, 150.0, 9.0, 5.4, 8.0, 1455.6, 431.7, 65.0, 35.4, 194.1, 215.2, 57.6, 87.9),
        _make_i("ISHB 200", "ISHB", "SP6_1964", 37.3, 47.54, 200.0, 200.0, 9.0, 6.1, 9.0, 3608.4, 967.1, 87.1, 45.1, 360.8, 398.1, 96.7, 146.5),
        _make_i("ISHB 225", "ISHB", "SP6_1964", 43.1, 54.94, 225.0, 225.0, 9.1, 6.5, 10.0, 5279.5, 1353.8, 98.0, 49.6, 469.3, 517.8, 120.3, 182.9),
        _make_i("ISHB 250", "ISHB", "SP6_1964", 51.0, 64.96, 250.0, 250.0, 9.7, 6.9, 10.0, 7736.5, 1961.3, 109.1, 54.9, 618.9, 681.5, 156.9, 238.5),
        _make_i("ISHB 300", "ISHB", "SP6_1964", 58.8, 74.85, 300.0, 250.0, 10.6, 7.6, 11.0, 12545.2, 2193.6, 129.5, 54.1, 836.3, 921.7, 175.5, 267.8),
        _make_i("ISHB 350", "ISHB", "SP6_1964", 72.4, 92.21, 350.0, 250.0, 11.6, 10.1, 12.0, 19802.8, 2510.5, 146.5, 52.2, 1131.6, 1283.7, 200.8, 314.0),
        _make_i("ISHB 400", "ISHB", "SP6_1964", 82.2, 104.66, 400.0, 250.0, 12.7, 10.6, 14.0, 28884.0, 2782.5, 166.1, 51.6, 1444.2, 1647.0, 222.6, 355.0),
        _make_i("ISHB 450", "ISHB", "SP6_1964", 92.5, 117.78, 450.0, 250.0, 13.7, 11.3, 15.0, 40349.9, 3045.0, 185.0, 50.8, 1793.3, 2060.0, 243.6, 390.0),
        # ----------------------------------------------------------------------
        # SP 6(1):1964 ISWB 150..600
        # ----------------------------------------------------------------------
        _make_i("ISWB 150", "ISWB", "SP6_1964", 17.0, 21.67, 150.0, 100.0, 7.0, 5.4, 8.0, 839.1, 94.8, 62.2, 20.9, 111.9, 126.9),
        _make_i("ISWB 200", "ISWB", "SP6_1964", 28.8, 36.71, 200.0, 140.0, 9.0, 6.1, 9.0, 2624.5, 328.8, 84.6, 29.9, 262.5, 293.5),
        _make_i("ISWB 250", "ISWB", "SP6_1964", 40.9, 52.05, 250.0, 200.0, 9.0, 6.7, 10.0, 5943.1, 857.5, 106.9, 40.6, 475.4, 527.0),
        _make_i("ISWB 300", "ISWB", "SP6_1964", 48.1, 61.33, 300.0, 200.0, 10.0, 7.4, 11.0, 9821.6, 990.1, 126.6, 40.2, 654.8, 731.2),
        _make_i("ISWB 350", "ISWB", "SP6_1964", 56.9, 72.50, 350.0, 200.0, 11.4, 8.0, 12.0, 15521.7, 1175.9, 146.3, 40.3, 887.0, 995.5),
        _make_i("ISWB 400", "ISWB", "SP6_1964", 66.7, 85.01, 400.0, 200.0, 13.0, 8.6, 13.0, 23426.7, 1388.0, 166.0, 40.4, 1171.3, 1320.0),
        _make_i("ISWB 450", "ISWB", "SP6_1964", 79.4, 101.15, 450.0, 200.0, 15.4, 9.2, 14.0, 35057.6, 1706.7, 186.2, 41.1, 1558.1, 1760.5),
        _make_i("ISWB 500", "ISWB", "SP6_1964", 95.2, 121.22, 500.0, 250.0, 14.7, 9.9, 15.0, 52290.9, 2987.8, 207.7, 49.6, 2091.6, 2352.0),
        _make_i("ISWB 550", "ISWB", "SP6_1964", 112.5, 143.34, 550.0, 250.0, 17.6, 10.5, 16.0, 74906.1, 3740.6, 228.6, 51.1, 2723.9, 3067.0),
        _make_i("ISWB 600", "ISWB", "SP6_1964", 133.7, 170.38, 600.0, 250.0, 21.3, 11.2, 17.0, 106198.5, 4702.5, 249.7, 52.5, 3540.0, 3987.0),
        # ----------------------------------------------------------------------
        # IS 808:1989 Revised Rollings (MB/HB/MC)
        # ----------------------------------------------------------------------
        _make_i("MB 200", "ISMB", "IS808_1989", 24.2, 30.8, 200.0, 100.0, 10.8, 5.7, 11.0, 2119.0, 147.0, 82.9, 21.8, 211.9, 243.0, flange_taper_deg=90.0),
        _make_i("MB 300", "ISMB", "IS808_1989", 46.0, 58.6, 300.0, 140.0, 13.1, 7.7, 14.0, 8985.7, 486.0, 123.8, 28.8, 599.0, 683.0, flange_taper_deg=90.0),
        _make_i("MB 350", "ISMB", "IS808_1989", 52.4, 66.7, 350.0, 140.0, 14.2, 8.1, 14.0, 13630.0, 538.0, 142.9, 28.4, 778.9, 889.6, flange_taper_deg=90.0),
        _make_i("MB 400", "ISMB", "IS808_1989", 61.5, 78.4, 400.0, 140.0, 16.0, 8.9, 14.0, 20458.0, 622.0, 161.5, 28.2, 1022.9, 1176.0, flange_taper_deg=90.0),
        _make_i("MB 500", "ISMB", "IS808_1989", 86.9, 110.7, 500.0, 180.0, 17.2, 10.2, 17.0, 45218.0, 1370.0, 202.1, 35.2, 1808.7, 2075.0, flange_taper_deg=90.0),
        _make_i("MB 600", "ISMB", "IS808_1989", 122.6, 156.2, 600.0, 210.0, 20.8, 12.0, 20.0, 91813.0, 2651.0, 242.4, 41.2, 3060.4, 3511.0, flange_taper_deg=90.0),
        # ----------------------------------------------------------------------
        # SP 6(1):1964 ISMC 100..400
        # ----------------------------------------------------------------------
        _make_channel("ISMC 100", "SP6_1964", 9.56, 12.18, 100.0, 50.0, 7.5, 4.7, 9.0, 15.3, 186.7, 25.9, 39.2, 14.6, 37.3, 44.0),
        _make_channel("ISMC 125", "SP6_1964", 13.1, 16.69, 125.0, 65.0, 8.1, 5.0, 9.5, 19.4, 416.4, 59.9, 50.0, 19.0, 66.6, 78.2),
        _make_channel("ISMC 150", "SP6_1964", 16.8, 21.39, 150.0, 75.0, 9.0, 5.4, 10.0, 22.2, 779.4, 102.3, 60.4, 21.9, 103.9, 122.0),
        _make_channel("ISMC 175", "SP6_1964", 19.6, 24.91, 175.0, 75.0, 10.2, 5.7, 10.5, 22.0, 1223.3, 121.0, 70.1, 22.0, 139.8, 164.5),
        _make_channel("ISMC 200", "SP6_1964", 22.3, 28.21, 200.0, 75.0, 11.4, 6.2, 11.0, 21.7, 1830.0, 141.0, 80.5, 22.3, 183.0, 211.25),
        _make_channel("ISMC 225", "SP6_1964", 25.9, 33.01, 225.0, 80.0, 12.4, 6.4, 12.0, 23.0, 2694.6, 187.2, 90.3, 23.8, 239.5, 280.0),
        _make_channel("ISMC 250", "SP6_1964", 30.6, 38.97, 250.0, 80.0, 14.1, 7.1, 12.0, 23.0, 3816.8, 219.1, 99.0, 23.7, 305.3, 358.0),
        _make_channel("ISMC 300", "SP6_1964", 36.3, 46.30, 300.0, 90.0, 13.6, 7.8, 13.0, 23.6, 6420.0, 313.0, 117.8, 26.0, 428.0, 496.70),
        _make_channel("ISMC 350", "SP6_1964", 42.1, 53.66, 350.0, 100.0, 13.5, 8.1, 14.0, 24.4, 10008.0, 430.6, 136.6, 28.3, 571.9, 667.0),
        _make_channel("ISMC 400", "SP6_1964", 49.4, 62.93, 400.0, 100.0, 15.3, 8.6, 15.0, 24.2, 15082.8, 504.8, 154.8, 28.3, 754.1, 882.0),
        # ----------------------------------------------------------------------
        # SP 6(1):1964 ISA Equal & Unequal Angles
        # ----------------------------------------------------------------------
        _make_angle("ISA 50x50x6", 4.5, 5.68, 50.0, 50.0, 6.0, 6.0, 14.5, 12.9, 12.9, 20.6, 5.3, 9.6),
        _make_angle("ISA 65x65x6", 5.8, 7.44, 65.0, 65.0, 6.0, 6.5, 18.1, 29.1, 29.1, 46.3, 12.0, 12.7),
        _make_angle("ISA 75x75x6", 6.8, 8.66, 75.0, 75.0, 6.0, 7.0, 20.6, 45.7, 45.7, 72.7, 18.8, 14.7),
        _make_angle("ISA 75x75x8", 8.9, 11.38, 75.0, 75.0, 8.0, 7.0, 21.4, 59.0, 59.0, 93.7, 24.3, 14.6),
        _make_angle("ISA 90x90x8", 10.8, 13.79, 90.0, 90.0, 8.0, 8.5, 25.1, 104.2, 104.2, 165.6, 42.9, 17.6),
        _make_angle("ISA 100x100x8", 12.1, 15.39, 100.0, 100.0, 8.0, 8.5, 27.6, 145.1, 145.1, 230.6, 59.7, 19.7),
        _make_angle("ISA 100x100x10", 14.9, 19.03, 100.0, 100.0, 10.0, 8.5, 28.4, 177.0, 177.0, 280.0, 74.0, 19.7),
        _make_angle("ISA 110x110x10", 16.5, 21.06, 110.0, 110.0, 10.0, 10.0, 30.8, 238.4, 238.4, 378.4, 98.4, 21.6),
        _make_angle("ISA 130x130x12", 23.5, 29.82, 130.0, 130.0, 12.0, 10.0, 36.4, 473.8, 473.8, 752.2, 195.4, 25.6),
        _make_angle("ISA 150x150x12", 27.2, 34.59, 150.0, 150.0, 12.0, 12.0, 41.2, 735.4, 735.4, 1167.2, 303.6, 29.6),
        _make_angle("ISA 75x50x6", 5.6, 7.16, 75.0, 50.0, 6.0, 6.5, 24.4, 40.3, 14.3, 46.8, 7.8, 10.4),
        _make_angle("ISA 90x60x8", 8.9, 11.37, 90.0, 60.0, 8.0, 7.5, 29.6, 91.5, 32.4, 106.2, 17.7, 12.5),
        _make_angle("ISA 100x75x8", 10.5, 13.36, 100.0, 75.0, 8.0, 8.0, 31.0, 131.6, 63.3, 162.8, 32.1, 15.5),
        _make_angle("ISA 125x75x10", 14.9, 19.02, 125.0, 75.0, 10.0, 9.0, 41.5, 296.0, 80.4, 332.8, 43.6, 15.1),
        _make_angle("ISA 150x75x10", 16.9, 21.56, 150.0, 75.0, 10.0, 9.5, 52.3, 499.1, 85.3, 535.4, 49.0, 15.1),
        # ----------------------------------------------------------------------
        # IS 1161:2014 CHS Circular Hollow Sections
        # ----------------------------------------------------------------------
        _make_chs("CHS 60.3x3.6", 60.3, 3.6, "YSt240"),
        _make_chs("CHS 76.1x3.6", 76.1, 3.6, "YSt240"),
        _make_chs("CHS 88.9x4.0", 88.9, 4.0, "YSt310"),
        _make_chs("CHS 114.3x4.5", 114.3, 4.5, "YSt310"),
        _make_chs("CHS 139.7x4.8", 139.7, 4.8, "YSt310"),
        _make_chs("CHS 168.3x5.4", 168.3, 5.4, "YSt310"),
        _make_chs("CHS 193.7x5.9", 193.7, 5.9, "YSt310"),
        _make_chs("CHS 219.1x6.3", 219.1, 6.3, "YSt310"),
        _make_chs("CHS 273.0x8.0", 273.0, 8.0, "YSt310"),
        # ----------------------------------------------------------------------
        # IS 4923:1997 SHS & RHS Hollow Sections
        # ----------------------------------------------------------------------
        _make_box("SHS 72x72x4.0", "SHS", 72.0, 72.0, 4.0, grade="YSt310"),
        _make_box("SHS 91.5x91.5x4.5", "SHS", 91.5, 91.5, 4.5, grade="YSt310"),
        _make_box("SHS 100x100x5.0", "SHS", 100.0, 100.0, 5.0, grade="YSt310"),
        _make_box("SHS 132x132x5.4", "SHS", 132.0, 132.0, 5.4, grade="YSt310"),
        _make_box("SHS 150x150x6.0", "SHS", 150.0, 150.0, 6.0, grade="YSt310"),
        _make_box("RHS 122x61x4.5", "RHS", 122.0, 61.0, 4.5, grade="YSt310"),
        _make_box("RHS 145x82x5.4", "RHS", 145.0, 82.0, 5.4, grade="YSt310"),
        _make_box("RHS 200x100x6.0", "RHS", 200.0, 100.0, 6.0, mass_override=26.4, area_override_cm2=33.63, izz_override_cm4=1739.0, iyy_override_cm4=569.0, zpz_override_cm3=213.50, grade="YSt310"),
        _make_box("RHS 240x120x8.0", "RHS", 240.0, 120.0, 8.0, grade="YSt355"),
        # ----------------------------------------------------------------------
        # IS 801 / IS 811 Cold-Formed Lipped Z-Purlins & C-Girts
        # ----------------------------------------------------------------------
        _make_cold_formed("Z 150x50x25x2.0", "Z_PURLIN", 150.0, 50.0, 25.0, 2.0, "Z275"),
        _make_cold_formed("Z 175x60x20x2.0", "Z_PURLIN", 175.0, 60.0, 20.0, 2.0, "Z275"),
        _make_cold_formed("Z 200x65x20x2.5", "Z_PURLIN", 200.0, 65.0, 20.0, 2.5, "AZ150"),
        _make_cold_formed("Z 250x75x20x3.0", "Z_PURLIN", 250.0, 75.0, 20.0, 3.0, "AZ150"),
        _make_cold_formed("C 150x50x25x2.0", "C_GIRT", 150.0, 50.0, 25.0, 2.0, "Z275"),
        _make_cold_formed("C 175x60x20x2.0", "C_GIRT", 175.0, 60.0, 20.0, 2.0, "Z275"),
        _make_cold_formed("C 200x65x20x2.5", "C_GIRT", 200.0, 65.0, 20.0, 2.5, "AZ150"),
        _make_cold_formed("C 250x75x20x3.0", "C_GIRT", 250.0, 75.0, 20.0, 3.0, "AZ150"),
    ]
    return items


STEEL_SECTIONS_LIST: Final[list[SteelSectionProfile]] = _build_catalog()
_SECTIONS_BY_KEY: Final[dict[tuple[str, CatalogEditionLiteral], SteelSectionProfile]] = {
    (s.designation.upper(), s.catalog_edition): s for s in STEEL_SECTIONS_LIST
}


def _normalize_designation(designation: str) -> str:
    s = " ".join(designation.strip().upper().replace("_", " ").split())
    s = s.replace(" × ", "X").replace("×", "X").replace(" X ", "X")
    # Re-normalize ISMB/ISHB/ISWB/ISMC/MB/ISA/CHS/SHS/RHS/Z/C prefix spacing
    for prefix in ("ISMB", "ISHB", "ISWB", "ISMC", "ISA", "CHS", "SHS", "RHS", "MB"):
        if s.startswith(prefix) and len(s) > len(prefix) and s[len(prefix)] != " ":
            s = f"{prefix} {s[len(prefix):]}"
    if (s.startswith("Z ") or s.startswith("C ")) and "X" in s:
        s = s[0] + " " + s[2:].replace("X", "x")
    elif s.startswith(("Z1", "Z2", "C1", "C2")) and "X" in s:
        s = s[0] + " " + s[1:].replace("X", "x")
    elif any(s.startswith(p) for p in ("ISA ", "CHS ", "SHS ", "RHS ")):
        parts = s.split(" ", 1)
        s = f"{parts[0]} {parts[1].replace('X', 'x')}"
    return s


def get_section(
    designation: str,
    catalog_edition: CatalogEditionLiteral | None = None,
) -> SteelSectionProfile:
    """Look up a steel section by designation and optional explicit catalog_edition."""
    norm = _normalize_designation(designation)
    if catalog_edition is not None:
        key = (norm, catalog_edition)
        if key in _SECTIONS_BY_KEY:
            return _SECTIONS_BY_KEY[key]
        # Fallback match ignoring case on Z/C/x
        for (desig, ed), sec in _SECTIONS_BY_KEY.items():
            if ed == catalog_edition and desig.upper() == norm.upper():
                return sec
        raise KeyError(f"Section {designation!r} not found in catalog_edition={catalog_edition!r}.")

    # Default priority order: SP6_1964 -> IS808_1989 -> IS1161_2014 -> IS4923_1997 -> IS801_COLD
    for ed in ("SP6_1964", "IS808_1989", "IS1161_2014", "IS4923_1997", "IS801_COLD"):
        for (desig, sec_ed), sec in _SECTIONS_BY_KEY.items():
            if sec_ed == ed and desig.upper() == norm.upper():
                return sec
    raise KeyError(f"Unknown steel section designation: {designation!r}")


def list_sections(
    family: SectionFamilyLiteral | None = None,
    catalog_edition: CatalogEditionLiteral | None = None,
) -> list[SteelSectionProfile]:
    """List sections filtered by family and/or catalog_edition, sorted by unit mass."""
    out = [
        s
        for s in STEEL_SECTIONS_LIST
        if (family is None or s.family == family)
        and (catalog_edition is None or s.catalog_edition == catalog_edition)
    ]
    return sorted(out, key=lambda s: (s.depth_mm, s.mass_kg_m))


def build_welded_i_section(
    designation: str,
    depth_mm: float,
    flange_width_mm: float,
    tf_mm: float,
    tw_mm: float,
    *,
    default_grade: str = "E350C",
    catalog_edition: CatalogEditionLiteral = "IS808_1989",
) -> SteelSectionProfile:
    """Synthesize a built-up welded I-section or plate girder in IEEE-754 float64 SI units."""
    d = float(depth_mm)
    bf = float(flange_width_mm)
    tf = float(tf_mm)
    tw = float(tw_mm)
    if min(d, bf, tf, tw) <= 0.0 or d <= 2.0 * tf:
        raise ValueError("Welded I-section dimensions must be positive with depth > 2*tf.")
    hw = d - 2.0 * tf
    area = 2.0 * bf * tf + hw * tw
    mass = area * 1e-6 * STEEL_RHO_KG_M3
    izz = (bf * (d**3) - (bf - tw) * (hw**3)) / 12.0
    iyy = (2.0 * tf * (bf**3) + hw * (tw**3)) / 12.0
    rzz = math.sqrt(izz / area)
    ryy = math.sqrt(iyy / area)
    zez = izz / (0.5 * d)
    zey = iyy / (0.5 * bf)
    zpz = bf * tf * (d - tf) + 0.25 * tw * (hw**2)
    zpy = 0.5 * tf * (bf**2) + 0.25 * hw * (tw**2)
    it, iw = _compute_i_torsion_warping(d, bf, tf, tw, iyy)
    return SteelSectionProfile(
        designation=designation,
        family="WELDED_I",
        catalog_edition=catalog_edition,
        mass_kg_m=round(mass, 3),
        area_mm2=area,
        depth_mm=d,
        width_mm=bf,
        tf_mm=tf,
        tw_mm=tw,
        root_radius_mm=0.0,
        toe_radius_mm=0.0,
        flange_taper_deg=90.0,
        izz_mm4=izz,
        iyy_mm4=iyy,
        rzz_mm=rzz,
        ryy_mm=ryy,
        zez_mm3=zez,
        zpz_mm3=zpz,
        zey_mm3=zey,
        zpy_mm3=zpy,
        it_mm4=it,
        iw_mm6=iw,
        default_grade=default_grade,
    )
