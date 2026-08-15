import datetime as dt

from pydantic import BaseModel


class DependencyOverrideIn(BaseModel):
    predecessor_task_code: str
    successor_task_code: str
    dependency_type: str = "FS"  # FS | SS | FF | SF
    lag_hours: float = 0.0


class WhatIfScenarioIn(BaseModel):
    task_hour_overrides: dict[str, float] = {}  # task_code -> hypothetical estimated_hours
    exclude_task_codes: list[str] = []
    add_dependencies: list[DependencyOverrideIn] = []
    remove_dependency_ids: list[int] = []
    project_start_date_override: dt.date | None = None
