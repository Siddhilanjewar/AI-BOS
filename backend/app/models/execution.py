from datetime import date, datetime, timezone

from sqlalchemy import (
    String,
    Float,
    Integer,
    Date,
    DateTime,
    ForeignKey,
    Text,
    JSON,
    Boolean,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class ProjectMilestone(Base):
    __tablename__ = "project_milestones"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"), index=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="")
    sequence: Mapped[int] = mapped_column(Integer, default=0)
    planned_start: Mapped[date | None] = mapped_column(Date, nullable=True)
    planned_end: Mapped[date | None] = mapped_column(Date, nullable=True)
    actual_start: Mapped[date | None] = mapped_column(Date, nullable=True)
    actual_end: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(String(30), default="PLANNED")
    # PLANNED | IN_PROGRESS | COMPLETED | DELAYED | AT_RISK | BLOCKED | CANCELLED
    progress_percentage: Mapped[float] = mapped_column(Float, default=0.0)
    priority: Mapped[str] = mapped_column(String(20), default="MEDIUM")  # LOW | MEDIUM | HIGH | CRITICAL
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, onupdate=_utcnow)

    project: Mapped["Project"] = relationship(back_populates="milestones")
    tasks: Mapped[list["ProjectTask"]] = relationship(back_populates="milestone", cascade="all, delete-orphan")


