from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.deps import get_current_user
from app.db.session import get_db
from app.models.execution import ProjectRisk
from app.models.project import Project
from app.models.user import User
from app.schemas.risk import ProjectRiskOut
from app.services.risk_detection import detect_project_risks

router = APIRouter(prefix="/api", tags=["risk"])


def _get_project_or_404(db: Session, project_id: int) -> Project:
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(404, "Project not found")
    return project


@router.post("/projects/{project_id}/risks/detect")
def detect_project_risks_endpoint(
    project_id: int,
    persist: bool = True,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    _get_project_or_404(db, project_id)
    try:
        return detect_project_risks(db, project_id, persist=persist)
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@router.get("/projects/{project_id}/risks", response_model=list[ProjectRiskOut])
def list_project_risks(
    project_id: int,
    status: str | None = None,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    _get_project_or_404(db, project_id)
    query = db.query(ProjectRisk).filter(ProjectRisk.project_id == project_id)
    if status:
        query = query.filter(ProjectRisk.status == status)
    rows = query.order_by(ProjectRisk.created_at.desc()).all()
    return [ProjectRiskOut.model_validate(r) for r in rows]


@router.get("/projects/{project_id}/health")
def get_project_health(project_id: int, db: Session = Depends(get_db), _user: User = Depends(get_current_user)):
    _get_project_or_404(db, project_id)
    try:
        result = detect_project_risks(db, project_id, persist=False)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    return result["health"]
