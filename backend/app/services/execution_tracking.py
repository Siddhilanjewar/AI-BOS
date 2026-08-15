"""Execution/progress tracking (Phase 10): the PATCH-progress flow the spec
describes -- record progress_percentage/actual_start/actual_end/remaining_hours/
status/comment on a task, compare against the schedule-derived expected
progress, and produce a deterministic (no ML) predicted-completion estimate.
Pure Python -- no LLM anywhere in this file, consistent with every prior
scheduling/optimization phase ("keep this explainable... do not introduce ML
prediction unless sufficient historical data exists").

Reuses rather than re-derives:
  - app/services/scheduler.py's working-day arithmetic (task_planned_end,
    working_days_count_between, previous_working_day) so "expected progress"
    and "predicted completion" agree with how the schedule itself was built.
  - app/services/raci_engine.py::current_primary_assignment for the
    predicted-completion capacity estimate (the assignee's own weekly hours,
    not just the generic project-level WORK_HOURS_PER_DAY).
  - app/services/task_status.py::record_status_change for TaskStatusHistory,
    shared with the plain PATCH /api/tasks/{id} endpoint (app/api/tasks.py)
    so both paths log status transitions identically.

Dynamic rescheduling (recalculating downstream tasks when one finishes
early/late) is deliberately NOT done here -- that is Phase 12. This phase
only records what actually happened and flags risk; Phase 5's scheduler
already prefers actual_start/actual_end over computed dates specifically so
Phase 12 can reuse it unchanged.
"""
import math
from datetime import date

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.employee import Employee
from app.models.execution import ProjectEvent, ProjectMilestone, ProjectTask, TaskProgressUpdate
from app.services.raci_engine import current_primary_assignment
from app.services.scheduler import previous_working_day, task_planned_end, working_days_count_between
from app.services.task_status import record_status_change

settings = get_settings()


def compute_expected_progress(task: ProjectTask, as_of: date | None = None) -> float:
    """% of the task's planned duration elapsed as of a given date (working
    days only, matching how the scheduler counted the duration in the first
    place). 0 before the task starts, 100 once its planned_end has passed."""
    as_of = as_of or date.today()
    if not task.planned_start or not task.planned_end:
        return 0.0
    if as_of < task.planned_start:
        return 0.0
    if as_of >= task.planned_end:
        return 100.0

    total_days = working_days_count_between(task.planned_start, task.planned_end) + 1
    effective_as_of = max(previous_working_day(as_of), task.planned_start)
    elapsed_days = working_days_count_between(task.planned_start, effective_as_of) + 1
    return round(min(100.0, max(0.0, 100.0 * elapsed_days / total_days)), 2)


def predict_completion(db: Session, task: ProjectTask, *, as_of: date | None = None) -> dict:
    """Deterministic delay prediction: remaining_hours / assignee's daily
    capacity -> remaining working days -> predicted completion date,
    compared against the task's deadline (or planned_end if no explicit
    deadline is set)."""
    as_of = as_of or date.today()
    progress = task.progress_percentage or 0.0
    remaining_hours = task.remaining_hours
    if remaining_hours is None:
        remaining_hours = max((task.estimated_hours or 0.0) * (1 - progress / 100.0), 0.0)

    deadline = task.deadline or task.planned_end

    if remaining_hours <= 0:
        return {
            "remaining_hours": 0.0, "daily_capacity": None, "remaining_working_days": 0,
            "predicted_completion_date": as_of.isoformat(),
            "deadline": deadline.isoformat() if deadline else None,
            "at_risk": False,
        }

    primary = current_primary_assignment(db, task.id)
    employee = db.get(Employee, primary.employee_id) if primary else None
    daily_capacity = (
        employee.available_hours_per_week / (settings.WORKING_DAYS_PER_WEEK or 5)
        if employee else settings.WORK_HOURS_PER_DAY
    )

    remaining_days = max(1, math.ceil(remaining_hours / daily_capacity)) if daily_capacity > 0 else None
    predicted_date = task_planned_end(as_of, remaining_days) if remaining_days else None
    at_risk = bool(predicted_date and deadline and predicted_date > deadline)

    return {
        "remaining_hours": round(remaining_hours, 2),
        "daily_capacity": round(daily_capacity, 2) if daily_capacity else None,
        "remaining_working_days": remaining_days,
        "predicted_completion_date": predicted_date.isoformat() if predicted_date else None,
        "deadline": deadline.isoformat() if deadline else None,
        "at_risk": at_risk,
    }