class ProjectTask(Base):
    __tablename__ = "project_tasks"
    __table_args__ = (UniqueConstraint("project_id", "task_code", name="uq_project_task_code"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"), index=True)
    milestone_id: Mapped[int | None] = mapped_column(ForeignKey("project_milestones.id"), nullable=True, index=True)
    parent_task_id: Mapped[int | None] = mapped_column(ForeignKey("project_tasks.id"), nullable=True, index=True)
    task_code: Mapped[str] = mapped_column(String(50), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="")
    task_type: Mapped[str] = mapped_column(String(50), default="")  # free text, project-specific (not a fixed template)
    priority: Mapped[str] = mapped_column(String(20), default="MEDIUM")  # LOW | MEDIUM | HIGH | CRITICAL
    required_role: Mapped[str] = mapped_column(String(100), default="")
    required_skills_json: Mapped[list | None] = mapped_column(JSON, nullable=True)
    estimated_hours: Mapped[float] = mapped_column(Float, default=0.0)
    remaining_hours: Mapped[float] = mapped_column(Float, default=0.0)
    planned_start: Mapped[date | None] = mapped_column(Date, nullable=True)
    planned_end: Mapped[date | None] = mapped_column(Date, nullable=True)
    actual_start: Mapped[date | None] = mapped_column(Date, nullable=True)
    actual_end: Mapped[date | None] = mapped_column(Date, nullable=True)
    deadline: Mapped[date | None] = mapped_column(Date, nullable=True)
    progress_percentage: Mapped[float] = mapped_column(Float, default=0.0)
    status: Mapped[str] = mapped_column(String(30), default="NOT_STARTED")
    # NOT_STARTED | READY | IN_PROGRESS | BLOCKED | COMPLETED | DELAYED | AT_RISK | CANCELLED
    slack_hours: Mapped[float | None] = mapped_column(Float, nullable=True)
    is_critical: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, onupdate=_utcnow)

    project: Mapped["Project"] = relationship(back_populates="tasks")
    milestone: Mapped["ProjectMilestone | None"] = relationship(back_populates="tasks")
    parent_task: Mapped["ProjectTask | None"] = relationship(
        back_populates="subtasks", remote_side="ProjectTask.id"
    )
    subtasks: Mapped[list["ProjectTask"]] = relationship(back_populates="parent_task", cascade="all, delete-orphan")
    dependencies_out: Mapped[list["TaskDependency"]] = relationship(
        foreign_keys="TaskDependency.predecessor_task_id",
        back_populates="predecessor_task",
        cascade="all, delete-orphan",
    )
    dependencies_in: Mapped[list["TaskDependency"]] = relationship(
        foreign_keys="TaskDependency.successor_task_id",
        back_populates="successor_task",
        cascade="all, delete-orphan",
    )
    assignments: Mapped[list["TaskAssignment"]] = relationship(back_populates="task", cascade="all, delete-orphan")
    progress_updates: Mapped[list["TaskProgressUpdate"]] = relationship(
        back_populates="task", cascade="all, delete-orphan"
    )
    status_history: Mapped[list["TaskStatusHistory"]] = relationship(
        back_populates="task", cascade="all, delete-orphan"
    )
    comments: Mapped[list["TaskComment"]] = relationship(back_populates="task", cascade="all, delete-orphan")


class TaskDependency(Base):
    __tablename__ = "task_dependencies"
    __table_args__ = (
        UniqueConstraint("predecessor_task_id", "successor_task_id", name="uq_task_dependency_pair"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    predecessor_task_id: Mapped[int] = mapped_column(ForeignKey("project_tasks.id"), index=True)
    successor_task_id: Mapped[int] = mapped_column(ForeignKey("project_tasks.id"), index=True)
    dependency_type: Mapped[str] = mapped_column(String(2), default="FS")  # FS | SS | FF | SF
    lag_hours: Mapped[float] = mapped_column(Float, default=0.0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, onupdate=_utcnow)

    predecessor_task: Mapped["ProjectTask"] = relationship(
        foreign_keys=[predecessor_task_id], back_populates="dependencies_out"
    )
    successor_task: Mapped["ProjectTask"] = relationship(
        foreign_keys=[successor_task_id], back_populates="dependencies_in"
    )


class TaskAssignment(Base):
    __tablename__ = "task_assignments"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    task_id: Mapped[int] = mapped_column(ForeignKey("project_tasks.id"), index=True)
    employee_id: Mapped[str] = mapped_column(ForeignKey("employees.id"), index=True)
    raci_role: Mapped[str | None] = mapped_column(String(1), nullable=True)  # R | A | C | I
    is_primary: Mapped[bool] = mapped_column(Boolean, default=False)
    is_backup: Mapped[bool] = mapped_column(Boolean, default=False)
    is_alternative: Mapped[bool] = mapped_column(Boolean, default=False)
    allocated_hours: Mapped[float] = mapped_column(Float, default=0.0)
    status: Mapped[str] = mapped_column(String(30), default="PROPOSED")
    # PROPOSED | APPROVED | REJECTED | MODIFIED | CONFIRMED
    score: Mapped[float | None] = mapped_column(Float, nullable=True)
    reason: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, onupdate=_utcnow)

    task: Mapped["ProjectTask"] = relationship(back_populates="assignments")
    employee: Mapped["Employee"] = relationship(back_populates="task_assignments")


class TaskProgressUpdate(Base):
    __tablename__ = "task_progress_updates"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    task_id: Mapped[int] = mapped_column(ForeignKey("project_tasks.id"), index=True)
    reported_by: Mapped[str | None] = mapped_column(ForeignKey("employees.id"), nullable=True, index=True)
    progress_percentage: Mapped[float] = mapped_column(Float, default=0.0)
    actual_start: Mapped[date | None] = mapped_column(Date, nullable=True)
    actual_end: Mapped[date | None] = mapped_column(Date, nullable=True)
    remaining_hours: Mapped[float | None] = mapped_column(Float, nullable=True)
    status: Mapped[str | None] = mapped_column(String(30), nullable=True)
    comment: Mapped[str] = mapped_column(Text, default="")
    expected_progress_percentage: Mapped[float | None] = mapped_column(Float, nullable=True)
    variance: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)

    task: Mapped["ProjectTask"] = relationship(back_populates="progress_updates")


class TaskStatusHistory(Base):
    __tablename__ = "task_status_history"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    task_id: Mapped[int] = mapped_column(ForeignKey("project_tasks.id"), index=True)
    old_status: Mapped[str | None] = mapped_column(String(30), nullable=True)
    new_status: Mapped[str] = mapped_column(String(30), nullable=False)
    changed_by: Mapped[str] = mapped_column(String(255), default="")
    reason: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)

    task: Mapped["ProjectTask"] = relationship(back_populates="status_history")


