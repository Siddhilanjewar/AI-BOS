"""Resource calendar service (Phase 6): computes and persists per-employee,
per-day capacity (available/leave/allocated/remaining hours) into the
ResourceCalendar model created in Phase 1. This is what lets later phases
check REAL task-window availability (Phase 8's resource optimizer) instead
of only a project-level or weekly-aggregate check -- "Resource availability
must be task-window based."

Capacity sources, all deterministic Python -- no LLM involved:
  available_hours -- Employee.available_hours_per_week / WORKING_DAYS_PER_WEEK,
                      0 on non-working days (reuses app.services.scheduler.is_working_day
                      so the calendar and the scheduler agree on what a "working day" is)
  leave_hours      -- the full day's available_hours on any date covered by an
                      EmployeeAvailability row (HOLIDAY or LEAVE)
  allocated_hours  -- sum, across all CONFIRMED TaskAssignment rows for this
                      employee, of that task's effective hours (allocated_hours
                      if manager-set, else the task's estimated_hours) spread
                      evenly across the task's own working days within its
                      planned_start/planned_end window. Mirrors the existing
                      workload agent's convention of only counting CONFIRMED
                      assignments as real committed capacity (app/agents/workload.py).
  remaining_hours  -- available - leave - allocated (not clamped -- a negative
                      value is itself a meaningful overallocation signal for
                      later risk detection, Phase 11).
"""
from datetime import date, timedelta

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.employee import Employee, EmployeeAvailability
from app.models.execution import ProjectTask, ResourceCalendar, TaskAssignment
from app.services.scheduler import is_working_day

settings = get_settings()


def _date_range(date_from: date, date_to: date):
    d = date_from
    while d <= date_to:
        yield d
        d += timedelta(days=1)


def _daily_available_hours(employee: Employee, day: date) -> float:
    if not is_working_day(day):
        return 0.0
    working_days_per_week = settings.WORKING_DAYS_PER_WEEK or 5
    return employee.available_hours_per_week / working_days_per_week


def _is_on_leave(leave_ranges: list[EmployeeAvailability], day: date) -> bool:
    return any(r.date_from <= day <= r.date_to for r in leave_ranges)


def compute_daily_capacity(
    db: Session, employee_id: str, date_from: date, date_to: date,
    *, extra_allocated_by_date: dict[date, float] | None = None,
) -> dict[date, dict]:
    """Pure computation (no writes): returns {date: {available_hours, leave_hours,
    allocated_hours, remaining_hours}} for one employee across a date range.

    `extra_allocated_by_date` lets a caller factor in hours not yet committed
    to the database -- used by Phase 8's resource optimizer, which runs a
    what-if greedy pass across many tasks in one go and needs each task's
    availability check to see the *other* tentative picks already made
    earlier in that same pass, without writing anything until the whole
    batch is decided."""
    employee = db.get(Employee, employee_id)
    if not employee:
        raise ValueError(f"Employee {employee_id} not found")

    leave_ranges = db.query(EmployeeAvailability).filter(EmployeeAvailability.employee_id == employee_id).all()

    assignments = (
        db.query(TaskAssignment, ProjectTask)
        .join(ProjectTask, TaskAssignment.task_id == ProjectTask.id)
        .filter(
            TaskAssignment.employee_id == employee_id,
            TaskAssignment.status == "CONFIRMED",
            ProjectTask.planned_start.isnot(None),
            ProjectTask.planned_end.isnot(None),
        )
        .all()
    )

    daily_allocated: dict[date, float] = {}
    for assignment, task in assignments:
        working_days = [d for d in _date_range(task.planned_start, task.planned_end) if is_working_day(d)]
        if not working_days:
            continue
        effective_hours = assignment.allocated_hours if assignment.allocated_hours and assignment.allocated_hours > 0 else task.estimated_hours
        if not effective_hours or effective_hours <= 0:
            continue
        share = effective_hours / len(working_days)
        for d in working_days:
            if date_from <= d <= date_to:
                daily_allocated[d] = daily_allocated.get(d, 0.0) + share

    extra_allocated_by_date = extra_allocated_by_date or {}

    result: dict[date, dict] = {}
    for d in _date_range(date_from, date_to):
        available = _daily_available_hours(employee, d)
        leave = available if _is_on_leave(leave_ranges, d) else 0.0
        allocated = daily_allocated.get(d, 0.0) + extra_allocated_by_date.get(d, 0.0)
        result[d] = {
            "available_hours": available,
            "leave_hours": leave,
            "allocated_hours": allocated,
            "remaining_hours": available - leave - allocated,
        }
    return result


def rebuild_resource_calendar(db: Session, employee_id: str, date_from: date, date_to: date) -> int:
    """Recomputes and persists ResourceCalendar rows for one employee across
    [date_from, date_to]. Existing rows in that range are updated in place
    (not delete+recreate, which fights SQLAlchemy's identity map when
    autoincrement ids get reused) so this is safe to call repeatedly as
    assignments/leave change."""
    capacity = compute_daily_capacity(db, employee_id, date_from, date_to)

    existing_rows = {
        row.date: row
        for row in db.query(ResourceCalendar).filter(
            ResourceCalendar.employee_id == employee_id,
            ResourceCalendar.date >= date_from,
            ResourceCalendar.date <= date_to,
        ).all()
    }

    for d, values in capacity.items():
        row = existing_rows.get(d) or ResourceCalendar(employee_id=employee_id, date=d)
        row.available_hours = values["available_hours"]
        row.leave_hours = values["leave_hours"]
        row.allocated_hours = values["allocated_hours"]
        row.remaining_hours = values["remaining_hours"]
        db.add(row)

    db.commit()
    return len(capacity)


def check_employee_availability_for_task(
    db: Session, employee_id: str, task_id: int, *, extra_allocated_by_date: dict[date, float] | None = None,
) -> dict:
    """Task-window-based availability check (NOT project-level): for every
    working day in the task's own [planned_start, planned_end], is there
    enough remaining capacity for this task's per-day share of effort?
    Always recomputes fresh from source data -- callers don't need to have
    called rebuild_resource_calendar first, so future automated callers
    (Phase 8's resource optimizer) get a self-sufficient, always-current answer.

    See compute_daily_capacity for what extra_allocated_by_date is for."""
    if not db.get(Employee, employee_id):
        raise ValueError(f"Employee {employee_id} not found")

    task = db.get(ProjectTask, task_id)
    if not task:
        raise ValueError(f"Task {task_id} not found")
    if not task.planned_start or not task.planned_end:
        raise ValueError("Task has no planned_start/planned_end -- generate a schedule first")

    working_days = [d for d in _date_range(task.planned_start, task.planned_end) if is_working_day(d)]
    if not working_days:
        raise ValueError("Task's window contains no working days")

    required_daily_hours = (task.estimated_hours or 0.0) / len(working_days)
    capacity = compute_daily_capacity(
        db, employee_id, task.planned_start, task.planned_end, extra_allocated_by_date=extra_allocated_by_date
    )

    days = []
    insufficient_days = []
    for d in working_days:
        day_capacity = capacity[d]
        sufficient = day_capacity["remaining_hours"] >= required_daily_hours
        days.append({"date": d.isoformat(), **day_capacity, "required_hours": required_daily_hours, "sufficient": sufficient})
        if not sufficient:
            insufficient_days.append(d.isoformat())

    return {
        "employee_id": employee_id,
        "task_id": task_id,
        "required_daily_hours": required_daily_hours,
        "available": len(insufficient_days) == 0,
        "insufficient_days": insufficient_days,
        "days": days,
    }
