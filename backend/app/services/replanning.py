"""Dynamic replanning (Phase 12): reacts to a task's actual dates changing
(recorded by Phase 10's execution_tracking.record_task_progress) by
recomputing the schedule and critical path, then decides whether the
change actually THREATENS the project -- using slack (Phase 7) and the
project's own finish-date movement, not just "did some date move" -- before
proposing anything downstream.

Reuses rather than re-derives:
  - Phase 5 (scheduler.py): generate_schedule() already prefers
    actual_start/actual_end over computed planned dates -- calling it again
    after a task's actual dates change IS the recompute, unchanged. This
    creates a new versioned ProjectSchedule row, same as any other Phase 5
    call.
  - Phase 7 (critical_path.py): generate_critical_path() refreshes
    slack_hours/is_critical against the just-recomputed dates -- the
    schedule changed, so the critical path may have too.
  - Phase 11 (risk_detection.py): detect_project_risks() refreshes risk rows
    against the new schedule (already a full idempotent recompute by
    design, so calling it again here is exactly what it's for).
  - Phase 8 (resource_optimizer.py): evaluate_task_candidates() is reused
    unchanged to look for a reallocation candidate for a task that is now
    threatened -- never re-scored from scratch.

Reallocation recommendations are NEVER auto-applied. A CONFIRMED
TaskAssignment is never modified here -- "do not automatically modify
confirmed assignments" is still the standing rule. Each recommendation is
written as a PROPOSED ManagerApproval row (approval_type=
REALLOCATION_APPROVAL); Phase 13 (manager approval, not yet built) is what
will let a manager actually apply or reject it.

The diff (old planned dates vs newly computed ones) is read from the plain
dicts generate_schedule()/generate_critical_path() already return -- not by
re-querying ORM state -- so this works identically whether persist=True or
persist=False (a dry run doesn't mutate ProjectTask rows, so diffing against
the DB afterward would silently see no change).

No LLM anywhere in this file.
"""
import datetime as dt

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.agent_run import AuditLog
from app.models.employee import Employee
from app.models.execution import ManagerApproval, ProjectEvent, ProjectSchedule, ProjectTask, TaskAssignment
from app.models.project import Project
from app.services.critical_path import generate_critical_path
from app.services.resource_optimizer import evaluate_task_candidates
from app.services.risk_detection import detect_project_risks
from app.services.scheduler import generate_schedule, working_days_count_between

settings = get_settings()


def _snapshot_tasks(tasks: list[ProjectTask]) -> dict[str, dict]:
    """Captures each task's planned dates/criticality as plain values (not
    the ORM objects themselves) keyed by task_code. This MUST be taken
    before calling generate_schedule()/generate_critical_path(): both
    re-query ProjectTask on the same Session, and SQLAlchemy's identity map
    hands back the exact same Python objects, mutating them in place --
    holding onto the ORM rows here instead of their values would make every
    "before" read as already-equal-to-"after"."""
    return {
        t.task_code: {
            "task_id": t.id,
            "planned_start": t.planned_start,
            "planned_end": t.planned_end,
            "is_critical": t.is_critical,
        }
        for t in tasks
    }


