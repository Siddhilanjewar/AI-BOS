from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.deps import get_current_user
from app.db.session import get_db
from app.models.employee import Employee
from app.models.execution import ProjectTask, TaskAssignment
from app.models.project import Project
from app.models.user import User
from app.services.raci_engine import generate_raci_for_project

router = APIRouter(prefix="/api", tags=["raci"])


def _get_project_or_404(db: Session, project_id: int) -> Project:
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(404, "Project not found")
    return project


@router.post("/projects/{project_id}/raci/generate")
def generate_project_raci(
    project_id: int,
    persist: bool = True,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    _get_project_or_404(db, project_id)
    try:
        return generate_raci_for_project(db, project_id, persist=persist)
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@router.get("/projects/{project_id}/raci")
def get_project_raci(project_id: int, db: Session = Depends(get_db), _user: User = Depends(get_current_user)):
    _get_project_or_404(db, project_id)
    rows = (
        db.query(TaskAssignment, ProjectTask, Employee)
        .join(ProjectTask, TaskAssignment.task_id == ProjectTask.id)
        .join(Employee, TaskAssignment.employee_id == Employee.id)
        .filter(ProjectTask.project_id == project_id, TaskAssignment.raci_role.isnot(None))
        .order_by(ProjectTask.id.asc())
        .all()
    )
    return [
        {
            "task_id": task.id, "task_code": task.task_code, "task_name": task.name,
            "employee_id": employee.id, "employee_name": employee.name,
            "raci_role": assignment.raci_role, "is_primary": assignment.is_primary,
            "is_backup": assignment.is_backup, "is_alternative": assignment.is_alternative,
            "status": assignment.status, "score": assignment.score,
        }
        for assignment, task, employee in rows
    ]
