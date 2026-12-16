"""Read-only context still consumed by the site-wide assistant."""
from __future__ import annotations

from typing import Any
from sqlalchemy.orm import Session
from app.api.routes.estimates import latest_estimate
from app.core.project_catalog import project_type_family
from app.db.models import DesignScenario, Project, SiteAnalysis


def _latest_scenario(db: Session, project_id: int) -> DesignScenario | None:
    return (
        db.query(DesignScenario)
        .filter(DesignScenario.project_id == project_id)
        .order_by(DesignScenario.created_at.desc())
        .first()
    )


def _latest_analysis(db: Session, project_id: int) -> SiteAnalysis | None:
    return (
        db.query(SiteAnalysis)
        .filter(SiteAnalysis.project_id == project_id)
        .order_by(SiteAnalysis.created_at.desc())
        .first()
    )


def build_copilot_context(db: Session, project: Project) -> dict[str, Any]:
    scenario = _latest_scenario(db, project.id)
    analysis = _latest_analysis(db, project.id)
    estimate = latest_estimate(db, project.id)

    ctx: dict[str, Any] = {
        "project": {
            "id": project.id,
            "name": project.name,
            "project_type": project.project_type,
            "project_type_family": project_type_family(project.project_type),
            "status": project.status,
            "units": project.units,
            "location_name": project.location_name,
            "center_lat": project.center_lat,
            "center_lng": project.center_lng,
            "has_boundary": project.boundary_geojson is not None,
            "has_alignment": project.alignment_geojson is not None,
            "accuracy_tier": project.accuracy_tier,
            "survey_mode_enabled": project.survey_mode_enabled,
        },
        "boundary_geojson": project.boundary_geojson,
        "alignment_geojson": project.alignment_geojson,
    }

    if analysis:
        ctx["site_analysis"] = {
            "area_sqm": analysis.area_sqm,
            "perimeter_m": analysis.perimeter_m,
            "elevation_min_m": analysis.elevation_min_m,
            "elevation_max_m": analysis.elevation_max_m,
            "slope_percent_estimate": analysis.slope_percent_estimate,
            "risks": analysis.risks_json,
        }

    if scenario:
        ctx["latest_scenario"] = {
            "id": scenario.id,
            "name": scenario.name,
            "status": scenario.status,
            "input_parameters": scenario.input_parameters_json or {},
            "design_summary": (scenario.design_output_json or {}).get("summary"),
            "assumptions": scenario.assumptions_json or (scenario.design_output_json or {}).get("assumptions"),
            "risks": (scenario.design_output_json or {}).get("risks"),
        }
        design = scenario.design_output_json or {}
        calculated = design.get("calculated")
        if calculated:
            ctx["calculated_summary"] = {
                "quantities": calculated.get("quantities"),
                "cost_summary": calculated.get("cost_summary"),
                "timeline": calculated.get("timeline"),
            }

    if estimate:
        ctx["latest_estimate"] = {
            "concrete_m3": estimate.concrete_m3,
            "steel_kg": estimate.steel_kg,
            "excavation_m3": estimate.excavation_m3,
            "total_cost_estimate": estimate.total_cost_estimate,
            "line_item_count": len(estimate.line_items_json or []),
        }

    return ctx