def diff_schedule_impacts(before_snapshot: dict[str, dict], schedule_tasks: dict, cp_tasks: dict | None) -> list[dict]:
    """Compares a "before" snapshot (task_code -> planned dates/is_critical)
    against freshly computed dates (task_code -> {planned_start, planned_end})
    and folds in freshly computed is_critical (task_code -> {is_critical, ...}).
    Shared with Phase 14 (app/services/whatif.py), which sources `before_snapshot`
    from the project's persisted ProjectSchedule instead of live ProjectTask
    rows -- the comparison logic itself doesn't care where either side came
    from, so it's reused unchanged rather than duplicated."""
    impacts = []
    for code, dates in schedule_tasks.items():
        before = before_snapshot.get(code)
        if not before:
            continue
        old_start = before["planned_start"].isoformat() if before["planned_start"] else None
        old_end = before["planned_end"].isoformat() if before["planned_end"] else None
        new_start, new_end = dates["planned_start"], dates["planned_end"]
        if old_start == new_start and old_end == new_end:
            continue

        shift_days = (
            working_days_count_between(before["planned_end"], dt.date.fromisoformat(new_end))
            if before["planned_end"] and new_end else None
        )
        direction = "DELAYED" if shift_days and shift_days > 0 else "ADVANCED" if shift_days and shift_days < 0 else "UNCHANGED"
        cp = (cp_tasks or {}).get(code, {})

        impacts.append({
            "task_id": before["task_id"],
            "task_code": code,
            "old_planned_start": old_start,
            "old_planned_end": old_end,
            "new_planned_start": new_start,
            "new_planned_end": new_end,
            "shift_working_days": shift_days,
            "direction": direction,
            "was_critical": before["is_critical"],
            "is_critical": cp.get("is_critical", before["is_critical"]),
        })
    return impacts


def _find_reallocation_candidate(db: Session, task: ProjectTask, employees: list[Employee], current_employee_id: str):
    evaluation = evaluate_task_candidates(db, task, employees)
    ranked = [r for r in evaluation["ranked"] if r.employee_id != current_employee_id]
    current = evaluation["scored_by_id"].get(current_employee_id)
    best_alternative = ranked[0] if ranked else None
    return best_alternative, current


def recommend_reallocations(
    db: Session, project_id: int, threatened_impacts: list[dict], *, persist: bool = True, proposed_by: str = "system",
) -> list[dict]:
    """For tasks that replanning identified as newly threatened (critical
    and delayed), checks whether the task's CONFIRMED primary is still the
    best eligible choice (Phase 8) and -- if not -- proposes a swap as a
    PROPOSED ManagerApproval row rather than touching the CONFIRMED
    TaskAssignment directly. Tasks with no CONFIRMED primary are left alone
    here; that's an unstaffed-task problem for the optimizer/RACI (Phase
    8/9), not a reallocation."""
    task_ids = [i["task_id"] for i in threatened_impacts]
    if not task_ids:
        return []

    tasks = (
        db.query(ProjectTask)
        .filter(ProjectTask.id.in_(task_ids), ProjectTask.status.notin_(["COMPLETED", "CANCELLED"]))
        .all()
    )
    if not tasks:
        return []

    employees = db.query(Employee).filter(Employee.employment_status == "ACTIVE").all()
    recommendations: list[dict] = []

    for task in tasks:
        primary = (
            db.query(TaskAssignment)
            .filter(
                TaskAssignment.task_id == task.id,
                TaskAssignment.is_primary.is_(True),
                TaskAssignment.status == "CONFIRMED",
            )
            .first()
        )
        if not primary:
            continue

        alternative, current = _find_reallocation_candidate(db, task, employees, primary.employee_id)
        if not alternative:
            continue

        current_eligible = bool(current and current.eligible)
        current_score = current.final_score if current else None
        meaningfully_better = (not current_eligible) or (
            current_score is not None and alternative.final_score - current_score >= settings.REALLOCATION_MIN_SCORE_GAIN
        )
        if not meaningfully_better:
            continue

        reason = (
            f"Current primary {primary.employee_id} is no longer eligible for '{task.task_code}' after replanning."
            if not current_eligible else
            f"{alternative.employee_id} now scores {alternative.final_score:.1f} vs {primary.employee_id}'s "
            f"{current_score:.1f} for '{task.task_code}' after replanning."
        )
        proposed_changes = {
            "task_id": task.id, "task_code": task.task_code,
            "current_employee_id": primary.employee_id,
            "recommended_employee_id": alternative.employee_id,
            "current_eligible": current_eligible,
            "current_score": current_score,
            "recommended_score": alternative.final_score,
            "reason": reason,
        }
        recommendations.append(proposed_changes)

        if persist:
            db.add(ManagerApproval(
                project_id=project_id, task_id=task.id, task_assignment_id=primary.id,
                approval_type="REALLOCATION_APPROVAL", status="PROPOSED", proposed_by=proposed_by,
                proposed_changes_json=proposed_changes,
                previous_value_json={"employee_id": primary.employee_id},
                new_value_json={"employee_id": alternative.employee_id},
            ))
            db.add(ProjectEvent(
                project_id=project_id, task_id=task.id,
                event_type="RESOURCE_REALLOCATION_RECOMMENDED",
                payload_json=proposed_changes,
            ))

    if persist and recommendations:
        db.commit()

    return recommendations


