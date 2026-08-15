import datetime as dt

import pytest

from app.db.seed import seed_employees
from app.models.employee import Employee, EmployeeSkill
from app.models.execution import ProjectTask, TaskAssignment
from app.models.project import Project
from app.services.resource_optimizer import (
    evaluate_task_candidates,
    optimize_project_assignments,
    summarize_no_eligible_resource,
)


def _next_monday(d: dt.date) -> dt.date:
    while d.weekday() != 0:
        d += dt.timedelta(days=1)
    return d


MONDAY = _next_monday(dt.date(2026, 1, 1))
TUESDAY = MONDAY + dt.timedelta(days=1)
WEDNESDAY = MONDAY + dt.timedelta(days=2)

_next_id = {"n": 0}


# Each test gets its own skill name from this pool so employees created by
# EARLIER tests (which persist in the shared session-scoped SQLite DB -- see
# conftest.py) can never accidentally qualify as candidates for a LATER
# test's task. optimize_project_assignments correctly queries ALL active
# employees company-wide (as it must in production), so cross-test isolation
# has to come from the test data, not from narrowing the query.
#
# These are real, semantically UNRELATED words -- NOT "skill-<uuid>" style
# tokens: verified those false-positive-match each other (0.77 cosine
# similarity, comfortably over the 0.55 semantic-match threshold) purely
# because they share a "skill-" prefix and similar character structure, even
# though they're logically distinct strings. Unrelated real words embed far
# enough apart (all pairs below checked <0.4) to avoid that trap.
_SKILL_NAME_POOL = [
    "Quantum Cryptography", "Falconry", "Origami Engineering", "Beekeeping",
    "Cartography", "Mycology", "Volcanology", "Puppetry",
    "Speleology", "Glassblowing", "Cheese Aging", "Astrophotography",
]
_skill_pool_index = {"i": 0}


def _unique_skill_name() -> str:
    idx = _skill_pool_index["i"]
    _skill_pool_index["i"] += 1
    if idx >= len(_SKILL_NAME_POOL):
        raise RuntimeError("skill name pool exhausted -- add more entries to _SKILL_NAME_POOL")
    return _SKILL_NAME_POOL[idx]


def _employee(db_session, *, role="Backend Developer", skills=None, join_date=dt.date(2020, 1, 1)) -> Employee:
    # Ensure the real seeded roster exists first (idempotent, no-op if
    # already seeded) -- otherwise adding a raw employee here would trip
    # seed_employees' "already seeded, skip" guard for any test file that
    # runs after this one and expects the real roster (see the same fix in
    # test_resource_calendar.py, Phase 6).
    seed_employees(db_session)
    _next_id["n"] += 1
    e = Employee(
        id=f"ZOPT{_next_id['n']}", name=f"Employee {_next_id['n']}", role=role, department="Engineering",
        join_date=join_date, available_hours_per_week=40.0,
    )
    db_session.add(e)
    db_session.commit()
    for s in (skills or []):
        db_session.add(EmployeeSkill(employee_id=e.id, **s))
    db_session.commit()
    return e


def _project(db_session) -> Project:
    p = Project(name="Resource Optimizer Test", status="UPLOADED", start_date=MONDAY)
    db_session.add(p)
    db_session.commit()
    return p


def _task(db_session, project_id, code, *, hours=8.0, required_skills=None, start=MONDAY, end=MONDAY, is_critical=False, priority="MEDIUM") -> ProjectTask:
    t = ProjectTask(
        project_id=project_id, task_code=code, name=code, estimated_hours=hours,
        required_skills_json=required_skills or [], planned_start=start, planned_end=end,
        is_critical=is_critical, priority=priority,
    )
    db_session.add(t)
    db_session.commit()
    return t


def _strong_skill(skill_name: str) -> dict:
    return dict(skill_name=skill_name, proficiency="EXPERT", years_experience=6.0,
                last_used_date=dt.date.today(), project_count=5)


# --- evaluate_task_candidates ------------------------------------------------

def test_evaluate_task_candidates_ranks_eligible_and_excludes_ineligible(db_session):
    skill = _unique_skill_name()
    project = _project(db_session)
    task = _task(db_session, project.id, "T1", required_skills=[skill])

    strong = _employee(db_session, skills=[_strong_skill(skill)])
    unqualified = _employee(db_session, role="Designer", skills=[])

    evaluation = evaluate_task_candidates(db_session, task, [strong, unqualified])

    assert evaluation["no_eligible_resource"] is False
    ranked_ids = [r.employee_id for r in evaluation["ranked"]]
    assert ranked_ids == [strong.id]
    assert any(c["employee_id"] == unqualified.id for c in evaluation["ineligible"])


def test_evaluate_task_candidates_no_eligible_resource_when_nobody_qualifies(db_session):
    skill = _unique_skill_name()
    project = _project(db_session)
    task = _task(db_session, project.id, "T1", required_skills=[skill])
    unqualified = _employee(db_session, skills=[])

    evaluation = evaluate_task_candidates(db_session, task, [unqualified])
    assert evaluation["no_eligible_resource"] is True

    summary = summarize_no_eligible_resource(evaluation["ineligible"])
    assert skill in summary["missing_skills"]
    assert summary["recommended_actions"]


