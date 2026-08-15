"""Resource optimizer (Phase 8): replaces "candidate score -> pick highest"
with the flow the spec describes -- task requirements -> task-window
availability (Phase 6) -> skill match with recency (Phase 8) -> experience
-> performance -> workload -> hard constraints -> global optimization ->
assignment.

Reuses the EXISTING deterministic scoring engine (app/scoring/engine.py,
constraints.py, tie_breaking.py, schemas.py) unchanged -- those already
operate on generic "candidate sub-scores for one thing," so this module just
feeds them task-based facts instead of the old flow's activity-based ones.
Nothing here calls an LLM; assignment decisions are 100% deterministic
Python, per the standing architecture decision.

Global optimization is a greedy heuristic (process tasks critical-path-first,
highest score wins, with an in-memory running capacity ledger so later tasks
in the same batch see earlier tasks' tentative commitments) rather than true
ILP/constraint programming -- "start with a clean deterministic optimizer
service," per the spec, avoiding a heavy new dependency. Hard constraints are
always evaluated before ranking, and a task with no eligible candidate is
never force-assigned -- it's reported as NO_ELIGIBLE_RESOURCE with a
deterministic explanation instead.
"""
from datetime import date, timedelta

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.employee import Employee
from app.models.execution import ProjectTask, TaskAssignment
from app.scoring.constraints import check_hard_constraints
from app.scoring.engine import compute_score
from app.scoring.experience_scoring import compute_experience_score
from app.scoring.performance_scoring import compute_performance_score
from app.scoring.role_fit_scoring import compute_certification_score, compute_role_fit_score
from app.scoring.schemas import CandidateSubScores, ScoredCandidate
from app.scoring.skill_scoring import compute_skill_match_score
from app.scoring.tie_breaking import RankedCandidate, rank_candidates
from app.services.resource_calendar import check_employee_availability_for_task
from app.services.scheduler import is_working_day

settings = get_settings()


def _availability_facts(db: Session, employee_id: str, task: ProjectTask, extra_allocated_by_date: dict | None) -> dict:
    result = check_employee_availability_for_task(
        db, employee_id, task.id, extra_allocated_by_date=extra_allocated_by_date
    )
    days = result["days"]
    total = len(days)
    sufficient = sum(1 for d in days if d["sufficient"])
    if sufficient == total:
        status = "AVAILABLE"
    elif sufficient == 0:
        status = "UNAVAILABLE"
    else:
        status = "PARTIALLY_AVAILABLE"

    avg_remaining_ratio = (
        sum((d["remaining_hours"] / d["available_hours"]) if d["available_hours"] > 0 else 0.0 for d in days) / total
        if total else 0.0
    )
    utilization_percentage = round(100.0 * (1 - avg_remaining_ratio), 2)
    if utilization_percentage > settings.WORKLOAD_MAX_UTILIZATION:
        workload_status = "OVERLOADED"
    elif utilization_percentage >= 75.0:
        workload_status = "HIGH"
    else:
        workload_status = "NORMAL"

    return {
        "availability_status": status,
        "availability_percentage": round(100.0 * sufficient / total, 2) if total else 100.0,
        "utilization_percentage": utilization_percentage,
        "workload_status": workload_status,
        "raw": result,
    }


def build_candidate_sub_scores(
    db: Session, task: ProjectTask, employee: Employee, *, extra_allocated_by_date: dict[date, float] | None = None,
) -> tuple[CandidateSubScores, dict]:
    """Returns (sub_scores, facts) for one (task, employee) pair. `facts`
    carries extra detail (skill breakdown, availability days) not part of the
    reusable CandidateSubScores shape -- used for NO_ELIGIBLE_RESOURCE
    explanations and the single-task candidates API response."""
    required_skills = task.required_skills_json or []

    skill_score, skill_breakdown = compute_skill_match_score(required_skills, employee)
    matched_employee_skills = [s["employee_skill"] for s in skill_breakdown["per_skill"] if s["matched"]]
    exp = compute_experience_score(employee, required_skills, matched_employee_skills)
    perf = compute_performance_score(employee)
    role_fit = compute_role_fit_score(employee.role, [task.required_role] if task.required_role else [])
    cert_score = compute_certification_score(employee, required_skills, [])
    avail = _availability_facts(db, employee.id, task, extra_allocated_by_date)

    current_project_count = (
        db.query(TaskAssignment.task_id)
        .join(ProjectTask, TaskAssignment.task_id == ProjectTask.id)
        .filter(TaskAssignment.employee_id == employee.id, TaskAssignment.status == "CONFIRMED")
        .distinct()
        .count()
    )

    mandatory_ok = skill_score >= settings.MANDATORY_SKILL_MIN_PCT or role_fit >= 70.0

    sub = CandidateSubScores(
        employee_id=employee.id,
        skill_match_score=skill_score,
        experience_score=exp["experience_score"],
        role_fit_score=role_fit,
        relevant_project_score=min(exp["relevant_project_count"] * 25.0, 100.0),
        certification_score=cert_score,
        performance_score=perf["performance_score"],
        availability_percentage=avail["availability_percentage"],
        mandatory_skills_satisfied=mandatory_ok,
        mandatory_skill_match_pct=skill_score,
        availability_status=avail["availability_status"],
        workload_status=avail["workload_status"],
        utilization_percentage=avail["utilization_percentage"],
        current_project_count=current_project_count,
        relevant_project_count=exp["relevant_project_count"],
        employment_status=employee.employment_status,
        joined_before_project_start=(employee.join_date <= task.planned_start) if task.planned_start else True,
    )
    facts = {"skill_breakdown": skill_breakdown, "experience": exp, "performance": perf, "availability": avail}
    return sub, facts


