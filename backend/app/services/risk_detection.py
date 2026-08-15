"""Variance + risk detection (Phase 11) -- the "Project Control Agent" from
the spec, implemented as a plain Python service per the standing
architecture decision (not a new LangGraph agent): "the agent should not
perform deterministic calculations itself... Python calculates facts."
There is no LLM anywhere in this file -- every risk's reason/impact/
recommended_action is built from facts already computed by earlier phases,
not narrated.

Reuses rather than re-derives:
  - Phase 7 (critical_path.py): task.is_critical / slack_hours
  - Phase 8 (resource_optimizer.py): evaluate_task_candidates /
    summarize_no_eligible_resource for the skill-gap rule
  - Phase 6 (resource_calendar.py): compute_daily_capacity for the
    workload-overallocation rule
  - Phase 10 (execution_tracking.py): predict_completion for the
    deadline-risk rule, and task.status (AT_RISK/DELAYED/BLOCKED) which
    Phase 10 already derives from real variance

detect_project_risks() is a full, idempotent recompute: existing OPEN (or
otherwise non-RESOLVED) ProjectRisk rows are matched by
(risk_type, task_id, employee_id) against the freshly detected set --
matches are updated in place, new ones are created, and anything no longer
detected is marked RESOLVED. Re-running with nothing changed is a no-op.
"""
import datetime as dt

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.employee import Employee
from app.models.execution import ProjectEvent, ProjectRisk, ProjectTask, TaskAssignment
from app.models.project import Project
from app.services.execution_tracking import predict_completion
from app.services.resource_calendar import compute_daily_capacity
from app.services.resource_optimizer import evaluate_task_candidates, summarize_no_eligible_resource
from app.services.scheduler import is_working_day

settings = get_settings()

_SEVERITY_RANK = {"LOW": 0, "MEDIUM": 1, "HIGH": 2, "CRITICAL": 3}


def _lookahead_date(today: dt.date) -> dt.date:
    d = today
    remaining = settings.RISK_LOOKAHEAD_DAYS
    while remaining > 0:
        d += dt.timedelta(days=1)
        if is_working_day(d):
            remaining -= 1
    return d


def _detect_task_risks(db: Session, tasks: list[ProjectTask], employees: list[Employee], today: dt.date) -> list[dict]:
    risks: list[dict] = []
    lookahead = _lookahead_date(today)

    for task in tasks:
        if task.status in ("COMPLETED", "CANCELLED"):
            continue

        if task.status == "BLOCKED":
            risks.append({
                "risk_type": "BLOCKED_TASK", "task_id": task.id,
                "severity": "CRITICAL" if task.is_critical else "HIGH",
                "reason": f"Task '{task.task_code}' is blocked.",
                "impact": "Downstream work and the project schedule cannot proceed on this path until resolved.",
                "recommended_action": "Resolve the blocking condition, reassign, or escalate.",
            })

        if task.status == "DELAYED":
            risks.append({
                "risk_type": "DEADLINE", "task_id": task.id,
                "severity": "CRITICAL" if task.is_critical else "HIGH",
                "reason": f"Task '{task.task_code}' is past its planned end date ({task.planned_end}) and not complete.",
                "impact": "This task has already missed its planned finish.",
                "recommended_action": "Reassess remaining effort; consider reallocating resources or adjusting the schedule.",
            })
        elif task.status == "AT_RISK":
            risks.append({
                "risk_type": "DEADLINE", "task_id": task.id,
                "severity": "HIGH" if task.is_critical else "MEDIUM",
                "reason": f"Task '{task.task_code}' progress ({task.progress_percentage or 0:.0f}%) is trailing its schedule.",
                "impact": "Likely to miss its planned end date if the trend continues.",
                "recommended_action": "Monitor closely; consider additional support if the trend continues.",
            })

        if task.is_critical and task.status in ("AT_RISK", "DELAYED"):
            risks.append({
                "risk_type": "CRITICAL_PATH", "task_id": task.id,
                "severity": "CRITICAL",
                "reason": f"Task '{task.task_code}' is on the critical path and behind schedule.",
                "impact": "Any further delay on this task pushes out the project's earliest possible completion date.",
                "recommended_action": "Prioritize this task; reallocate resources or escalate immediately.",
            })

        if task.status in ("NOT_STARTED", "READY") and task.planned_start and today > task.planned_start:
            incomplete_predecessors = [
                dep.predecessor_task for dep in task.dependencies_in
                if dep.predecessor_task and dep.predecessor_task.status not in ("COMPLETED", "CANCELLED")
            ]
            if incomplete_predecessors:
                names = ", ".join(p.task_code for p in incomplete_predecessors)
                risks.append({
                    "risk_type": "DEPENDENCY", "task_id": task.id,
                    "severity": "HIGH" if task.is_critical else "MEDIUM",
                    "reason": f"Task '{task.task_code}' was due to start on {task.planned_start} but predecessor task(s) {names} are not complete.",
                    "impact": "This task cannot start on schedule, which will cascade to its own successors.",
                    "recommended_action": f"Expedite predecessor task(s) {names}, or replan this task's dependency.",
                })

        if task.planned_start and task.planned_start <= lookahead:
            has_primary = (
                db.query(TaskAssignment)
                .filter(TaskAssignment.task_id == task.id, TaskAssignment.is_primary.is_(True))
                .first()
                is not None
            )
            if not has_primary:
                evaluation = evaluate_task_candidates(db, task, employees)
                if evaluation["no_eligible_resource"]:
                    summary = summarize_no_eligible_resource(evaluation["ineligible"])
                    risks.append({
                        "risk_type": "SKILL_GAP", "task_id": task.id,
                        "severity": "HIGH" if task.is_critical else "MEDIUM",
                        "reason": f"Task '{task.task_code}' starts by {task.planned_start} but no active employee is eligible for it.",
                        "impact": "This task cannot be staffed as currently scoped.",
                        "recommended_action": "; ".join(summary["recommended_actions"]),
                    })
                else:
                    risks.append({
                        "risk_type": "RESOURCE", "task_id": task.id,
                        "severity": "MEDIUM",
                        "reason": f"Task '{task.task_code}' starts by {task.planned_start} and has eligible candidates but no one assigned yet.",
                        "impact": "Staffing has not been finalized for an imminent task.",
                        "recommended_action": "Run resource optimization / assign a primary owner for this task.",
                    })

    return risks


