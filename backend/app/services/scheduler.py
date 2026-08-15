"""Deterministic scheduling engine (Phase 5): computes planned_start/planned_end
for every task in a project from estimated_hours, the dependency graph
(FS/SS/FF/SF + lag_hours), and a working calendar (Mon-Fri,
settings.WORK_HOURS_PER_DAY per day). Pure Python -- no LLM involved
anywhere in this file, matching the standing architecture decision that the
LLM never makes scheduling/date decisions (see app/scoring/engine.py for the
same principle applied to candidate scoring).

This is a project-level schedule: every task is scheduled against a generic
Mon-Fri working calendar, not yet against any individual employee's actual
availability/leave -- constraining a task's window to when its assigned
employee is actually free is Phase 6 (ResourceCalendar) and Phase 8
(resource optimizer). Phase 5 answers "what is the earliest this project's
tasks COULD run, respecting only task effort and dependencies."

Dependency semantics (lag_hours converted to whole working days):
  FS: successor start  >= predecessor actual/planned finish + lag
  SS: successor start  >= predecessor actual/planned start  + lag
  FF: successor finish >= predecessor actual/planned finish + lag
  SF: successor finish >= predecessor actual/planned start  + lag
"actual/planned" means actual_start/actual_end are preferred over the
freshly-computed planned dates when a task has already actually started or
finished -- this is what lets Phase 12's dynamic replanning reuse this same
engine unchanged.
"""
import math
from datetime import date, timedelta

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.agent_run import AuditLog
from app.models.execution import ProjectSchedule, ProjectTask, TaskDependency
from app.models.project import Project
from app.services.dependency_graph import validate_project_dependency_graph

settings = get_settings()


class SchedulingError(Exception):
    def __init__(self, errors: list[str]):
        super().__init__("; ".join(errors))
        self.errors = errors


# --- working-calendar date arithmetic (Mon-Fri; per-employee leave is Phase 6) ---

def is_working_day(d: date) -> bool:
    return d.weekday() < 5


def next_working_day(d: date) -> date:
    while not is_working_day(d):
        d += timedelta(days=1)
    return d


def previous_working_day(d: date) -> date:
    while not is_working_day(d):
        d -= timedelta(days=1)
    return d


def working_days_later(start: date, n: int) -> date:
    """n working days forward from `start` (n=0 just snaps onto a working day)."""
    current = next_working_day(start)
    for _ in range(n):
        current = next_working_day(current + timedelta(days=1))
    return current


def working_days_earlier(end: date, n: int) -> date:
    """n working days backward from `end`."""
    current = previous_working_day(end)
    for _ in range(n):
        current = previous_working_day(current - timedelta(days=1))
    return current


def duration_in_working_days(estimated_hours: float) -> int:
    if estimated_hours is None or estimated_hours <= 0:
        return 0
    return max(1, math.ceil(estimated_hours / settings.WORK_HOURS_PER_DAY))


def task_planned_end(planned_start: date, duration_days: int) -> date:
    if duration_days <= 1:
        return next_working_day(planned_start)
    return working_days_later(planned_start, duration_days - 1)


def lag_days(lag_hours: float) -> int:
    if not lag_hours or lag_hours <= 0:
        return 0
    return math.ceil(lag_hours / settings.WORK_HOURS_PER_DAY)


def working_days_count_between(start: date, end: date) -> int:
    """Number of working-day increments to get from `start` to `end` (both
    assumed already snapped to working days). 0 if equal; negative if end <
    start. Used for slack calculation (Phase 7) -- the working-day analog of
    (end - start).days."""
    if end == start:
        return 0
    if end < start:
        return -working_days_count_between(end, start)
    count = 0
    current = start
    while current < end:
        current = next_working_day(current + timedelta(days=1))
        count += 1
    return count


# --- topological sort ---------------------------------------------------------

def topological_order(tasks: list[ProjectTask], dependencies: list[TaskDependency]) -> list[int]:
    """Kahn's algorithm. Assumes the caller already validated the graph is
    acyclic (validate_project_dependency_graph)."""
    in_degree = {t.id: 0 for t in tasks}
    successors: dict[int, list[TaskDependency]] = {t.id: [] for t in tasks}
    for dep in dependencies:
        in_degree[dep.successor_task_id] += 1
        successors[dep.predecessor_task_id].append(dep)

    queue = sorted(tid for tid, deg in in_degree.items() if deg == 0)
    order: list[int] = []
    while queue:
        node = queue.pop(0)
        order.append(node)
        newly_ready = []
        for dep in successors[node]:
            in_degree[dep.successor_task_id] -= 1
            if in_degree[dep.successor_task_id] == 0:
                newly_ready.append(dep.successor_task_id)
        queue.extend(newly_ready)
        queue.sort()
    return order


# --- forward pass: earliest-feasible schedule ----------------------------------