def evaluate_task_candidates(
    db: Session, task: ProjectTask, employees: list[Employee],
    *, extra_allocated_by_date_by_employee: dict[str, dict[date, float]] | None = None,
) -> dict:
    """Scores and ranks every candidate for one task. Hard constraints run
    BEFORE ranking -- an ineligible candidate never appears in `ranked`
    regardless of how high their raw score would have been."""
    extra_by_emp = extra_allocated_by_date_by_employee or {}
    scored: list[ScoredCandidate] = []
    scored_by_id: dict[str, ScoredCandidate] = {}
    subs_by_id: dict[str, CandidateSubScores] = {}
    facts_by_id: dict[str, dict] = {}
    ineligible: list[dict] = []

    for emp in employees:
        sub, facts = build_candidate_sub_scores(db, task, emp, extra_allocated_by_date=extra_by_emp.get(emp.id))
        subs_by_id[emp.id] = sub
        facts_by_id[emp.id] = facts
        elig = check_hard_constraints(sub)

        # Score every candidate, eligible or not -- an ineligible candidate's
        # score is still shown (e.g. "scored 85 but excluded: overloaded")
        # so a manager can see why a strong-looking candidate was skipped.
        final_score, breakdown = compute_score(sub)
        sc = ScoredCandidate(
            employee_id=emp.id, final_score=final_score, breakdown=breakdown,
            eligible=elig.eligible, primary_eligible=elig.primary_eligible, failed_constraints=elig.failed_constraints,
        )
        scored_by_id[emp.id] = sc

        if not elig.eligible:
            ineligible.append({
                "employee_id": emp.id,
                "final_score": final_score,
                "failed_constraints": elig.failed_constraints,
                "missing_skills": facts["skill_breakdown"]["missing_skills"],
            })
            continue
        scored.append(sc)

    ranked = rank_candidates(scored, subs_by_id)

    return {
        "task_id": task.id,
        "ranked": ranked,
        "subs_by_id": subs_by_id,
        "scored_by_id": scored_by_id,
        "facts_by_id": facts_by_id,
        "ineligible": ineligible,
        "no_eligible_resource": len(ranked) == 0,
    }


def summarize_no_eligible_resource(ineligible: list[dict]) -> dict:
    """Deterministic (no LLM) explanation for why a task has no eligible
    candidate, per spec: "Show: missing skills, availability issue, capacity
    issue... Recommend: skill gap, training, external resource, timeline
    change, resource reallocation." Never force an assignment instead."""
    missing_skills: set[str] = set()
    availability_issue = False
    capacity_issue = False
    for c in ineligible:
        missing_skills.update(c.get("missing_skills", []))
        for reason in c["failed_constraints"]:
            if "unavailable" in reason.lower():
                availability_issue = True
            if "Workload utilization" in reason:
                capacity_issue = True

    recommended_actions = []
    if missing_skills:
        recommended_actions.append(
            f"Skill gap: no eligible candidate has {', '.join(sorted(missing_skills))} -- "
            "consider training an existing employee or engaging an external resource."
        )
    if availability_issue:
        recommended_actions.append(
            "No one is available during this task's window -- consider shifting the task's "
            "timeline or reallocating conflicting work."
        )
    if capacity_issue:
        recommended_actions.append(
            "Eligible candidates are near or over capacity -- consider reallocating their other "
            "commitments or engaging an external resource."
        )
    if not recommended_actions:
        recommended_actions.append("No candidate met the mandatory constraints for this task -- review the requirements.")

    return {
        "missing_skills": sorted(missing_skills),
        "availability_issue": availability_issue,
        "capacity_issue": capacity_issue,
        "recommended_actions": recommended_actions,
    }


def _task_daily_share(task: ProjectTask) -> dict[date, float]:
    """The task's own estimated_hours spread evenly across its working days
    -- used to update the in-run capacity ledger after picking a primary."""
    if not task.planned_start or not task.planned_end:
        return {}
    days = []
    d = task.planned_start
    while d <= task.planned_end:
        if is_working_day(d):
            days.append(d)
        d += timedelta(days=1)
    if not days:
        return {}
    share = (task.estimated_hours or 0.0) / len(days)
    return {d: share for d in days}


