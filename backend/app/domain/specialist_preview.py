"""Nonpersisting specialist preview and explicit-save references. No credentials."""
from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator

Hash = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
Identifier = Annotated[str, Field(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9_.:-]+$")]


class SpecialistPreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    scenario_id: int = Field(gt=0, le=2147483647)
    source_revision_id: int = Field(gt=0, le=2147483647)
    proposal_hash: Hash
    dependency_hash: Hash
    validation_hash: Hash
    require_approved: bool = False


class SpecialistSaveBinding(SpecialistPreviewRequest):
    proposal_version_id: Identifier
    candidate_id: Hash
    candidate_hash: Hash
    source_hash: Hash


Finite = Annotated[float, Field(allow_inf_nan=False)]


class AuthoredBox(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    id: str = Field(min_length=1, max_length=40, pattern=r"^[A-Za-z0-9_-]+$")
    role: Literal["BOX", "COLUMN", "BEAM"]
    dimensions: Annotated[list[Annotated[float, Field(gt=0,le=500000,allow_inf_nan=False)]], Field(min_length=3,max_length=3)]
    center: Annotated[list[Finite], Field(min_length=3,max_length=3)]
    heading_deg: float = Field(ge=-360,le=360,allow_inf_nan=False)


class SpecialistAuthoringRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    client_request_id: Identifier
    scenario_id: int = Field(gt=0,le=2147483647)
    source_revision_id: int = Field(gt=0,le=2147483647)
    site_selection_version_id: Identifier
    site_profile_version_id: Identifier
    title: str = Field(min_length=1,max_length=120)
    units: Literal["m","cm","mm"]
    boxes: Annotated[list[AuthoredBox],Field(min_length=1,max_length=20)]

    @model_validator(mode="after")
    def identities(self):
        if not self.title.strip() or len({b.id for b in self.boxes})!=len(self.boxes):raise ValueError("Enter a title and unique component labels")
        return self


class SpecialistAuthoringCreate(SpecialistAuthoringRequest):
    review_hash: Hash


class SpecialistSuggestionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    request: SpecialistAuthoringRequest
    instruction: str = Field(min_length=1, max_length=2000)
