from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.deps import get_current_user
from app.db.session import get_db
from app.models.execution import ManagerApproval
from app.models.project import Project
from app.models.user import User
from app.schemas.approval import ManagerApprovalOut
from app.services.replanning import replan_project
from app.services.scheduler import SchedulingError

router = APIRouter(prefix="/api", tags=["replanning"])


def _get_project_or_404(db: Session, project_id: int) -> Project:
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(404, "Project not found")
    return project


@router.post("/projects/{project_id}/replan")
def replan_project_endpoint(
    project_id: int,
    persist: bool = True,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    _get_project_or_404(db, project_id)
    try:
        return replan_project(db, project_id, persist=persist, triggered_by=user.email)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    except SchedulingError as exc:
        raise HTTPException(422, {"message": "Replanning failed schedule validation", "errors": exc.errors})


@router.get("/projects/{project_id}/reallocation-recommendations", response_model=list[ManagerApprovalOut])
def list_reallocation_recommendations(
    project_id: int,
    status: str | None = None,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    _get_project_or_404(db, project_id)
    query = db.query(ManagerApproval).filter(
        ManagerApproval.project_id == project_id,
        ManagerApproval.approval_type == "REALLOCATION_APPROVAL",
    )
    if status:
        query = query.filter(ManagerApproval.status == status)
    rows = query.order_by(ManagerApproval.created_at.desc()).all()
    return [ManagerApprovalOut.model_validate(r) for r in rows]