def replan_project(db: Session, project_id: int, *, persist: bool = True, triggered_by: str = "system") -> dict:
    """Recomputes the schedule + critical path (both fully reused from
    Phase 5/7, unchanged) and diffs the result against the dates that were
    current before this call. Whether the change actually THREATENS the
    project is decided by slack, not raw movement: a task sliding within its
    own slack shows up in `impacts` but never in `threatened_impacts` or
    `reallocation_recommendations`. Safe to call at any time -- if nothing
    shifted, this is a cheap no-op that still refreshes risk rows."""
    project = db.get(Project, project_id)
    if not project:
        raise ValueError(f"Project {project_id} not found")

    tasks_before = db.query(ProjectTask).filter(ProjectTask.project_id == project_id).all()
    if not tasks_before:
        raise ValueError("Project has no tasks to replan -- generate or create a WBS first")

    previous_schedule = (
        db.query(ProjectSchedule)
        .filter(ProjectSchedule.project_id == project_id, ProjectSchedule.is_current.is_(True))
        .first()
    )
    previous_end_date = previous_schedule.planned_end_date if previous_schedule else None
    before_snapshot = _snapshot_tasks(tasks_before)

    schedule_result = generate_schedule(db, project_id, persist=persist, triggered_by=triggered_by)
    cp_result = generate_critical_path(db, project_id, persist=persist)

    impacts = diff_schedule_impacts(before_snapshot, schedule_result["tasks"], cp_result["tasks"])

    new_end_date = dt.date.fromisoformat(schedule_result["planned_end_date"])
    project_end_shift_days = (
        working_days_count_between(previous_end_date, new_end_date) if previous_end_date else None
    )

    threatened_impacts = [i for i in impacts if i["is_critical"] and i["direction"] == "DELAYED"]
    threatens_schedule = bool((project_end_shift_days and project_end_shift_days > 0) or threatened_impacts)

    risk_result = detect_project_risks(db, project_id, persist=persist)

    reallocations = recommend_reallocations(
        db, project_id, threatened_impacts, persist=persist, proposed_by=triggered_by,
    )

    if persist:
        db.add(AuditLog(
            project_id=project_id, agent_name="Replanner",
            decision=(
                f"Replanned schedule: {len(impacts)} task(s) shifted, "
                f"{'threatens' if threatens_schedule else 'does not threaten'} the project schedule "
                f"({len(threatened_impacts)} threatened task(s)), {len(reallocations)} reallocation(s) recommended."
            ),
            evidence_json=impacts or None,
            validation="PASS",
            reason="Deterministic recompute via the Phase 5 scheduler + Phase 7 critical path; "
                   "threat determination is gated on critical-path slack, not raw date movement.",
        ))
        db.commit()

    return {
        "project_id": project_id,
        "schedule_changed": bool(impacts),
        "threatens_schedule": threatens_schedule,
        "project_end_shift_working_days": project_end_shift_days,
        "previous_planned_end_date": previous_end_date.isoformat() if previous_end_date else None,
        "new_planned_end_date": new_end_date.isoformat(),
        "schedule_version": schedule_result.get("version"),
        "impacts": impacts,
        "threatened_impacts": threatened_impacts,
        "critical_path": cp_result["critical_path"],
        "health": risk_result["health"],
        "reallocation_recommendations": reallocations,
        "persisted": persist,
    }
