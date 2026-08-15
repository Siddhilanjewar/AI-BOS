import datetime as dt
from typing import Any

from pydantic import BaseModel


class ProjectCreate(BaseModel):
    name: str
    description: str = ""
    start_date: dt.date | None = None
    end_date: dt.date | None = None


class ProjectOut(BaseModel):
    id: int
    name: str
    description: str
    status: str
    start_date: dt.date | None
    end_date: dt.date | None
    created_at: dt.datetime
    proposal_pdf_path: str

    class Config:
        from_attributes = True


class ProjectUploadResponse(BaseModel):
    project: ProjectOut
    message: str


class AgentRunOut(BaseModel):
    id: int
    agent_name: str
    status: str
    input_json: Any
    output_json: Any
    decision: str
    evidence_json: Any
    confidence: float | None
    execution_time_ms: int | None
    started_at: dt.datetime | None
    finished_at: dt.datetime | None
    sequence: int

    class Config:
        from_attributes = True
