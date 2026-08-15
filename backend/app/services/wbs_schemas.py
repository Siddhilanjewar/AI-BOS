"""Pydantic models used to validate the raw dict returned by the LLM's
structured() call for WBS generation, BEFORE any of it is trusted or
persisted (see wbs_generator.py). This is a strict shape/sanity check --
duplicate task codes, unknown dependency references, and cycles are checked
separately in wbs_generator._validate_candidate_semantics, since those are
cross-field/cross-object checks Pydantic field validators can't express."""
from pydantic import BaseModel, Field, field_validator


class WBSTaskCandidate(BaseModel):
    task_code: str
    name: str
    description: str = ""
    task_type: str = ""
    priority: str = "MEDIUM"  # LOW | MEDIUM | HIGH | CRITICAL
    required_role: str = ""
    required_skills: list[str] = Field(default_factory=list)
    estimated_hours: float
    depends_on: list[str] = Field(default_factory=list)  # task_codes of predecessor tasks

    @field_validator("task_code", "name")
    @classmethod
    def _not_blank(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("must not be blank")
        return v.strip()

    @field_validator("estimated_hours")
    @classmethod
    def _positive_hours(cls, v: float) -> float:
        if v <= 0:
            raise ValueError("estimated_hours must be positive")
        return v


class WBSMilestoneCandidate(BaseModel):
    name: str
    description: str = ""
    sequence: int = 0
    tasks: list[WBSTaskCandidate] = Field(default_factory=list)

    @field_validator("name")
    @classmethod
    def _not_blank(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("must not be blank")
        return v.strip()


class WBSCandidate(BaseModel):
    milestones: list[WBSMilestoneCandidate] = Field(default_factory=list)
