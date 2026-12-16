"""Contracts and read-only tool dispatch shared by the desktop and planner."""
from collections import Counter
from math import isfinite
from types import SimpleNamespace
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select

from app.db.models import ModelRevision, QuantityEstimate
from app.services.assistant import workspace_tools


LABELS = {
    "inspect_saved_cad": "Inspect native CAD and BIM evidence",
    "list_components": "Inspect saved components",
    "check_layout": "Run saved-model layout checks",
    "list_saved_results": "Find current saved analysis",
    "read_saved_result": "Read a saved analysis load case",
    "read_quantities": "Read saved quantities",
    "prepare_primitive_preview": "Prepare a conceptual column preview",
    "prepare_beam_preview": "Prepare a conceptual beam preview",
}
QUANTITIES = {
    "concrete_m3": ("Concrete", "m³"),
    "cement_bags": ("Cement", "bags"),
    "steel_kg": ("Steel", "kg"),
    "rebar_kg": ("Rebar", "kg"),
    "excavation_m3": ("Excavation", "m³"),
    "backfill_m3": ("Backfill", "m³"),
    "formwork_sqm": ("Formwork", "m²"),
    "asphalt_m3": ("Asphalt", "m³"),
    "pipe_length_m": ("Pipe length", "m"),
    "pipe_diameter_mm": ("Pipe diameter", "mm"),
}


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


Count = Annotated[int, Field(ge=0)]
Category = Literal["beam", "column", "foundation", "pier", "slab", "other"]
ToolName = Literal[
    "inspect_saved_cad", "list_components", "check_layout", "list_saved_results", "read_saved_result",
    "read_quantities", "prepare_primitive_preview", "prepare_beam_preview",
]


class Receipt(Contract):
    tool: ToolName
    available: bool


class FollowUp(Contract):
    previous_prompt: str = Field(max_length=2000)
    question: str | None = Field(default=None, max_length=700)
    previous_tools: list[Receipt] = Field(default_factory=list, max_length=6)


class PlannerRequest(Contract):
    request_id: str = Field(min_length=36, max_length=36)
    prompt: str = Field(min_length=1, max_length=4000)
    component_counts: dict[Category, Count]
    follow_up: FollowUp | None = None

    @model_validator(mode="after")
    def valid_request(self):
        UUID(self.request_id)
        if not self.prompt.strip():
            raise ValueError("Enter a project task.")
        return self


class Step(Contract):
    tool: ToolName
    arguments: dict = Field(default_factory=dict, max_length=12)


class Plan(Contract):
    steps: list[Step] = Field(default_factory=list, max_length=6)
    question: str | None = Field(default=None, min_length=1, max_length=700)

    @model_validator(mode="after")
    def plan_or_question(self):
        if bool(self.steps) == bool(self.question):
            raise ValueError("Return either tools or one clarification.")
        if sum(step.tool.startswith("prepare_") for step in self.steps) > 1:
            raise ValueError("Only one conceptual preview per task is supported.")
        return self


def describe_tools():
    tools = {}
    for name, description in LABELS.items():
        if name in workspace_tools.TOOLS:
            model, description = workspace_tools.TOOLS[name]
            schema = model.model_json_schema()
            for key in ("project_id", "revision_id"):
                schema["properties"].pop(key, None)
            schema["required"] = [key for key in schema.get("required", ()) if key in schema["properties"]]
        else:
            schema = {"type": "object", "properties": {}, "additionalProperties": False}
        tools[name] = {"description": description, "arguments": schema}
    return tools


def component_counts(document):
    categories = {"beam", "column", "foundation", "pier", "slab"}
    return dict(Counter(
        category if (category := str(item.get("category", "")).lower().rstrip("s")) in categories else "other"
        for item in document.get("components", [])
    ))


def read_revision(db, project_id, revision_id):
    row = db.get(ModelRevision, revision_id)
    if row is None or row.project_id != project_id:
        raise workspace_tools.WorkspaceRejected("Open a saved revision of this project.")
    latest = db.scalar(select(ModelRevision.id).where(
        ModelRevision.project_id == project_id,
        ModelRevision.design_scenario_id == row.design_scenario_id,
    ).order_by(ModelRevision.revision_number.desc()).limit(1))
    if latest != revision_id:
        raise workspace_tools.WorkspaceRejected("The source revision changed. Run the task on the current revision.")
    return row


def checked_arguments(step, project_id, revision_id):
    if {"project_id", "revision_id"} & step.arguments.keys():
        raise ValueError("The local engine assigns all project and revision identifiers.")
    if step.tool not in workspace_tools.TOOLS:
        if step.arguments:
            raise ValueError("This tool takes no arguments.")
        return {}
    model = workspace_tools.TOOLS[step.tool][0]
    arguments = {**step.arguments, "project_id": project_id}
    if "revision_id" in model.model_fields:
        arguments["revision_id"] = revision_id
    return model.model_validate(arguments).model_dump()


def execute(step, db, owner, project_id, revision_id):
    revision = read_revision(db, project_id, revision_id)
    arguments = checked_arguments(step, project_id, revision_id)
    if step.tool == "check_layout":
        from app.services.design.structural_layout import validate_layout
        result = validate_layout(revision.document_json)
        return {"passed": result["passed"], "violations": result["violations"][:40],
                "violationCount": len(result["violations"]), "note": result["disclaimer"]}
    if step.tool == "read_quantities":
        estimate = db.scalar(select(QuantityEstimate).where(
            QuantityEstimate.model_revision_id == revision.id,
            QuantityEstimate.design_scenario_id == revision.design_scenario_id,
        ).order_by(QuantityEstimate.id.desc()).limit(1))
        if estimate is None:
            raise workspace_tools.WorkspaceRejected("There is no quantity estimate for this saved revision. Generate one in Estimates first.")
        values = []
        for field, (label, unit) in QUANTITIES.items():
            value = getattr(estimate, field)
            if value is not None and isfinite(value):
                values.append({"label": label, "value": value, "unit": unit})
        return {"estimateId": estimate.id, "scenarioId": revision.design_scenario_id, "quantities": values}
    context = SimpleNamespace(project_id=project_id, revision_id=revision_id, dirty=False)
    result = workspace_tools.execute(step.tool, arguments, db, owner, context, revision=revision)
    if step.tool == "list_components":
        result["components"] = [
            {key: item[key] for key in ("id", "name", "category")} for item in result["components"]
        ]
        result["counts"] = component_counts(revision.document_json)
    return result
