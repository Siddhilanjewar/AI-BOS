from datetime import date, datetime, timezone

from sqlalchemy import String, Float, Integer, Date, DateTime, ForeignKey, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class Employee(Base):
    __tablename__ = "employees"

    id: Mapped[str] = mapped_column(String(10), primary_key=True)  # e.g. E101
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(100), nullable=False)  # e.g. Backend Developer
    department: Mapped[str] = mapped_column(String(100), nullable=False)
    employment_status: Mapped[str] = mapped_column(String(30), default="ACTIVE")  # ACTIVE | ON_LEAVE | INACTIVE
    join_date: Mapped[date] = mapped_column(Date, nullable=False)
    available_hours_per_week: Mapped[float] = mapped_column(Float, default=40.0)

    skills: Mapped[list["EmployeeSkill"]] = relationship(back_populates="employee", cascade="all, delete-orphan")
    certifications: Mapped[list["EmployeeCertification"]] = relationship(back_populates="employee", cascade="all, delete-orphan")
    project_history: Mapped[list["EmployeeProjectHistory"]] = relationship(back_populates="employee", cascade="all, delete-orphan")
    performance_reviews: Mapped[list["EmployeePerformance"]] = relationship(back_populates="employee", cascade="all, delete-orphan")
    availability_records: Mapped[list["EmployeeAvailability"]] = relationship(back_populates="employee", cascade="all, delete-orphan")
    task_assignments: Mapped[list["TaskAssignment"]] = relationship(back_populates="employee", cascade="all, delete-orphan")
    resource_calendar_entries: Mapped[list["ResourceCalendar"]] = relationship(back_populates="employee", cascade="all, delete-orphan")


class EmployeeSkill(Base):
    __tablename__ = "employee_skills"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    employee_id: Mapped[str] = mapped_column(ForeignKey("employees.id"), index=True)
    skill_name: Mapped[str] = mapped_column(String(150), nullable=False)
    proficiency: Mapped[str] = mapped_column(String(30), default="INTERMEDIATE")  # BEGINNER|INTERMEDIATE|ADVANCED|EXPERT
    years_experience: Mapped[float] = mapped_column(Float, default=0.0)
    last_used_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    project_count: Mapped[int] = mapped_column(Integer, default=0)

    employee: Mapped["Employee"] = relationship(back_populates="skills")


class EmployeeCertification(Base):
    __tablename__ = "employee_certifications"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    employee_id: Mapped[str] = mapped_column(ForeignKey("employees.id"), index=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    issued_date: Mapped[date] = mapped_column(Date, nullable=False)
    expiry_date: Mapped[date | None] = mapped_column(Date, nullable=True)

    employee: Mapped["Employee"] = relationship(back_populates="certifications")


class EmployeeProjectHistory(Base):
    __tablename__ = "employee_project_history"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    employee_id: Mapped[str] = mapped_column(ForeignKey("employees.id"), index=True)
    project_name: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(150), nullable=False)
    technologies: Mapped[str] = mapped_column(Text, default="")  # comma-separated
    responsibilities: Mapped[str] = mapped_column(Text, default="")
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    outcome_rating: Mapped[float] = mapped_column(Float, default=0.0)  # 0-100

    employee: Mapped["Employee"] = relationship(back_populates="project_history")


class EmployeePerformance(Base):
    __tablename__ = "employee_performance"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    employee_id: Mapped[str] = mapped_column(ForeignKey("employees.id"), index=True)
    review_period: Mapped[str] = mapped_column(String(50), nullable=False)  # e.g. "2025-H2"
    quality_score: Mapped[float] = mapped_column(Float, default=0.0)  # 0-100
    delivery_score: Mapped[float] = mapped_column(Float, default=0.0)  # 0-100
    manager_eval_score: Mapped[float] = mapped_column(Float, default=0.0)  # 0-100
    notes: Mapped[str] = mapped_column(Text, default="")

    employee: Mapped["Employee"] = relationship(back_populates="performance_reviews")


class EmployeeAvailability(Base):
    __tablename__ = "employee_availability"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    employee_id: Mapped[str] = mapped_column(ForeignKey("employees.id"), index=True)
    date_from: Mapped[date] = mapped_column(Date, nullable=False)
    date_to: Mapped[date] = mapped_column(Date, nullable=False)
    type: Mapped[str] = mapped_column(String(30), default="LEAVE")  # HOLIDAY | LEAVE
    reason: Mapped[str] = mapped_column(String(255), default="")

    employee: Mapped["Employee"] = relationship(back_populates="availability_records")
