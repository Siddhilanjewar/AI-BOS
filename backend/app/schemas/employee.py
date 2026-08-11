import datetime as dt

from pydantic import BaseModel


class SkillOut(BaseModel):
    skill_name: str
    proficiency: str
    years_experience: float

    class Config:
        from_attributes = True


class CertificationOut(BaseModel):
    name: str
    issued_date: dt.date
    expiry_date: dt.date | None

    class Config:
        from_attributes = True


class ProjectHistoryOut(BaseModel):
    project_name: str
    role: str
    technologies: str
    responsibilities: str
    start_date: dt.date
    end_date: dt.date | None
    outcome_rating: float

    class Config:
        from_attributes = True


class PerformanceOut(BaseModel):
    review_period: str
    quality_score: float
    delivery_score: float
    manager_eval_score: float
    notes: str

    class Config:
        from_attributes = True


class AvailabilityOut(BaseModel):
    date_from: dt.date
    date_to: dt.date
    type: str
    reason: str

    class Config:
        from_attributes = True


class EmployeeSummaryOut(BaseModel):
    id: str
    name: str
    role: str
    department: str
    employment_status: str
    join_date: dt.date
    available_hours_per_week: float
    skill_count: int

    class Config:
        from_attributes = True


class EmployeeDetailOut(BaseModel):
    id: str
    name: str
    role: str
    department: str
    employment_status: str
    join_date: dt.date
    available_hours_per_week: float
    skills: list[SkillOut]
    certifications: list[CertificationOut]
    project_history: list[ProjectHistoryOut]
    performance_reviews: list[PerformanceOut]
    availability_records: list[AvailabilityOut]

    class Config:
        from_attributes = True