def rollup_milestone_progress(db: Session, milestone: ProjectMilestone) -> None:
    """Hours-weighted average of the milestone's tasks' progress, and a
    status derived the same deterministic way a single task's is."""
    tasks = milestone.tasks
    if not tasks:
        return

    total_weight = sum((t.estimated_hours or 0.0) for t in tasks) or float(len(tasks))
    weighted = sum((t.progress_percentage or 0.0) * ((t.estimated_hours or 0.0) or 1.0) for t in tasks)
    new_progress = round(min(100.0, weighted / total_weight), 2)

    old_status = milestone.status
    today = date.today()
    all_completed = all(t.status == "COMPLETED" for t in tasks)
    any_at_risk = any(t.status in ("AT_RISK", "DELAYED", "BLOCKED") for t in tasks)

    if all_completed:
        new_status = "COMPLETED"
    elif milestone.planned_end and today > milestone.planned_end:
        new_status = "DELAYED"
    elif any_at_risk:
        new_status = "AT_RISK"
    elif new_progress > 0:
        new_status = "IN_PROGRESS"
    else:
        new_status = old_status or "PLANNED"

    milestone.progress_percentage = new_progress
    milestone.status = new_status

    if new_status == "COMPLETED" and old_status != "COMPLETED":
        actual_ends = [t.actual_end for t in tasks if t.actual_end]
        milestone.actual_end = max(actual_ends) if actual_ends else today
        actual_starts = [t.actual_start for t in tasks if t.actual_start]
        if not milestone.actual_start and actual_starts:
            milestone.actual_start = min(actual_starts)

    db.add(milestone)

    if new_status != old_status and new_status in ("COMPLETED", "DELAYED"):
        db.add(ProjectEvent(
            project_id=milestone.project_id, milestone_id=milestone.id,
            event_type="MILESTONE_COMPLETED" if new_status == "COMPLETED" else "MILESTONE_DELAYED",
            payload_json={"progress_percentage": new_progress},
        ))


def record_task_progress(
    db: Session, task_id: int, *,
    progress_percentage: float | None = None,
    actual_start: date | None = None,
    actual_end: date | None = None,
    remaining_hours: float | None = None,
    status: str | None = None,
    comment: str = "",
    reported_by: str | None = None,
    changed_by: str = "system",
    as_of: date | None = None,
) -> dict:
    task = db.get(ProjectTask, task_id)
    if not task:
        raise ValueError(f"Task {task_id} not found")

    today = as_of or date.today()
    expected = compute_expected_progress(task, today)
    old_status = task.status

    if progress_percentage is not None:
        task.progress_percentage = max(0.0, min(100.0, progress_percentage))
    if actual_start is not None:
        task.actual_start = actual_start
    elif task.actual_start is None and (task.progress_percentage or 0) > 0:
        task.actual_start = today  # first sign of real progress -> task actually started
    if actual_end is not None:
        task.actual_end = actual_end
    if remaining_hours is not None:
        task.remaining_hours = max(0.0, remaining_hours)

    variance = round((task.progress_percentage or 0.0) - expected, 2)
    is_complete = task.actual_end is not None or (task.progress_percentage or 0) >= 100.0

    if status is not None:
        new_status = status
    elif is_complete:
        new_status = "COMPLETED"
    elif task.planned_end and today > task.planned_end:
        new_status = "DELAYED"
    elif variance <= settings.PROGRESS_AT_RISK_VARIANCE_THRESHOLD:
        new_status = "AT_RISK"
    elif (task.progress_percentage or 0) > 0 or task.actual_start:
        new_status = "IN_PROGRESS"
    else:
        new_status = old_status

    if is_complete:
        if not task.actual_end:
            task.actual_end = today
        task.progress_percentage = 100.0
        task.remaining_hours = 0.0

    record_status_change(
        db, task, new_status, changed_by=changed_by,
        reason=comment or f"Progress update: {variance:+.1f}pp vs expected {expected}%",
    )

    events: list[str] = []
    if new_status != old_status:
        if new_status == "IN_PROGRESS" and old_status in ("NOT_STARTED", "READY"):
            events.append("TASK_STARTED")
        elif new_status == "COMPLETED":
            events.append(
                "TASK_COMPLETED_EARLY"
                if (task.planned_end and task.actual_end and task.actual_end < task.planned_end)
                else "TASK_COMPLETED"
            )
        elif new_status == "DELAYED":
            events.append("TASK_DELAYED")
        elif new_status == "BLOCKED":
            events.append("TASK_BLOCKED")

    for event_type in events:
        db.add(ProjectEvent(
            project_id=task.project_id, task_id=task.id, milestone_id=task.milestone_id,
            event_type=event_type,
            payload_json={"progress_percentage": task.progress_percentage, "variance": variance},
        ))

    db.add(TaskProgressUpdate(
        task_id=task.id, reported_by=reported_by, progress_percentage=task.progress_percentage or 0.0,
        actual_start=task.actual_start, actual_end=task.actual_end, remaining_hours=task.remaining_hours,
        status=new_status, comment=comment, expected_progress_percentage=expected, variance=variance,
    ))
    db.add(task)

    if task.milestone_id:
        milestone = db.get(ProjectMilestone, task.milestone_id)
        if milestone:
            rollup_milestone_progress(db, milestone)

    db.commit()
    db.refresh(task)

    prediction = predict_completion(db, task, as_of=today)

    return {
        "task_id": task.id, "task_code": task.task_code, "status": task.status,
        "progress_percentage": task.progress_percentage, "expected_progress_percentage": expected,
        "variance": variance, "events": events, "prediction": prediction,
    }
