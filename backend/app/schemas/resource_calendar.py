import datetime as dt

from pydantic import BaseModel


class ResourceCalendarOut(BaseModel):
    id: int
    employee_id: str
    date: dt.date
    available_hours: float
    leave_hours: float
    allocated_hours: float
    remaining_hours: float

    class Config:
        from_attributes = True
