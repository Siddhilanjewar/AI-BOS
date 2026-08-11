from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.deps import get_current_user
from app.db.session import get_db
from app.models.agent_run import AuditLog
from app.models.employee import Employee
from app.models.project import Project
from app.models.user import User

router = APIRouter(prefix="/api/audit", tags=["audit"])


@router.get("")
def list_audit_logs(
    project_id: int | None = None,
    employee_id: str | None = None,
    agent_name: str | None = None,
    limit: int = 200,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    q = db.query(AuditLog)
    if project_id is not None:
        q = q.filter(AuditLog.project_id == project_id)
    if employee_id:
        q = q.filter(AuditLog.employee_id == employee_id)
    if agent_name:
        q = q.filter(AuditLog.agent_name == agent_name)
    rows = q.order_by(AuditLog.timestamp.desc()).limit(min(limit, 1000)).all()

    projects = {p.id: p.name for p in db.query(Project).all()}
    employees = {e.id: e.name for e in db.query(Employee).all()}

    return [
        {
            "id": r.id, "project_id": r.project_id, "project_name": projects.get(r.project_id, ""),
            "employee_id": r.employee_id, "employee_name": employees.get(r.employee_id, "") if r.employee_id else "",
            "agent_name": r.agent_name, "decision": r.decision, "score": r.score,
            "evidence": r.evidence_json, "validation": r.validation, "confidence": r.confidence,
            "reason": r.reason, "timestamp": r.timestamp,
        }
        for r in rows
    ]
