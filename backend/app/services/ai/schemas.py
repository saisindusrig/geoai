"""Pydantic schema the AI design output MUST validate against."""

from pydantic import BaseModel, ConfigDict, Field, field_validator
from typing import Literal
import math


class DesignLayer(BaseModel):
    name: str
    description: str = ""


class DesignOutput(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    project_type: str = Field(min_length=1, max_length=80)
    summary: str
    assumptions: list[str] = Field(min_length=1)
    geometry: dict  # type-specific keys (length_m, deck_width_m, floors, ...)
    materials: dict = {}
    layers: list[DesignLayer] = []
    construction_sequence: list[str] = Field(min_length=3)
    risks: list[str] = Field(min_length=1)
    required_engineer_review: Literal[True] = True
    required_permissions: list[str] = []


    @field_validator("geometry")
    @classmethod
    def valid_dimensions(cls, values):
        for key, value in values.items():
            if key.endswith(("_m", "_sqm", "_mm")) or key in ("floors","pier_count"):
                if type(value) not in (float,int) or not math.isfinite(value) or value <= 0:
                    raise ValueError("Invalid design geometry")
        return values
