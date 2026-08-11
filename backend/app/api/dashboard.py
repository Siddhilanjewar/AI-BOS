import datetime as dt

from fastapi import APIRouter, Depends
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.deps import get_current_user
from app.db.session import get_db
from app.models.agent_run import AgentRun, ValidationResult
from app.models.employee import Employee
from app.models.project import Project, ProjectAssignment
from app.models.user import User

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])
settings = get_settings()


@router.get("/summary")
def get_summary(db: Session = Depends(get_db), _user: User = Depends(get_current_user)):
    total_projects = db.query(Project).count()
    projects_by_status = dict(
        db.query(Project.status, func.count(Project.id)).group_by(Project.status).all()
    )

    total_employees = db.query(Employee).count()
    active_employees = db.query(Employee).filter(Employee.employment_status == "ACTIVE").count()

    today_start = dt.datetime.combine(dt.date.today(), dt.time.min)
    total_agent_runs = db.query(AgentRun).count()
    agent_runs_today = db.query(AgentRun).filter(AgentRun.started_at >= today_start).count()
    failed_agent_runs = db.query(AgentRun).filter(AgentRun.status == "FAILED").count()

    validations = db.query(ValidationResult).all()
    avg_confidence = round(sum(v.confidence for v in validations) / len(validations), 1) if validations else 0.0
    pass_count = sum(1 for v in validations if v.validation == "PASS")
    pass_rate = round(100.0 * pass_count / len(validations), 1) if validations else 0.0

    # Live workload snapshot (independent of any single project's pipeline run).
    overloaded = []
    for emp in db.query(Employee).filter(Employee.employment_status == "ACTIVE").all():
        rows = db.query(ProjectAssignment).filter(
            ProjectAssignment.employee_id == emp.id, ProjectAssignment.status == "CONFIRMED"
        ).all()
        allocated = sum(r.allocated_hours_per_week for r in rows)
        utilization = round(100.0 * allocated / emp.available_hours_per_week, 1) if emp.available_hours_per_week else 0.0
        if utilization > settings.WORKLOAD_MAX_UTILIZATION:
            overloaded.append({"employee_id": emp.id, "name": emp.name, "utilization_percentage": utilization})

    recent_projects = (
        db.query(Project).order_by(Project.created_at.desc()).limit(5).all()
    )

    return {
        "total_projects": total_projects,
        "projects_by_status": projects_by_status,
        "total_employees": total_employees,
        "active_employees": active_employees,
        "total_agent_runs": total_agent_runs,
        "agent_runs_today": agent_runs_today,
        "failed_agent_runs": failed_agent_runs,
        "avg_validation_confidence": avg_confidence,
        "validation_pass_rate": pass_rate,
        "overloaded_employees": overloaded,
        "recent_projects": [
            {"id": p.id, "name": p.name, "status": p.status, "created_at": p.created_at} for p in recent_projects
        ],
    }
