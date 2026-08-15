import datetime as dt

from pydantic import BaseModel


class TaskProgressUpdateIn(BaseModel):
    progress_percentage: float | None = None
    actual_start: dt.date | None = None
    actual_end: dt.date | None = None
    remaining_hours: float | None = None
    status: str | None = None
    comment: str = ""
    reported_by: str | None = None


class TaskProgressUpdateOut(BaseModel):
    id: int
    task_id: int
    reported_by: str | None
    progress_percentage: float
    actual_start: dt.date | None
    actual_end: dt.date | None
    remaining_hours: float | None
    status: str | None
    comment: str
    expected_progress_percentage: float | None
    variance: float | None
    created_at: dt.datetime

    class Config:
        from_attributes = True
