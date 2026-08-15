"""Task-based RACI engine (Phase 9): assigns Responsible/Accountable/
Consulted/Informed on real ProjectTask entities, building directly on Phase
8's resource-optimizer output rather than re-deriving eligibility/scoring --
"RACI should be generated after task creation and resource planning" (spec).
Deterministic rule engine, no LLM -- mirrors app/agents/raci_agent.py's
design principle ("RACI assignment must be a reproducible business rule,
not a model guess"), adapted from activities to tasks:

  Responsible (R) -- the task's current PRIMARY assignee (Phase 8's pick).
                      Phase 9 does not re-run the optimizer or re-pick a
                      primary; it labels the existing choice.
  Accountable (A) -- the best-ranked (i.e. eligible) candidate for this task
                      whose role is "Project Manager", picked from the SAME
                      per-task eligible pool R came from (never a PM who
                      simply exists company-wide but couldn't actually do
                      this task), falling back to the task's next-best
                      eligible candidate (distinct from R) when no PM is
                      eligible for that specific task. If R and A would be
                      the same person, only "R" is recorded (matches
                      app/agents/raci_agent.py's existing behavior for the
                      same collision).
  Consulted  (C) -- up to 2 other eligible candidates (excluding R/A) whose
                     skill_match_score for this task is >=
                     settings.CONSULTED_SKILL_THRESHOLD.
  Informed   (I) -- up to 3 people already on R/A/C for OTHER tasks in this
                     project, carried over as stakeholders (not on this task).

Only status="PROPOSED" TaskAssignment rows are ever written or deleted here
-- "do not automatically modify confirmed assignments" (spec). A task whose
current primary is already CONFIRMED still gets correctly labeled "R" in
the returned matrix; its row is just left untouched.
"""
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.employee import Employee
from app.models.execution import ProjectTask, TaskAssignment
from app.services.resource_optimizer import evaluate_task_candidates

settings = get_settings()


def _find_designated_pm(db: Session) -> Employee | None:
    return (
        db.query(Employee)
        .filter(Employee.role == "Project Manager", Employee.employment_status == "ACTIVE")
        .order_by(Employee.id.asc())
        .first()
    )


def current_primary_assignment(db: Session, task_id: int) -> TaskAssignment | None:
    rows = db.query(TaskAssignment).filter(TaskAssignment.task_id == task_id, TaskAssignment.is_primary.is_(True)).all()
    if not rows:
        return None
    confirmed = [r for r in rows if r.status == "CONFIRMED"]
    return confirmed[0] if confirmed else rows[0]


def _persist_raci_role(db: Session, task_id: int, employee_id: str, role: str) -> None:
    existing = (
        db.query(TaskAssignment)
        .filter(TaskAssignment.task_id == task_id, TaskAssignment.employee_id == employee_id)
        .all()
    )
    proposed = next((r for r in existing if r.status == "PROPOSED"), None)
    if proposed:
        proposed.raci_role = role
        db.add(proposed)
        return
    if any(r.status == "CONFIRMED" for r in existing):
        return  # never modify a confirmed assignment
    db.add(TaskAssignment(task_id=task_id, employee_id=employee_id, raci_role=role, status="PROPOSED"))


def generate_raci_for_project(db: Session, project_id: int, *, persist: bool = True) -> dict:
    tasks = db.query(ProjectTask).filter(ProjectTask.project_id == project_id).order_by(ProjectTask.id.asc()).all()
    if not tasks:
        raise ValueError("Project has no tasks -- generate or create a WBS first")

    primaries = {t.id: current_primary_assignment(db, t.id) for t in tasks}
    missing_primary = [t.task_code for t in tasks if primaries[t.id] is None]
    if missing_primary:
        raise ValueError(
            f"Tasks have no primary assignment yet: {', '.join(missing_primary)}. "
            "Run resource optimization first."
        )

    employees_by_id = {e.id: e for e in db.query(Employee).filter(Employee.employment_status == "ACTIVE").all()}
    designated_pm = _find_designated_pm(db)

    if persist:
        task_ids = [t.id for t in tasks]
        # Reset RACI on PROPOSED rows only (never touches CONFIRMED), and drop
        # PROPOSED rows that exist purely for a prior RACI pass (no
        # primary/backup/alternative flag) so re-running doesn't accumulate
        # stale Consulted/Informed rows.
        db.query(TaskAssignment).filter(
            TaskAssignment.task_id.in_(task_ids), TaskAssignment.status == "PROPOSED"
        ).update({TaskAssignment.raci_role: None}, synchronize_session=False)
        db.query(TaskAssignment).filter(
            TaskAssignment.task_id.in_(task_ids), TaskAssignment.status == "PROPOSED",
            TaskAssignment.is_primary.is_(False), TaskAssignment.is_backup.is_(False),
            TaskAssignment.is_alternative.is_(False),
        ).delete(synchronize_session=False)
        db.flush()

    raci_matrix: list[dict] = []
    assigned_on_task: dict[int, set[str]] = {}

    for task in tasks:
        responsible_id = primaries[task.id].employee_id

        evaluation = evaluate_task_candidates(db, task, list(employees_by_id.values()))
        ranked_ids = [r.employee_id for r in evaluation["ranked"]]
        subs_by_id = evaluation["subs_by_id"]
        scored_by_id = evaluation["scored_by_id"]

        # Accountable: the best-ranked (i.e. already ELIGIBLE for this task)
        # Project Manager, mirroring app/agents/raci_agent.py's
        # pm_ids = [eid for eid in eligible_sorted if role == "Project Manager"]
        # -- picked from the eligible pool, not decided upfront independent
        # of eligibility (a project-wide PM who can't do this task's work at
        # all must not block a real accountable pick).
        accountable_id = next(
            (eid for eid in ranked_ids if employees_by_id[eid].role == "Project Manager"), None
        )
        if accountable_id is None:
            accountable_id = responsible_id
            if len(ranked_ids) > 1:
                for eid in ranked_ids:
                    if eid != responsible_id:
                        accountable_id = eid
                        break

        consulted_ids: list[str] = []
        for eid in ranked_ids:
            if eid in (responsible_id, accountable_id):
                continue
            if subs_by_id[eid].skill_match_score >= settings.CONSULTED_SKILL_THRESHOLD:
                consulted_ids.append(eid)
            if len(consulted_ids) >= 2:
                break

        already_on_task = {responsible_id, accountable_id, *consulted_ids}
        informed_ids: list[str] = []
        for _other_task_id, ids in assigned_on_task.items():
            for eid in ids:
                if eid not in already_on_task and eid not in informed_ids and len(informed_ids) < 3:
                    informed_ids.append(eid)

        assigned_on_task[task.id] = set(already_on_task)

        entries = [(responsible_id, "R")]
        if accountable_id != responsible_id:
            entries.append((accountable_id, "A"))
        entries += [(eid, "C") for eid in consulted_ids]
        entries += [(eid, "I") for eid in informed_ids]

        for eid, role in entries:
            score = scored_by_id[eid].final_score if eid in scored_by_id else None
            raci_matrix.append({
                "task_id": task.id, "task_code": task.task_code, "employee_id": eid,
                "employee_name": employees_by_id.get(eid).name if eid in employees_by_id else eid,
                "raci_role": role, "score": score,
            })
            if persist:
                _persist_raci_role(db, task.id, eid, role)

    if persist:
        db.commit()

    return {
        "project_id": project_id,
        "task_count": len(tasks),
        "accountable_default": designated_pm.id if designated_pm else None,
        "raci_matrix": raci_matrix,
        "persisted": persist,
    }
