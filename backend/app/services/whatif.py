"""What-if simulation (Phase 14): runs the scheduler + critical path engines
(Phase 5/7's pure functions, unchanged) against a HYPOTHETICAL overlay of the
project's tasks/dependencies -- duration changes, added/removed
dependencies, excluded tasks, or a different project start date -- without
ever touching the database. Diffs the hypothetical result against the
project's current, persisted ProjectSchedule so the caller sees exactly what
would move if the change were made for real.

The core trick that makes this safe: compute_forward_schedule() and
compute_critical_path() (app/services/scheduler.py, app/services/
critical_path.py) are ALREADY pure functions over plain lists of ProjectTask/
TaskDependency objects -- Phase 5/7's own tests construct ad-hoc, never-
persisted instances of these exact classes and pass them straight in (see
"pure, in-memory objects" sections of test_scheduler.py/test_critical_path.py).
This service does the same: it reads the project's REAL tasks/dependencies,
builds TRANSIENT clones (never added to the Session) with the hypothetical
overrides applied, and hands those clones to the same pure functions Phase 5/
7 already use for the real schedule. There is no persist=True path in this
file at all, unlike every other *_generate()-style service.

Cloning matters for a subtler reason than "don't accidentally save it": the
live ProjectTask objects returned by a normal db.query() are tracked by
SQLAlchemy's identity map. Mutating one of those directly (e.g. to bump
estimated_hours for a "what if this took longer" scenario) would mark it
dirty, and the Session's autoflush would silently write that hypothetical
value to the database on the next query -- the exact same class of bug
caught in Phase 12 (see replanning.py's _snapshot_tasks docstring), just
approached from "never touch the tracked object at all" rather than
"snapshot its values before mutating it".

Reuses rather than re-derives:
  - Phase 5 (scheduler.py): compute_forward_schedule(), SchedulingError.
  - Phase 7 (critical_path.py): compute_critical_path().
  - Phase 4 (dependency_utils.py): detect_cycle() -- the hypothetical graph
    needs the same cycle guard the real one gets before scheduling.
  - Phase 12 (replanning.py): diff_schedule_impacts() is reused UNCHANGED for the
    diffing half. Its "before" snapshot is read straight from the project's
    current ProjectSchedule.schedule_snapshot_json/critical_path_json
    instead of re-querying ProjectTask -- simpler than Phase 12's own
    _snapshot_tasks() because here the "before" state is truly static (nothing
    in this file ever mutates the database), so there's no live-object
    aliasing risk on the "before" side to guard against in the first place.

Scope: schedule + critical path only, matching the phase's own status-doc
note ("Phase 12's diff machinery is directly reusable for it") -- NOT the
resource optimizer. Simulating optimizer/RACI output against a hypothetical,
unpersisted schedule would also require simulating ResourceCalendar/
TaskAssignment state without persisting, a materially bigger scope; left as
a known extension, not attempted here. Adding a brand-new task to the
simulation is also out of scope -- every scenario here reshapes the EXISTING
task set (duration, dependencies, exclusion, start date), never grows it.

No LLM anywhere in this file.
"""
import datetime as dt

from sqlalchemy.orm import Session

from app.models.execution import ProjectSchedule, ProjectTask, TaskDependency
from app.models.project import Project
from app.services.critical_path import compute_critical_path
from app.services.dependency_utils import detect_cycle
from app.services.replanning import diff_schedule_impacts
from app.services.scheduler import SchedulingError, compute_forward_schedule

_VALID_DEPENDENCY_TYPES = {"FS", "SS", "FF", "SF"}


def _clone_task(t: ProjectTask, estimated_hours_override: float | None) -> ProjectTask:
    return ProjectTask(
        id=t.id, project_id=t.project_id, task_code=t.task_code, name=t.name,
        estimated_hours=estimated_hours_override if estimated_hours_override is not None else t.estimated_hours,
        actual_start=t.actual_start, actual_end=t.actual_end,
    )


def _clone_dependency(d: TaskDependency) -> TaskDependency:
    return TaskDependency(
        id=d.id, predecessor_task_id=d.predecessor_task_id, successor_task_id=d.successor_task_id,
        dependency_type=d.dependency_type, lag_hours=d.lag_hours,
    )


def _before_snapshot_from_schedule(
    real_tasks: list[ProjectTask], schedule: ProjectSchedule,
) -> dict[str, dict]:
    critical_codes = set(schedule.critical_path_json or [])
    snapshot = schedule.schedule_snapshot_json or {}
    return {
        t.task_code: {
            "task_id": t.id,
            "planned_start": dt.date.fromisoformat(snapshot[t.task_code]["planned_start"]) if t.task_code in snapshot else None,
            "planned_end": dt.date.fromisoformat(snapshot[t.task_code]["planned_end"]) if t.task_code in snapshot else None,
            "is_critical": t.task_code in critical_codes,
        }
        for t in real_tasks
    }


