import datetime as dt
from typing import Any

from pydantic import BaseModel


class TaskCreate(BaseModel):
    milestone_id: int | None = None
    parent_task_id: int | None = None
    task_code: str
    name: str
    description: str = ""
    task_type: str = ""
    priority: str = "MEDIUM"  # LOW | MEDIUM | HIGH | CRITICAL
    required_role: str = ""
    required_skills_json: list | None = None
    estimated_hours: float = 0.0
    planned_start: dt.date | None = None
    planned_end: dt.date | None = None
    deadline: dt.date | None = None


class TaskUpdate(BaseModel):
    milestone_id: int | None = None
    parent_task_id: int | None = None
    task_code: str | None = None
    name: str | None = None
    description: str | None = None
    task_type: str | None = None
    priority: str | None = None
    required_role: str | None = None
    required_skills_json: list | None = None
    estimated_hours: float | None = None
    remaining_hours: float | None = None
    planned_start: dt.date | None = None
    planned_end: dt.date | None = None
    actual_start: dt.date | None = None
    actual_end: dt.date | None = None
    deadline: dt.date | None = None
    progress_percentage: float | None = None
    status: str | None = None
    slack_hours: float | None = None
    is_critical: bool | None = None


class TaskOut(BaseModel):
    id: int
    project_id: int
    milestone_id: int | None
    parent_task_id: int | None
    task_code: str
    name: str
    description: str
    task_type: str
    priority: str
    required_role: str
    required_skills_json: Any
    estimated_hours: float
    remaining_hours: float
    planned_start: dt.date | None
    planned_end: dt.date | None
    actual_start: dt.date | None
    actual_end: dt.date | None
    deadline: dt.date | None
    progress_percentage: float
    status: str
    slack_hours: float | None
    is_critical: bool
    created_at: dt.datetime
    updated_at: dt.datetime

    class Config:
        from_attributes = True


class TaskDependencyCreate(BaseModel):
    predecessor_task_id: int
    successor_task_id: int
    dependency_type: str = "FS"  # FS | SS | FF | SF
    lag_hours: float = 0.0


class TaskDependencyOut(BaseModel):
    id: int
    predecessor_task_id: int
    successor_task_id: int
    dependency_type: str
    lag_hours: float

    class Config:
        from_attributes = True


class TaskAssignmentCreate(BaseModel):
    employee_id: str
    raci_role: str | None = None  # R | A | C | I
    is_primary: bool = False
    is_backup: bool = False
    is_alternative: bool = False
    allocated_hours: float = 0.0
    reason: str = ""


class TaskAssignmentUpdate(BaseModel):
    raci_role: str | None = None
    is_primary: bool | None = None
    is_backup: bool | None = None
    is_alternative: bool | None = None
    allocated_hours: float | None = None
    status: str | None = None  # PROPOSED | APPROVED | REJECTED | MODIFIED | CONFIRMED
    score: float | None = None
    reason: str | None = None


class TaskAssignmentOut(BaseModel):
    id: int
    task_id: int
    employee_id: str
    raci_role: str | None
    is_primary: bool
    is_backup: bool
    is_alternative: bool
    allocated_hours: float
    status: str
    score: float | None
    reason: str
    created_at: dt.datetime
    updated_at: dt.datetime

    class Config:
        from_attributes = True


class TaskCommentCreate(BaseModel):
    author: str = ""
    comment: str


class TaskCommentOut(BaseModel):
    id: int
    task_id: int
    author: str
    comment: str
    created_at: dt.datetime

    class Config:
        from_attributes = True


class TaskStatusHistoryOut(BaseModel):
    id: int
    task_id: int
    old_status: str | None
    new_status: str
    changed_by: str
    reason: str
    created_at: dt.datetime

    class Config:
        from_attributes = True