def optimize_project_assignments(
    db: Session, project_id: int, *, persist: bool = True, task_ids: list[int] | None = None,
) -> dict:
    """Global greedy optimizer across every not-yet-CONFIRMED task in the
    project: processes tasks critical-path-first, and for each picks the
    best ELIGIBLE candidate as primary (respecting the per-project
    assignment limit and the running capacity ledger from earlier picks in
    this same run), next-best as backup, next as alternative. Never
    modifies an existing CONFIRMED assignment -- "do not automatically
    modify confirmed assignments; require manager approval" (spec)."""
    tasks_query = db.query(ProjectTask).filter(ProjectTask.project_id == project_id)
    if task_ids:
        tasks_query = tasks_query.filter(ProjectTask.id.in_(task_ids))
    tasks = tasks_query.all()
    if not tasks:
        raise ValueError("No tasks found to optimize")

    unscheduled = [t.task_code for t in tasks if not t.planned_start or not t.planned_end]
    if unscheduled:
        raise ValueError(
            f"Tasks without a planned schedule cannot be optimized: {', '.join(unscheduled)}. "
            "Generate a schedule first."
        )

    employees = db.query(Employee).filter(Employee.employment_status == "ACTIVE").all()

    existing_primary = (
        db.query(TaskAssignment)
        .join(ProjectTask, TaskAssignment.task_id == ProjectTask.id)
        .filter(
            ProjectTask.project_id == project_id,
            TaskAssignment.is_primary.is_(True),
            TaskAssignment.status == "CONFIRMED",
        )
        .all()
    )
    already_confirmed_task_ids = {a.task_id for a in existing_primary}
    primary_count: dict[str, int] = {}
    for a in existing_primary:
        primary_count[a.employee_id] = primary_count.get(a.employee_id, 0) + 1

    priority_rank = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3}
    orderable = [t for t in tasks if t.id not in already_confirmed_task_ids]
    orderable.sort(key=lambda t: (0 if t.is_critical else 1, t.planned_start, priority_rank.get(t.priority, 2), t.id))

    max_primary = max(settings.MAX_RESPONSIBLE_ACTIVITIES_PER_EMPLOYEE, 1)
    ledger: dict[str, dict[date, float]] = {}
    assignments_out: list[dict] = []
    no_eligible_out: list[dict] = []

    for task in orderable:
        evaluation = evaluate_task_candidates(db, task, employees, extra_allocated_by_date_by_employee=ledger)

        if evaluation["no_eligible_resource"]:
            summary = summarize_no_eligible_resource(evaluation["ineligible"])
            no_eligible_out.append({"task_id": task.id, "task_code": task.task_code, **summary})
            continue

        ranked: list[RankedCandidate] = evaluation["ranked"]
        primary = next((r for r in ranked if primary_count.get(r.employee_id, 0) < max_primary), None)

        if primary is None:
            no_eligible_out.append({
                "task_id": task.id, "task_code": task.task_code,
                "missing_skills": [], "availability_issue": False, "capacity_issue": True,
                "recommended_actions": [
                    f"All eligible candidates already have {max_primary} primary assignment(s) on this "
                    "project -- consider reallocating or engaging an additional resource."
                ],
            })
            continue

        backup = next((r for r in ranked if r.employee_id != primary.employee_id), None)
        alternative = next(
            (r for r in ranked if r.employee_id not in {primary.employee_id, backup.employee_id if backup else None}),
            None,
        )

        picks = [(primary, True, False, False)]
        if backup:
            picks.append((backup, False, True, False))
        if alternative:
            picks.append((alternative, False, False, True))

        assignments_out.append({
            "task_id": task.id, "task_code": task.task_code,
            "primary": primary.employee_id,
            "backup": backup.employee_id if backup else None,
            "alternative": alternative.employee_id if alternative else None,
        })

        primary_count[primary.employee_id] = primary_count.get(primary.employee_id, 0) + 1
        emp_ledger = ledger.setdefault(primary.employee_id, {})
        for d, hours in _task_daily_share(task).items():
            emp_ledger[d] = emp_ledger.get(d, 0.0) + hours

        if persist:
            db.query(TaskAssignment).filter(
                TaskAssignment.task_id == task.id, TaskAssignment.status == "PROPOSED"
            ).delete()
            for candidate, is_primary, is_backup, is_alternative in picks:
                role = "primary" if is_primary else "backup" if is_backup else "alternative"
                db.add(TaskAssignment(
                    task_id=task.id, employee_id=candidate.employee_id,
                    is_primary=is_primary, is_backup=is_backup, is_alternative=is_alternative,
                    status="PROPOSED", score=candidate.final_score,
                    reason=f"Rank {candidate.rank} candidate ({role}); "
                           f"{candidate.tie_break_reason or 'selected by deterministic score.'}",
                ))

    if persist:
        db.commit()

    return {
        "project_id": project_id,
        "task_count": len(tasks),
        "assigned_count": len(assignments_out),
        "unassignable_count": len(no_eligible_out),
        "assignments": assignments_out,
        "no_eligible_resource": no_eligible_out,
        "persisted": persist,
    }
