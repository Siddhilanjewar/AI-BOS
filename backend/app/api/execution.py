from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.deps import get_current_user
from app.db.session import get_db
from app.models.execution import ProjectTask, TaskProgressUpdate
from app.models.user import User
from app.schemas.execution import TaskProgressUpdateIn, TaskProgressUpdateOut
from app.services.execution_tracking import predict_completion, record_task_progress

router = APIRouter(prefix="/api", tags=["execution"])


def _get_task_or_404(db: Session, task_id: int) -> ProjectTask:
    task = db.get(ProjectTask, task_id)
    if not task:
        raise HTTPException(404, "Task not found")
    return task


@router.patch("/tasks/{task_id}/progress")
def update_task_progress(
    task_id: int,
    payload: TaskProgressUpdateIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    _get_task_or_404(db, task_id)
    try:
        return record_task_progress(
            db, task_id,
            progress_percentage=payload.progress_percentage,
            actual_start=payload.actual_start,
            actual_end=payload.actual_end,
            remaining_hours=payload.remaining_hours,
            status=payload.status,
            comment=payload.comment,
            reported_by=payload.reported_by,
            changed_by=user.email,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@router.get("/tasks/{task_id}/progress-history", response_model=list[TaskProgressUpdateOut])
def get_task_progress_history(task_id: int, db: Session = Depends(get_db), _user: User = Depends(get_current_user)):
    _get_task_or_404(db, task_id)
    rows = (
        db.query(TaskProgressUpdate)
        .filter(TaskProgressUpdate.task_id == task_id)
        .order_by(TaskProgressUpdate.created_at.asc())
        .all()
    )
    return [TaskProgressUpdateOut.model_validate(r) for r in rows]


@router.get("/tasks/{task_id}/predicted-completion")
def get_task_predicted_completion(task_id: int, db: Session = Depends(get_db), _user: User = Depends(get_current_user)):
    task = _get_task_or_404(db, task_id)
    return predict_completion(db, task)