def simulate_what_if(
    db: Session, project_id: int, *,
    task_hour_overrides: dict[str, float] | None = None,
    exclude_task_codes: list[str] | None = None,
    add_dependencies: list[dict] | None = None,
    remove_dependency_ids: list[int] | None = None,
    project_start_date_override: dt.date | None = None,
) -> dict:
    project = db.get(Project, project_id)
    if not project:
        raise ValueError(f"Project {project_id} not found")

    current_schedule = (
        db.query(ProjectSchedule)
        .filter(ProjectSchedule.project_id == project_id, ProjectSchedule.is_current.is_(True))
        .first()
    )
    if not current_schedule:
        raise ValueError("Project has no generated schedule yet -- run schedule/generate before a what-if simulation")

    real_tasks = db.query(ProjectTask).filter(ProjectTask.project_id == project_id).all()
    real_deps = (
        db.query(TaskDependency)
        .join(ProjectTask, TaskDependency.predecessor_task_id == ProjectTask.id)
        .filter(ProjectTask.project_id == project_id)
        .all()
    )
    tasks_by_code = {t.task_code: t for t in real_tasks}
    real_dep_ids = {d.id for d in real_deps}

    hour_overrides = task_hour_overrides or {}
    exclude = set(exclude_task_codes or [])
    remove_ids = set(remove_dependency_ids or [])

    unknown = (set(hour_overrides) | exclude) - set(tasks_by_code)
    if unknown:
        raise ValueError(f"Unknown task_code(s): {sorted(unknown)}")
    unknown_dep_ids = remove_ids - real_dep_ids
    if unknown_dep_ids:
        raise ValueError(f"Unknown dependency id(s) in remove_dependency_ids: {sorted(unknown_dep_ids)}")

    hypothetical_tasks = [
        _clone_task(t, hour_overrides.get(t.task_code)) for t in real_tasks if t.task_code not in exclude
    ]
    if not hypothetical_tasks:
        raise ValueError("exclude_task_codes would remove every task from the simulation")
    hypothetical_task_ids = {t.id for t in hypothetical_tasks}

    hypothetical_deps = [
        _clone_dependency(d) for d in real_deps
        if d.id not in remove_ids
        and d.predecessor_task_id in hypothetical_task_ids
        and d.successor_task_id in hypothetical_task_ids
    ]

    added_dependencies_echo = []
    for spec in (add_dependencies or []):
        pred = tasks_by_code.get(spec.get("predecessor_task_code"))
        succ = tasks_by_code.get(spec.get("successor_task_code"))
        if not pred or not succ:
            raise ValueError(f"Unknown task_code in add_dependencies: {spec}")
        dependency_type = spec.get("dependency_type", "FS")
        if dependency_type not in _VALID_DEPENDENCY_TYPES:
            raise ValueError(f"dependency_type must be one of {sorted(_VALID_DEPENDENCY_TYPES)}")
        if pred.id not in hypothetical_task_ids or succ.id not in hypothetical_task_ids:
            continue  # references a task excluded from this simulation -- dropped, same as any edge touching it
        hypothetical_deps.append(TaskDependency(
            predecessor_task_id=pred.id, successor_task_id=succ.id,
            dependency_type=dependency_type, lag_hours=spec.get("lag_hours", 0.0),
        ))
        added_dependencies_echo.append({
            "predecessor_task_code": pred.task_code, "successor_task_code": succ.task_code,
            "dependency_type": dependency_type, "lag_hours": spec.get("lag_hours", 0.0),
        })

    cycle = detect_cycle([(d.predecessor_task_id, d.successor_task_id) for d in hypothetical_deps])
    if cycle:
        raise SchedulingError([f"Dependency cycle detected: {' -> '.join(str(c) for c in cycle)}"])

    hypothetical_project = Project(
        id=project.id, start_date=project_start_date_override or project.start_date,
    )

    schedule = compute_forward_schedule(hypothetical_project, hypothetical_tasks, hypothetical_deps)
    cpm = compute_critical_path(hypothetical_project, hypothetical_tasks, hypothetical_deps)

    code_by_id = {t.id: t.task_code for t in hypothetical_tasks}
    schedule_tasks = {
        code_by_id[tid]: {"planned_start": start.isoformat(), "planned_end": end.isoformat()}
        for tid, (start, end) in schedule.items()
    }
    cp_tasks = {
        code_by_id[tid]: {"is_critical": r["is_critical"], "slack_hours": r["slack_hours"]}
        for tid, r in cpm.items()
    }

    before_snapshot = _before_snapshot_from_schedule(real_tasks, current_schedule)
    impacts = diff_schedule_impacts(before_snapshot, schedule_tasks, cp_tasks)

    hypothetical_end_date = max(end for _, end in schedule.values())
    hypothetical_critical_path = sorted(code for code, r in cp_tasks.items() if r["is_critical"])

    return {
        "project_id": project_id,
        "scenario": {
            "task_hour_overrides": hour_overrides,
            "exclude_task_codes": sorted(exclude),
            "add_dependencies": added_dependencies_echo,
            "remove_dependency_ids": sorted(remove_ids),
            "project_start_date_override": project_start_date_override.isoformat() if project_start_date_override else None,
        },
        "current_planned_end_date": current_schedule.planned_end_date.isoformat() if current_schedule.planned_end_date else None,
        "hypothetical_planned_end_date": hypothetical_end_date.isoformat(),
        "current_critical_path": sorted(current_schedule.critical_path_json or []),
        "hypothetical_critical_path": hypothetical_critical_path,
        "impacts": impacts,
        "schedule_version_compared": current_schedule.version,
    }