# --- optimize_project_assignments -------------------------------------------

def test_optimize_project_assignments_persists_proposed_assignments(db_session):
    skill = _unique_skill_name()
    project = _project(db_session)
    task = _task(db_session, project.id, "T1", required_skills=[skill])
    strong = _employee(db_session, skills=[_strong_skill(skill)])
    _employee(db_session, role="Designer", skills=[])  # unqualified, ignored

    result = optimize_project_assignments(db_session, project.id)

    assert result["assigned_count"] == 1
    assert result["unassignable_count"] == 0
    assert result["assignments"][0]["primary"] == strong.id

    assignments = db_session.query(TaskAssignment).filter(TaskAssignment.task_id == task.id).all()
    assert len(assignments) == 1
    assert assignments[0].is_primary is True
    assert assignments[0].status == "PROPOSED"
    assert assignments[0].employee_id == strong.id


def test_optimize_project_assignments_dry_run_does_not_persist(db_session):
    skill = _unique_skill_name()
    project = _project(db_session)
    task = _task(db_session, project.id, "T1", required_skills=[skill])
    _employee(db_session, skills=[_strong_skill(skill)])

    result = optimize_project_assignments(db_session, project.id, persist=False)
    assert result["persisted"] is False
    assert db_session.query(TaskAssignment).filter(TaskAssignment.task_id == task.id).count() == 0


def test_optimize_project_assignments_never_touches_confirmed_assignments(db_session):
    skill = _unique_skill_name()
    project = _project(db_session)
    task = _task(db_session, project.id, "T1", required_skills=[skill])
    strong = _employee(db_session, skills=[_strong_skill(skill)])
    _employee(db_session, skills=[_strong_skill(skill)])

    confirmed = TaskAssignment(task_id=task.id, employee_id=strong.id, is_primary=True, status="CONFIRMED")
    db_session.add(confirmed)
    db_session.commit()

    result = optimize_project_assignments(db_session, project.id)

    # the task already has a CONFIRMED primary -> optimizer must skip it entirely
    assert result["assigned_count"] == 0
    assert result["unassignable_count"] == 0
    remaining = db_session.query(TaskAssignment).filter(TaskAssignment.task_id == task.id).all()
    assert len(remaining) == 1
    assert remaining[0].id == confirmed.id
    assert remaining[0].status == "CONFIRMED"


def test_optimize_project_assignments_capacity_ledger_prevents_double_booking(db_session):
    skill = _unique_skill_name()
    project = _project(db_session)
    # both tasks need the same single day, full capacity, same skill -- only
    # one eligible candidate exists, so only one of the two tasks can be filled
    _task(db_session, project.id, "T1", required_skills=[skill], is_critical=True)
    _task(db_session, project.id, "T2", required_skills=[skill], is_critical=False)
    strong = _employee(db_session, skills=[_strong_skill(skill)])
    _employee(db_session, role="Designer", skills=[])  # always ineligible

    result = optimize_project_assignments(db_session, project.id)

    assert result["assigned_count"] == 1
    assert result["unassignable_count"] == 1
    # the critical task is processed first and wins the only available capacity
    assert result["assignments"][0]["task_code"] == "T1"
    assert result["assignments"][0]["primary"] == strong.id
    assert result["no_eligible_resource"][0]["task_code"] == "T2"
    assert result["no_eligible_resource"][0]["availability_issue"] is True


def test_optimize_project_assignments_respects_assignment_limit(db_session):
    skill = _unique_skill_name()
    project = _project(db_session)
    # 3 non-overlapping tasks, all only solvable (on skill) by the same
    # candidate -- default MAX_RESPONSIBLE_ACTIVITIES_PER_EMPLOYEE is 2, so
    # the 3rd task must NOT get them as primary again.
    _task(db_session, project.id, "T1", required_skills=[skill], start=MONDAY, end=MONDAY)
    _task(db_session, project.id, "T2", required_skills=[skill], start=TUESDAY, end=TUESDAY)
    _task(db_session, project.id, "T3", required_skills=[skill], start=WEDNESDAY, end=WEDNESDAY)
    strong = _employee(db_session, skills=[_strong_skill(skill)])
    _employee(db_session, role="Designer", skills=[])

    result = optimize_project_assignments(db_session, project.id)

    assert result["assigned_count"] == 2
    assert result["unassignable_count"] == 1
    assigned_codes = {a["task_code"] for a in result["assignments"]}
    assert assigned_codes == {"T1", "T2"}
    assert all(a["primary"] == strong.id for a in result["assignments"])
    assert result["no_eligible_resource"][0]["task_code"] == "T3"
    assert result["no_eligible_resource"][0]["capacity_issue"] is True


def test_optimize_project_assignments_requires_scheduled_tasks(db_session):
    skill = _unique_skill_name()
    project = _project(db_session)
    unscheduled = ProjectTask(project_id=project.id, task_code="T1", name="T1", estimated_hours=8, required_skills_json=[skill])
    db_session.add(unscheduled)
    db_session.commit()

    with pytest.raises(ValueError, match="planned schedule"):
        optimize_project_assignments(db_session, project.id)
