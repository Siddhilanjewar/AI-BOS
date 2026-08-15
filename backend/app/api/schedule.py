from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.deps import get_current_user
from app.db.session import get_db
from app.models.execution import ProjectSchedule
from app.models.project import Project
from app.models.user import User
from app.schemas.schedule import ProjectScheduleOut
from app.services.scheduler import SchedulingError, generate_schedule

router = APIRouter(prefix="/api", tags=["schedule"])


def _get_project_or_404(db: Session, project_id: int) -> Project:
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(404, "Project not found")
    return project


@router.post("/projects/{project_id}/schedule/generate")
def generate_project_schedule(
    project_id: int,
    persist: bool = True,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    _get_project_or_404(db, project_id)
    try:
        return generate_schedule(db, project_id, persist=persist, triggered_by=user.email)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    except SchedulingError as exc:
        raise HTTPException(422, {"message": "Scheduling failed validation", "errors": exc.errors})


@router.get("/projects/{project_id}/schedule", response_model=ProjectScheduleOut)
def get_current_schedule(project_id: int, db: Session = Depends(get_db), _user: User = Depends(get_current_user)):
    _get_project_or_404(db, project_id)
    schedule = (
        db.query(ProjectSchedule)
        .filter(ProjectSchedule.project_id == project_id, ProjectSchedule.is_current.is_(True))
        .first()
    )
    if not schedule:
        raise HTTPException(404, "No schedule has been generated for this project yet")
    return ProjectScheduleOut.model_validate(schedule)


@router.get("/projects/{project_id}/schedule/history", response_model=list[ProjectScheduleOut])
def get_schedule_history(project_id: int, db: Session = Depends(get_db), _user: User = Depends(get_current_user)):
    _get_project_or_404(db, project_id)
    schedules = (
        db.query(ProjectSchedule)
        .filter(ProjectSchedule.project_id == project_id)
        .order_by(ProjectSchedule.version.desc())
        .all()
    )
    return [ProjectScheduleOut.model_validate(s) for s in schedules]
