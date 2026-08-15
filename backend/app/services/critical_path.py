"""Critical Path Method (Phase 7): extends Phase 5's forward pass with a
backward pass to compute Late Start/Late Finish and slack per task, marking
the zero-slack chain as critical. Pure Python, no LLM.

Reuses compute_forward_schedule (app/services/scheduler.py) for Early
Start/Early Finish rather than recomputing them separately, so the "early"
dates here are always identical to what Phase 5 persists as
planned_start/planned_end -- no duplicate date math, no risk of drift.

Backward-pass formulas are the algebraic inverse of the forward-pass ones
(app/services/scheduler.py::compute_forward_schedule), substituting each
successor's Late Start/Late Finish where the forward pass used the
predecessor's Early Start/Early Finish:

  FS: T.LF <= S.LS - (1 + lag)   -> candidate_LF = working_days_earlier(S.LS, 1+lag)
  SS: T.LS <= S.LS - lag         -> candidate_LS, converted to LF via T's own duration
  FF: T.LF <= S.LF - lag         -> candidate_LF = working_days_earlier(S.LF, lag)
  SF: T.LS <= S.LF - lag         -> candidate_LS, converted to LF via T's own duration

A task is critical when slack_hours <= 0 (per spec) -- in a normal feasible
schedule at least one chain has exactly zero slack; negative slack would
only occur from inconsistent input, which is itself a useful signal to
surface rather than clamp away.
"""
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.execution import ProjectSchedule, ProjectTask, TaskDependency
from app.models.project import Project
from app.services.dependency_graph import validate_project_dependency_graph
from app.services.scheduler import (
    SchedulingError,
    compute_forward_schedule,
    duration_in_working_days,
    lag_days,
    topological_order,
    working_days_count_between,
    working_days_earlier,
    working_days_later,
)

settings = get_settings()


def compute_critical_path(
    project: Project, tasks: list[ProjectTask], dependencies: list[TaskDependency]
) -> dict[int, dict]:
    """Returns {task_id: {early_start, early_finish, late_start, late_finish,
    slack_hours, is_critical}}. Does not persist anything."""
    early = compute_forward_schedule(project, tasks, dependencies)  # {task_id: (ES, EF)}

    tasks_by_id = {t.id: t for t in tasks}
    successors_of: dict[int, list[TaskDependency]] = {t.id: [] for t in tasks}
    for dep in dependencies:
        successors_of[dep.predecessor_task_id].append(dep)

    durations = {t.id: duration_in_working_days(t.estimated_hours) for t in tasks}
    order = topological_order(tasks, dependencies)
    project_finish = max(ef for _, ef in early.values())

    late: dict[int, tuple] = {}
    for task_id in reversed(order):
        succs = successors_of[task_id]
        duration_days = durations[task_id]

        if not succs:
            late_finish = project_finish
        else:
            candidates = []
            for dep in succs:
                succ_ls, succ_lf = late[dep.successor_task_id]
                lag = lag_days(dep.lag_hours)

                if dep.dependency_type == "SS":
                    candidate_ls = working_days_earlier(succ_ls, lag)
                    candidates.append(working_days_later(candidate_ls, max(duration_days - 1, 0)))
                elif dep.dependency_type == "FF":
                    candidates.append(working_days_earlier(succ_lf, lag))
                elif dep.dependency_type == "SF":
                    candidate_ls = working_days_earlier(succ_lf, lag)
                    candidates.append(working_days_later(candidate_ls, max(duration_days - 1, 0)))
                else:  # FS
                    candidates.append(working_days_earlier(succ_ls, 1 + lag))
            late_finish = min(candidates)

        late_start = working_days_earlier(late_finish, max(duration_days - 1, 0))
        late[task_id] = (late_start, late_finish)

    result: dict[int, dict] = {}
    for task_id in order:
        es, ef = early[task_id]
        ls, lf = late[task_id]
        slack_days = working_days_count_between(es, ls)
        slack_hours = slack_days * settings.WORK_HOURS_PER_DAY
        result[task_id] = {
            "early_start": es,
            "early_finish": ef,
            "late_start": ls,
            "late_finish": lf,
            "slack_hours": slack_hours,
            "is_critical": slack_hours <= 0,
        }
    return result


def generate_critical_path(db: Session, project_id: int, *, persist: bool = True) -> dict:
    project = db.get(Project, project_id)
    if not project:
        raise ValueError(f"Project {project_id} not found")

    graph_errors = validate_project_dependency_graph(db, project_id)
    if graph_errors:
        raise SchedulingError(graph_errors)

    tasks = db.query(ProjectTask).filter(ProjectTask.project_id == project_id).all()
    if not tasks:
        raise ValueError("Project has no tasks to analyze -- generate or create a WBS first")

    dependencies = (
        db.query(TaskDependency)
        .join(ProjectTask, TaskDependency.predecessor_task_id == ProjectTask.id)
        .filter(ProjectTask.project_id == project_id)
        .all()
    )

    cpm = compute_critical_path(project, tasks, dependencies)
    tasks_by_id = {t.id: t for t in tasks}

    critical_task_codes = [
        tasks_by_id[tid].task_code for tid in topological_order(tasks, dependencies) if cpm[tid]["is_critical"]
    ]
    breakdown = {
        tasks_by_id[tid].task_code: {
            "early_start": r["early_start"].isoformat(),
            "early_finish": r["early_finish"].isoformat(),
            "late_start": r["late_start"].isoformat(),
            "late_finish": r["late_finish"].isoformat(),
            "slack_hours": r["slack_hours"],
            "is_critical": r["is_critical"],
        }
        for tid, r in cpm.items()
    }

    if not persist:
        return {
            "project_id": project_id,
            "task_count": len(tasks),
            "critical_path": critical_task_codes,
            "persisted": False,
            "tasks": breakdown,
        }

    for task_id, r in cpm.items():
        task = tasks_by_id[task_id]
        task.slack_hours = r["slack_hours"]
        task.is_critical = r["is_critical"]
        db.add(task)

    current_schedule = (
        db.query(ProjectSchedule)
        .filter(ProjectSchedule.project_id == project_id, ProjectSchedule.is_current.is_(True))
        .first()
    )
    if not current_schedule:
        raise ValueError("Project has no generated schedule yet -- run schedule/generate before critical-path/generate")
    current_schedule.critical_path_json = critical_task_codes
    db.add(current_schedule)

    db.commit()

    return {
        "project_id": project_id,
        "task_count": len(tasks),
        "critical_path": critical_task_codes,
        "persisted": True,
        "tasks": breakdown,
    }