class ResourceCalendar(Base):
    __tablename__ = "resource_calendars"
    __table_args__ = (UniqueConstraint("employee_id", "date", name="uq_resource_calendar_employee_date"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    employee_id: Mapped[str] = mapped_column(ForeignKey("employees.id"), index=True)
    date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    available_hours: Mapped[float] = mapped_column(Float, default=8.0)
    leave_hours: Mapped[float] = mapped_column(Float, default=0.0)
    allocated_hours: Mapped[float] = mapped_column(Float, default=0.0)
    remaining_hours: Mapped[float] = mapped_column(Float, default=8.0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, onupdate=_utcnow)

    employee: Mapped["Employee"] = relationship(back_populates="resource_calendar_entries")


class ProjectRisk(Base):
    __tablename__ = "project_risks"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"), index=True)
    task_id: Mapped[int | None] = mapped_column(ForeignKey("project_tasks.id"), nullable=True, index=True)
    milestone_id: Mapped[int | None] = mapped_column(ForeignKey("project_milestones.id"), nullable=True, index=True)
    employee_id: Mapped[str | None] = mapped_column(ForeignKey("employees.id"), nullable=True, index=True)
    risk_type: Mapped[str] = mapped_column(String(30), nullable=False)
    # DEADLINE | DEPENDENCY | RESOURCE | SKILL_GAP | WORKLOAD | CRITICAL_PATH | BLOCKED_TASK | INSUFFICIENT_EVIDENCE
    severity: Mapped[str] = mapped_column(String(20), default="LOW")  # LOW | MEDIUM | HIGH | CRITICAL
    reason: Mapped[str] = mapped_column(Text, default="")
    impact: Mapped[str] = mapped_column(Text, default="")
    recommended_action: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(30), default="OPEN")  # OPEN | ACKNOWLEDGED | MITIGATED | RESOLVED
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, onupdate=_utcnow)

    project: Mapped["Project"] = relationship(back_populates="risks")


class ProjectEvent(Base):
    __tablename__ = "project_events"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"), index=True)
    task_id: Mapped[int | None] = mapped_column(ForeignKey("project_tasks.id"), nullable=True, index=True)
    milestone_id: Mapped[int | None] = mapped_column(ForeignKey("project_milestones.id"), nullable=True, index=True)
    employee_id: Mapped[str | None] = mapped_column(ForeignKey("employees.id"), nullable=True, index=True)
    event_type: Mapped[str] = mapped_column(String(50), nullable=False)
    # TASK_STARTED | TASK_COMPLETED | TASK_COMPLETED_EARLY | TASK_DELAYED | TASK_BLOCKED |
    # DEPENDENCY_COMPLETED | DEPENDENCY_BLOCKED | MILESTONE_COMPLETED | MILESTONE_DELAYED |
    # RESOURCE_OVERLOADED | PROJECT_AT_RISK | PROJECT_DELAYED | RESOURCE_REALLOCATION_RECOMMENDED
    payload_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)

    project: Mapped["Project"] = relationship(back_populates="events")


class ProjectSchedule(Base):
    __tablename__ = "project_schedules"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"), index=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    generated_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)
    planned_end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    predicted_end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    critical_path_json: Mapped[list | None] = mapped_column(JSON, nullable=True)
    schedule_snapshot_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    is_current: Mapped[bool] = mapped_column(Boolean, default=True)
    created_by: Mapped[str] = mapped_column(String(255), default="system")
    notes: Mapped[str] = mapped_column(Text, default="")

    project: Mapped["Project"] = relationship(back_populates="schedules")


class ManagerApproval(Base):
    __tablename__ = "manager_approvals"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"), index=True)
    task_id: Mapped[int | None] = mapped_column(ForeignKey("project_tasks.id"), nullable=True, index=True)
    task_assignment_id: Mapped[int | None] = mapped_column(
        ForeignKey("task_assignments.id"), nullable=True, index=True
    )
    approval_type: Mapped[str] = mapped_column(String(50), nullable=False)
    # WBS_APPROVAL | ASSIGNMENT_APPROVAL | REALLOCATION_APPROVAL | SCHEDULE_APPROVAL | DEADLINE_CHANGE | PRIORITY_CHANGE
    status: Mapped[str] = mapped_column(String(30), default="PROPOSED")
    # PROPOSED | APPROVED | REJECTED | MODIFIED | CONFIRMED
    proposed_by: Mapped[str] = mapped_column(String(255), default="system")
    proposed_changes_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    decided_by: Mapped[str | None] = mapped_column(String(255), nullable=True)
    decision_reason: Mapped[str] = mapped_column(Text, default="")
    previous_value_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    new_value_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    project: Mapped["Project"] = relationship(back_populates="approvals")


class TaskComment(Base):
    __tablename__ = "task_comments"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    task_id: Mapped[int] = mapped_column(ForeignKey("project_tasks.id"), index=True)
    author: Mapped[str] = mapped_column(String(255), default="")
    comment: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)

    task: Mapped["ProjectTask"] = relationship(back_populates="comments")
