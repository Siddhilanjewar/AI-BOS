import datetime as dt
from typing import Any

from pydantic import BaseModel


class ProjectScheduleOut(BaseModel):
    id: int
    project_id: int
    version: int
    generated_at: dt.datetime
    planned_end_date: dt.date | None
    predicted_end_date: dt.date | None
    critical_path_json: Any
    schedule_snapshot_json: Any
    is_current: bool
    created_by: str
    notes: str

    class Config:
        from_attributes = True