def _detect_workload_risks(db: Session, tasks: list[ProjectTask], today: dt.date) -> list[dict]:
    """Workload risk for employees CONFIRMED-primary on one of THIS
    project's tasks. Deliberately project-scoped, not a company-wide scan --
    a ProjectRisk row belongs to one project, so an employee's overallocation
    is only reported here if this project is actually a party to it (even
    though compute_daily_capacity itself still looks at the employee's
    commitments across ALL projects to compute the real number)."""
    risks: list[dict] = []
    lookahead = _lookahead_date(today)

    task_ids = [t.id for t in tasks]
    employee_ids = {
        row.employee_id for row in (
            db.query(TaskAssignment)
            .filter(TaskAssignment.task_id.in_(task_ids), TaskAssignment.is_primary.is_(True), TaskAssignment.status == "CONFIRMED")
            .all()
        )
    }
    employees = db.query(Employee).filter(Employee.id.in_(employee_ids)).all() if employee_ids else []

    for employee in employees:
        capacity = compute_daily_capacity(db, employee.id, today, lookahead)
        overallocated_days = [(d, v) for d, v in capacity.items() if v["remaining_hours"] < 0]
        if overallocated_days:
            worst_day, worst = min(overallocated_days, key=lambda item: item[1]["remaining_hours"])
            risks.append({
                "risk_type": "WORKLOAD", "employee_id": employee.id,
                "severity": "HIGH" if len(overallocated_days) > 1 else "MEDIUM",
                "reason": f"{employee.name} is overallocated by {-worst['remaining_hours']:.1f}h on {worst_day} "
                          f"({len(overallocated_days)} day(s) over capacity in the next {settings.RISK_LOOKAHEAD_DAYS} working days).",
                "impact": "Committed work for this employee will not fit their available capacity.",
                "recommended_action": "Reallocate some of this employee's commitments or extend affected task timelines.",
            })

    return risks


def _detect_project_deadline_risk(db: Session, project: Project, tasks: list[ProjectTask], today: dt.date) -> list[dict]:
    if not project.end_date:
        return []
    incomplete = [t for t in tasks if t.status not in ("COMPLETED", "CANCELLED") and t.planned_end]
    if not incomplete:
        return []

    predicted_dates = []
    for task in incomplete:
        prediction = predict_completion(db, task, as_of=today)
        if prediction["predicted_completion_date"]:
            predicted_dates.append(dt.date.fromisoformat(prediction["predicted_completion_date"]))
    if not predicted_dates:
        return []

    predicted_project_end = max(predicted_dates)
    if predicted_project_end <= project.end_date:
        return []

    return [{
        "risk_type": "DEADLINE", "task_id": None,
        "severity": "CRITICAL",
        "reason": f"Project is predicted to complete on {predicted_project_end}, after its deadline of {project.end_date}.",
        "impact": "The project as currently scheduled/staffed will miss its deadline.",
        "recommended_action": "Review critical-path tasks and consider re-scoping, adding resources, or extending the deadline.",
    }]


