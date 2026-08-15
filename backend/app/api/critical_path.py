from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.deps import get_current_user
from app.db.session import get_db
from app.models.execution import ProjectSchedule, ProjectTask
from app.models.project import Project
from app.models.user import User
from app.services.critical_path import generate_critical_path
from app.services.scheduler import SchedulingError

router = APIRouter(prefix="/api", tags=["critical-path"])


def _get_project_or_404(db: Session, project_id: int) -> Project:
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(404, "Project not found")
    return project


@router.post("/projects/{project_id}/critical-path/generate")
def generate_project_critical_path(
    project_id: int,
    persist: bool = True,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    _get_project_or_404(db, project_id)
    try:
        return generate_critical_path(db, project_id, persist=persist)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    except SchedulingError as exc:
        raise HTTPException(422, {"message": "Critical path analysis failed validation", "errors": exc.errors})


@router.get("/projects/{project_id}/critical-path")
def get_project_critical_path(project_id: int, db: Session = Depends(get_db), _user: User = Depends(get_current_user)):
    _get_project_or_404(db, project_id)
    schedule = (
        db.query(ProjectSchedule)
        .filter(ProjectSchedule.project_id == project_id, ProjectSchedule.is_current.is_(True))
        .first()
    )
    if not schedule or schedule.critical_path_json is None:
        raise HTTPException(404, "Critical path has not been generated for this project yet")

    tasks = db.query(ProjectTask).filter(ProjectTask.project_id == project_id).all()
    return {
        "critical_path": schedule.critical_path_json,
        "tasks": [
            {
                "task_code": t.task_code, "name": t.name, "planned_start": t.planned_start,
                "planned_end": t.planned_end, "slack_hours": t.slack_hours, "is_critical": t.is_critical,
            }
            for t in tasks
        ],
    }
