from datetime import date, datetime, timezone

from sqlalchemy import String, Float, Integer, Date, DateTime, ForeignKey, Text, JSON, Boolean
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="")
    proposal_pdf_path: Mapped[str] = mapped_column(String(500), default="")
    start_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(String(30), default="UPLOADED")
    # UPLOADED | ANALYZING | RUNNING | COMPLETED | FAILED
    extracted_requirements_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))
    created_by: Mapped[str] = mapped_column(String(255), default="")

    activities: Mapped[list["ProjectActivity"]] = relationship(back_populates="project", cascade="all, delete-orphan")
    assignments: Mapped[list["ProjectAssignment"]] = relationship(back_populates="project", cascade="all, delete-orphan")
    milestones: Mapped[list["ProjectMilestone"]] = relationship(back_populates="project", cascade="all, delete-orphan")
    tasks: Mapped[list["ProjectTask"]] = relationship(back_populates="project", cascade="all, delete-orphan")
    risks: Mapped[list["ProjectRisk"]] = relationship(back_populates="project", cascade="all, delete-orphan")
    events: Mapped[list["ProjectEvent"]] = relationship(back_populates="project", cascade="all, delete-orphan")
    schedules: Mapped[list["ProjectSchedule"]] = relationship(back_populates="project", cascade="all, delete-orphan")
    approvals: Mapped[list["ManagerApproval"]] = relationship(back_populates="project", cascade="all, delete-orphan")


class ProjectActivity(Base):
    __tablename__ = "project_activities"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"), index=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="")
    required_skills_json: Mapped[list | None] = mapped_column(JSON, nullable=True)
    phase: Mapped[str] = mapped_column(String(100), default="")

    project: Mapped["Project"] = relationship(back_populates="activities")
    assignments: Mapped[list["ProjectAssignment"]] = relationship(back_populates="activity", cascade="all, delete-orphan")


class ProjectAssignment(Base):
    __tablename__ = "project_assignments"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"), index=True)
    activity_id: Mapped[int] = mapped_column(ForeignKey("project_activities.id"), index=True)
    employee_id: Mapped[str] = mapped_column(ForeignKey("employees.id"), index=True)
    raci_role: Mapped[str] = mapped_column(String(1))  # R | A | C | I
    is_primary: Mapped[bool] = mapped_column(Boolean, default=False)
    is_backup: Mapped[bool] = mapped_column(Boolean, default=False)
    is_alternative: Mapped[bool] = mapped_column(Boolean, default=False)
    score: Mapped[float] = mapped_column(Float, default=0.0)
    status: Mapped[str] = mapped_column(String(30), default="PROPOSED")  # PROPOSED | CONFIRMED | REJECTED
    allocated_hours_per_week: Mapped[float] = mapped_column(Float, default=0.0)
    reason: Mapped[str] = mapped_column(Text, default="")

    project: Mapped["Project"] = relationship(back_populates="assignments")
    activity: Mapped["ProjectActivity"] = relationship(back_populates="assignments")