def compute_forward_schedule(
    project: Project, tasks: list[ProjectTask], dependencies: list[TaskDependency]
) -> dict[int, tuple[date, date]]:
    """Returns {task_id: (planned_start, planned_end)} -- the earliest
    feasible schedule respecting task durations and dependency constraints.
    Does not persist anything; callers decide what to do with the result."""
    if not project.start_date:
        raise SchedulingError([f"Project {project.id} has no start_date; set one before scheduling"])

    duration_errors = [
        f"Task '{t.task_code}' has no estimated_hours; set one before scheduling"
        for t in tasks if not t.estimated_hours or t.estimated_hours <= 0
    ]
    if duration_errors:
        raise SchedulingError(duration_errors)

    tasks_by_id = {t.id: t for t in tasks}
    predecessors_of: dict[int, list[TaskDependency]] = {t.id: [] for t in tasks}
    for dep in dependencies:
        predecessors_of[dep.successor_task_id].append(dep)

    durations = {t.id: duration_in_working_days(t.estimated_hours) for t in tasks}
    order = topological_order(tasks, dependencies)

    schedule: dict[int, tuple[date, date]] = {}
    project_anchor = next_working_day(project.start_date)

    for task_id in order:
        preds = predecessors_of[task_id]
        duration_days = durations[task_id]

        if not preds:
            planned_start = project_anchor
        else:
            candidate_starts = [project_anchor]
            for dep in preds:
                pred_task = tasks_by_id[dep.predecessor_task_id]
                computed_pred_start, computed_pred_end = schedule[dep.predecessor_task_id]
                effective_pred_start = pred_task.actual_start or computed_pred_start
                effective_pred_end = pred_task.actual_end or computed_pred_end
                lag = lag_days(dep.lag_hours)

                if dep.dependency_type == "SS":
                    candidate_starts.append(working_days_later(effective_pred_start, lag))
                elif dep.dependency_type == "FF":
                    target_finish = working_days_later(effective_pred_end, lag)
                    candidate_starts.append(working_days_earlier(target_finish, max(duration_days - 1, 0)))
                elif dep.dependency_type == "SF":
                    target_finish = working_days_later(effective_pred_start, lag)
                    candidate_starts.append(working_days_earlier(target_finish, max(duration_days - 1, 0)))
                else:  # FS (also the default for any unrecognized type)
                    candidate_starts.append(working_days_later(effective_pred_end, 1 + lag))

            planned_start = max(candidate_starts)

        planned_end = task_planned_end(planned_start, duration_days)
        schedule[task_id] = (planned_start, planned_end)

    return schedule


def generate_schedule(db: Session, project_id: int, *, persist: bool = True, triggered_by: str = "system") -> dict:
    project = db.get(Project, project_id)
    if not project:
        raise ValueError(f"Project {project_id} not found")

    graph_errors = validate_project_dependency_graph(db, project_id)
    if graph_errors:
        _log_audit(db, project_id, success=False, errors=graph_errors)
        raise SchedulingError(graph_errors)

    tasks = db.query(ProjectTask).filter(ProjectTask.project_id == project_id).all()
    if not tasks:
        raise ValueError("Project has no tasks to schedule -- generate or create a WBS first")

    dependencies = (
        db.query(TaskDependency)
        .join(ProjectTask, TaskDependency.predecessor_task_id == ProjectTask.id)
        .filter(ProjectTask.project_id == project_id)
        .all()
    )

    try:
        schedule = compute_forward_schedule(project, tasks, dependencies)
    except SchedulingError as exc:
        _log_audit(db, project_id, success=False, errors=exc.errors)
        raise

    tasks_by_id = {t.id: t for t in tasks}
    planned_end_date = max(end for _, end in schedule.values())
    snapshot = {
        tasks_by_id[task_id].task_code: {"planned_start": start.isoformat(), "planned_end": end.isoformat()}
        for task_id, (start, end) in schedule.items()
    }

    if not persist:
        _log_audit(db, project_id, success=True, errors=[], task_count=len(tasks), dry_run=True)
        return {
            "project_id": project_id,
            "task_count": len(tasks),
            "planned_end_date": planned_end_date.isoformat(),
            "persisted": False,
            "tasks": snapshot,
        }

    for task_id, (start, end) in schedule.items():
        task = tasks_by_id[task_id]
        task.planned_start = start
        task.planned_end = end
        db.add(task)

    current = (
        db.query(ProjectSchedule)
        .filter(ProjectSchedule.project_id == project_id, ProjectSchedule.is_current.is_(True))
        .all()
    )
    next_version = 1
    for row in current:
        row.is_current = False
        db.add(row)
        next_version = max(next_version, row.version + 1)

    schedule_row = ProjectSchedule(
        project_id=project_id,
        version=next_version,
        planned_end_date=planned_end_date,
        schedule_snapshot_json=snapshot,
        is_current=True,
        created_by=triggered_by,
    )
    db.add(schedule_row)
    db.commit()

    _log_audit(db, project_id, success=True, errors=[], task_count=len(tasks))

    return {
        "project_id": project_id,
        "version": next_version,
        "task_count": len(tasks),
        "planned_end_date": planned_end_date.isoformat(),
        "persisted": True,
        "tasks": snapshot,
    }


def _log_audit(db: Session, project_id: int, *, success: bool, errors: list[str], task_count: int = 0, dry_run: bool = False) -> None:
    if success:
        decision = f"Generated schedule for {task_count} task(s)" + (" (dry run, not persisted)" if dry_run else "")
        reason = "Deterministic forward-pass scheduling using task durations and the dependency graph."
    else:
        decision = "Scheduling failed validation"
        reason = "; ".join(errors)
    db.add(AuditLog(
        project_id=project_id,
        agent_name="Scheduler",
        decision=decision,
        evidence_json=errors or None,
        validation="PASS" if success else "FAIL",
        reason=reason,
    ))
    db.commit()
