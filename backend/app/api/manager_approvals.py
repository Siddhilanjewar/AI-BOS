from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.deps import get_current_user
from app.db.session import get_db
from app.models.execution import ManagerApproval
from app.models.project import Project
from app.models.user import User
from app.schemas.approval import ManagerApprovalDecisionIn, ManagerApprovalOut
from app.services.manager_approval import decide_manager_approval

router = APIRouter(prefix="/api", tags=["manager-approvals"])


def _get_project_or_404(db: Session, project_id: int) -> Project:
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(404, "Project not found")
    return project


def _get_approval_or_404(db: Session, approval_id: int) -> ManagerApproval:
    approval = db.get(ManagerApproval, approval_id)
    if not approval:
        raise HTTPException(404, "Manager approval not found")
    return approval


@router.get("/projects/{project_id}/approvals", response_model=list[ManagerApprovalOut])
def list_project_approvals(
    project_id: int,
    approval_type: str | None = None,
    status: str | None = None,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    _get_project_or_404(db, project_id)
    query = db.query(ManagerApproval).filter(ManagerApproval.project_id == project_id)
    if approval_type:
        query = query.filter(ManagerApproval.approval_type == approval_type)
    if status:
        query = query.filter(ManagerApproval.status == status)
    rows = query.order_by(ManagerApproval.created_at.desc()).all()
    return [ManagerApprovalOut.model_validate(r) for r in rows]


@router.get("/manager-approvals/{approval_id}", response_model=ManagerApprovalOut)
def get_manager_approval(approval_id: int, db: Session = Depends(get_db), _user: User = Depends(get_current_user)):
    approval = _get_approval_or_404(db, approval_id)
    return ManagerApprovalOut.model_validate(approval)


@router.post("/manager-approvals/{approval_id}/decide", response_model=ManagerApprovalOut)
def decide_approval(
    approval_id: int,
    payload: ManagerApprovalDecisionIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    _get_approval_or_404(db, approval_id)
    try:
        decide_manager_approval(
            db, approval_id,
            decision=payload.decision, decided_by=user.email,
            decision_reason=payload.decision_reason, modified_changes=payload.modified_changes,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    return ManagerApprovalOut.model_validate(db.get(ManagerApproval, approval_id))
