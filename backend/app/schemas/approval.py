import datetime as dt
from typing import Any

from pydantic import BaseModel


class ManagerApprovalDecisionIn(BaseModel):
    decision: str  # APPROVED | REJECTED | MODIFIED
    decision_reason: str = ""
    modified_changes: dict | None = None  # e.g. {"employee_id": "..."} to override a REALLOCATION_APPROVAL


class ManagerApprovalOut(BaseModel):
    id: int
    project_id: int
    task_id: int | None
    task_assignment_id: int | None
    approval_type: str
    status: str
    proposed_by: str
    proposed_changes_json: Any
    decided_by: str | None
    decision_reason: str
    previous_value_json: Any
    new_value_json: Any
    created_at: dt.datetime
    decided_at: dt.datetime | None

    class Config:
        from_attributes = True
