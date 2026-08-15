import datetime as dt

from pydantic import BaseModel


class ProjectRiskOut(BaseModel):
    id: int
    project_id: int
    task_id: int | None
    milestone_id: int | None
    employee_id: str | None
    risk_type: str
    severity: str
    reason: str
    impact: str
    recommended_action: str
    status: str
    created_at: dt.datetime
    updated_at: dt.datetime

    class Config:
        from_attributes = True
