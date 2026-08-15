from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.deps import get_current_user
from app.db.session import get_db
from app.models.employee import Employee
from app.models.execution import ProjectTask
from app.models.project import Project
from app.models.user import User
from app.services.resource_optimizer import (
    evaluate_task_candidates,
    optimize_project_assignments,
    summarize_no_eligible_resource,
)

router = APIRouter(prefix="/api", tags=["resource-optimizer"])


def _get_project_or_404(db: Session, project_id: int) -> Project:
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(404, "Project not found")
    return project


def _get_task_or_404(db: Session, task_id: int) -> ProjectTask:
    task = db.get(ProjectTask, task_id)
    if not task:
        raise HTTPException(404, "Task not found")
    return task


@router.get("/tasks/{task_id}/candidates")
def get_task_candidates(task_id: int, db: Session = Depends(get_db), _user: User = Depends(get_current_user)):
    task = _get_task_or_404(db, task_id)
    if not task.planned_start or not task.planned_end:
        raise HTTPException(400, "Task has no planned schedule -- generate a schedule first")

    employees = db.query(Employee).filter(Employee.employment_status == "ACTIVE").all()
    employee_names = {e.id: e.name for e in employees}
    evaluation = evaluate_task_candidates(db, task, employees)

    ranked_out = [
        {
            "employee_id": r.employee_id,
            "employee_name": employee_names.get(r.employee_id, ""),
            "final_score": r.final_score,
            "rank": r.rank,
            "tie_break_reason": r.tie_break_reason,
            "breakdown": evaluation["scored_by_id"][r.employee_id].breakdown,
        }
        for r in evaluation["ranked"]
    ]
    ineligible_out = [
        {**c, "employee_name": employee_names.get(c["employee_id"], "")}
        for c in evaluation["ineligible"]
    ]

    result = {
        "task_id": task.id,
        "task_code": task.task_code,
        "ranked": ranked_out,
        "ineligible": ineligible_out,
        "no_eligible_resource": evaluation["no_eligible_resource"],
    }
    if evaluation["no_eligible_resource"]:
        result["summary"] = summarize_no_eligible_resource(evaluation["ineligible"])
    return result


@router.post("/projects/{project_id}/optimize-assignments")
def optimize_assignments(
    project_id: int,
    persist: bool = True,
    task_ids: str | None = None,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    _get_project_or_404(db, project_id)
    parsed_task_ids = None
    if task_ids:
        try:
            parsed_task_ids = [int(t.strip()) for t in task_ids.split(",") if t.strip()]
        except ValueError:
            raise HTTPException(400, "task_ids must be a comma-separated list of integers")

    try:
        return optimize_project_assignments(db, project_id, persist=persist, task_ids=parsed_task_ids)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
