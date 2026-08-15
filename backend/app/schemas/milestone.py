import datetime as dt

from pydantic import BaseModel


class MilestoneCreate(BaseModel):
    name: str
    description: str = ""
    sequence: int = 0
    planned_start: dt.date | None = None
    planned_end: dt.date | None = None
    priority: str = "MEDIUM"  # LOW | MEDIUM | HIGH | CRITICAL


class MilestoneUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    sequence: int | None = None
    planned_start: dt.date | None = None
    planned_end: dt.date | None = None
    actual_start: dt.date | None = None
    actual_end: dt.date | None = None
    status: str | None = None
    progress_percentage: float | None = None
    priority: str | None = None


class MilestoneOut(BaseModel):
    id: int
    project_id: int
    name: str
    description: str
    sequence: int
    planned_start: dt.date | None
    planned_end: dt.date | None
    actual_start: dt.date | None
    actual_end: dt.date | None
    status: str
    progress_percentage: float
    priority: str
    created_at: dt.datetime
    updated_at: dt.datetime

    class Config:
        from_attributes = True