def compute_project_health(tasks: list[ProjectTask], risks: list[dict], project: Project, today: dt.date) -> dict:
    if tasks and all(t.status in ("COMPLETED", "CANCELLED") for t in tasks):
        completed_ends = [t.actual_end for t in tasks if t.actual_end]
        early = bool(project.end_date and completed_ends and max(completed_ends) < project.end_date)
        status = "COMPLETED_EARLY" if early else "COMPLETED"
    elif any(t.status == "BLOCKED" for t in tasks):
        status = "BLOCKED"
    elif any(r["severity"] == "CRITICAL" for r in risks) or any(t.status == "DELAYED" for t in tasks):
        status = "DELAYED"
    elif any(r["severity"] == "HIGH" for r in risks) or any(t.status == "AT_RISK" for t in tasks):
        status = "AT_RISK"
    else:
        status = "ON_TRACK"

    counts = {
        "total_tasks": len(tasks),
        "completed": sum(1 for t in tasks if t.status == "COMPLETED"),
        "in_progress": sum(1 for t in tasks if t.status == "IN_PROGRESS"),
        "blocked": sum(1 for t in tasks if t.status == "BLOCKED"),
        "at_risk": sum(1 for t in tasks if t.status == "AT_RISK"),
        "delayed": sum(1 for t in tasks if t.status == "DELAYED"),
        "critical": sum(1 for t in tasks if t.is_critical),
    }
    risk_counts = {sev: sum(1 for r in risks if r["severity"] == sev) for sev in ("LOW", "MEDIUM", "HIGH", "CRITICAL")}

    return {"status": status, "task_counts": counts, "open_risk_counts": risk_counts}


def _risk_key(risk: dict) -> tuple:
    return (risk["risk_type"], risk.get("task_id"), risk.get("employee_id"), risk.get("milestone_id"))


def _maybe_emit_project_event(db: Session, project_id: int, health_status: str) -> None:
    desired = {"AT_RISK": "PROJECT_AT_RISK", "DELAYED": "PROJECT_DELAYED"}.get(health_status)
    if not desired:
        return
    latest = (
        db.query(ProjectEvent)
        .filter(ProjectEvent.project_id == project_id, ProjectEvent.event_type.in_(["PROJECT_AT_RISK", "PROJECT_DELAYED"]))
        .order_by(ProjectEvent.created_at.desc())
        .first()
    )
    if latest and latest.event_type == desired:
        return
    db.add(ProjectEvent(project_id=project_id, event_type=desired, payload_json={"status": health_status}))


def detect_project_risks(db: Session, project_id: int, *, persist: bool = True, as_of: dt.date | None = None) -> dict:
    project = db.get(Project, project_id)
    if not project:
        raise ValueError(f"Project {project_id} not found")

    today = as_of or dt.date.today()
    tasks = db.query(ProjectTask).filter(ProjectTask.project_id == project_id).all()
    if not tasks:
        raise ValueError("Project has no tasks -- generate or create a WBS first")

    employees = db.query(Employee).filter(Employee.employment_status == "ACTIVE").all()

    fresh_risks = (
        _detect_task_risks(db, tasks, employees, today)
        + _detect_workload_risks(db, tasks, today)
        + _detect_project_deadline_risk(db, project, tasks, today)
    )
    health = compute_project_health(tasks, fresh_risks, project, today)

    created = updated = resolved = 0
    if persist:
        existing = (
            db.query(ProjectRisk)
            .filter(ProjectRisk.project_id == project_id, ProjectRisk.status != "RESOLVED")
            .all()
        )
        existing_by_key = {(_risk_key({
            "risk_type": r.risk_type, "task_id": r.task_id, "employee_id": r.employee_id, "milestone_id": r.milestone_id,
        })): r for r in existing}

        fresh_keys = set()
        for risk_data in fresh_risks:
            key = _risk_key(risk_data)
            fresh_keys.add(key)
            row = existing_by_key.get(key)
            if row:
                row.severity = risk_data["severity"]
                row.reason = risk_data["reason"]
                row.impact = risk_data["impact"]
                row.recommended_action = risk_data["recommended_action"]
                db.add(row)
                updated += 1
            else:
                db.add(ProjectRisk(project_id=project_id, **risk_data))
                created += 1

        for key, row in existing_by_key.items():
            if key not in fresh_keys:
                row.status = "RESOLVED"
                db.add(row)
                resolved += 1

        _maybe_emit_project_event(db, project_id, health["status"])
        db.commit()

    return {
        "project_id": project_id, "health": health, "risks": fresh_risks,
        "persisted": persist, "created": created, "updated": updated, "resolved": resolved,
    }
