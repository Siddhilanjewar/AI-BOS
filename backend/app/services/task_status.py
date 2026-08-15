"""Shared task-status-transition helper, extracted from app/api/tasks.py so
the plain PATCH /api/tasks/{id} endpoint and Phase 10's progress-tracking
service (app/services/execution_tracking.py) log TaskStatusHistory rows
identically instead of duplicating the same four lines in two places."""
from sqlalchemy.orm import Session

from app.models.execution import ProjectTask, TaskStatusHistory


def record_status_change(db: Session, task: ProjectTask, new_status: str, changed_by: str, reason: str = "") -> None:
    if new_status == task.status:
        return
    db.add(TaskStatusHistory(task_id=task.id, old_status=task.status, new_status=new_status, changed_by=changed_by, reason=reason))
    task.status = new_status
