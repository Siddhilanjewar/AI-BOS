import datetime as dt

import pytest

from app.db.seed import seed_employees
from app.models.employee import Employee, EmployeeSkill
from app.models.execution import ProjectTask, TaskAssignment
from app.models.project import Project
from app.services.raci_engine import generate_raci_for_project


def _next_monday(d: dt.date) -> dt.date:
    while d.weekday() != 0:
        d += dt.timedelta(days=1)
    return d


MONDAY = _next_monday(dt.date(2026, 1, 1))
TUESDAY = MONDAY + dt.timedelta(days=1)

# Distinct from the pools used in test_resource_optimizer.py and
# test_resource_optimizer_api.py -- see those files for why these need to be
# semantically unrelated real words rather than "skill-<n>" style tokens
# (verified pairwise similarity < 0.5 across all these files' pools).
_SKILL_POOL = [
    "Locksmithing", "Winemaking", "Blacksmithing", "Ventriloquism",
    "Papermaking", "Beadwork", "Upholstery", "Clockmaking", "Bookbinding",
    "Ice Sculpting", "Kite Making", "Marbling",
]
_skill_idx = {"i": 0}
_next_id = {"n": 0}


def _unique_skill() -> str:
    idx = _skill_idx["i"]
    _skill_idx["i"] += 1
    if idx >= len(_SKILL_POOL):
        raise RuntimeError("skill pool exhausted -- add more entries to _SKILL_POOL")
    return _SKILL_POOL[idx]


def _strong_skill(name: str) -> dict:
    return dict(skill_name=name, proficiency="EXPERT", years_experience=6.0,
                last_used_date=dt.date.today(), project_count=5)


def _employee(db_session, *, role="Backend Developer", skills=None) -> Employee:
    # Ensure the real seeded roster exists first (idempotent, no-op if
    # already seeded) -- otherwise adding a raw employee here would trip
    # seed_employees' "already seeded, skip" guard for any test file that
    # runs after this one and expects the real roster (see the same fix in
    # test_resource_calendar.py, Phase 6).
    seed_employees(db_session)
    _next_id["n"] += 1
    e = Employee(
        id=f"ZRACI{_next_id['n']}", name=f"Employee {_next_id['n']}", role=role, department="Engineering",
        join_date=dt.date(2020, 1, 1), available_hours_per_week=40.0,
    )
    db_session.add(e)
    db_session.commit()
    for s in (skills or []):
        db_session.add(EmployeeSkill(employee_id=e.id, **s))
    db_session.commit()
    return e


def _project(db_session) -> Project:
    p = Project(name="RACI Engine Test", status="UPLOADED", start_date=MONDAY)
    db_session.add(p)
    db_session.commit()
    return p


def _task(db_session, project_id, code, *, skill, start=MONDAY, end=MONDAY, hours=8.0) -> ProjectTask:
    t = ProjectTask(
        project_id=project_id, task_code=code, name=code, estimated_hours=hours,
        required_skills_json=[skill], planned_start=start, planned_end=end,
    )
    db_session.add(t)
    db_session.commit()
    return t


def _primary_assignment(db_session, task_id, employee_id, status="PROPOSED") -> TaskAssignment:
    a = TaskAssignment(task_id=task_id, employee_id=employee_id, is_primary=True, status=status, score=90.0)
    db_session.add(a)
    db_session.commit()
    return a


def test_generate_raci_requires_tasks(db_session):
    project = _project(db_session)
    with pytest.raises(ValueError, match="no tasks"):
        generate_raci_for_project(db_session, project.id)


def test_generate_raci_requires_primary_assignment(db_session):
    skill = _unique_skill()
    project = _project(db_session)
    _task(db_session, project.id, "T1", skill=skill)
    with pytest.raises(ValueError, match="primary assignment"):
        generate_raci_for_project(db_session, project.id)


def test_generate_raci_responsible_matches_primary_assignment(db_session):
    skill = _unique_skill()
    project = _project(db_session)
    task = _task(db_session, project.id, "T1", skill=skill)
    responsible = _employee(db_session, skills=[_strong_skill(skill)])
    _primary_assignment(db_session, task.id, responsible.id)

    result = generate_raci_for_project(db_session, project.id)
    r_entries = [e for e in result["raci_matrix"] if e["raci_role"] == "R"]
    assert len(r_entries) == 1
    assert r_entries[0]["employee_id"] == responsible.id


def test_generate_raci_accountable_is_designated_pm_when_eligible(db_session):
    skill = _unique_skill()
    project = _project(db_session)
    task = _task(db_session, project.id, "T1", skill=skill)
    responsible = _employee(db_session, skills=[_strong_skill(skill)])
    pm = _employee(db_session, role="Project Manager", skills=[_strong_skill(skill)])
    _primary_assignment(db_session, task.id, responsible.id)

    result = generate_raci_for_project(db_session, project.id)
    a_entries = [e for e in result["raci_matrix"] if e["raci_role"] == "A"]
    assert len(a_entries) == 1
    assert a_entries[0]["employee_id"] == pm.id
    # accountable_default is company-wide informational metadata (may be a
    # different real PM in a shared DB) -- the per-task pick above is what matters


def test_generate_raci_accountable_falls_back_when_no_pm_eligible(db_session):
    skill = _unique_skill()
    project = _project(db_session)
    task = _task(db_session, project.id, "T1", skill=skill)
    responsible = _employee(db_session, skills=[_strong_skill(skill)])
    second_best = _employee(db_session, skills=[_strong_skill(skill)])
    pm = _employee(db_session, role="Project Manager", skills=[])  # lacks the skill -> ineligible for this task
    _primary_assignment(db_session, task.id, responsible.id)

    result = generate_raci_for_project(db_session, project.id)
    a_entries = [e for e in result["raci_matrix"] if e["raci_role"] == "A"]
    assert len(a_entries) == 1
    assert a_entries[0]["employee_id"] == second_best.id
    assert a_entries[0]["employee_id"] != pm.id


def test_generate_raci_consulted_from_high_skill_match(db_session):
    skill = _unique_skill()
    project = _project(db_session)
    task = _task(db_session, project.id, "T1", skill=skill)
    responsible = _employee(db_session, skills=[_strong_skill(skill)])
    pm = _employee(db_session, role="Project Manager", skills=[_strong_skill(skill)])
    consulted_candidate = _employee(db_session, skills=[_strong_skill(skill)])
    _primary_assignment(db_session, task.id, responsible.id)

    result = generate_raci_for_project(db_session, project.id)
    c_entries = [e for e in result["raci_matrix"] if e["raci_role"] == "C"]
    a_entries = [e for e in result["raci_matrix"] if e["raci_role"] == "A"]
    assert a_entries[0]["employee_id"] == pm.id
    assert any(e["employee_id"] == consulted_candidate.id for e in c_entries)


def test_generate_raci_informed_carries_over_from_other_tasks(db_session):
    skill1 = _unique_skill()
    skill2 = _unique_skill()
    project = _project(db_session)
    task1 = _task(db_session, project.id, "T1", skill=skill1)
    task2 = _task(db_session, project.id, "T2", skill=skill2, start=TUESDAY, end=TUESDAY)

    r1 = _employee(db_session, skills=[_strong_skill(skill1)])
    r2 = _employee(db_session, skills=[_strong_skill(skill2)])
    _primary_assignment(db_session, task1.id, r1.id)
    _primary_assignment(db_session, task2.id, r2.id)

    result = generate_raci_for_project(db_session, project.id)
    task2_informed = [e for e in result["raci_matrix"] if e["task_id"] == task2.id and e["raci_role"] == "I"]
    assert any(e["employee_id"] == r1.id for e in task2_informed)


def test_generate_raci_never_touches_confirmed_primary(db_session):
    skill = _unique_skill()
    project = _project(db_session)
    task = _task(db_session, project.id, "T1", skill=skill)
    responsible = _employee(db_session, skills=[_strong_skill(skill)])
    confirmed = _primary_assignment(db_session, task.id, responsible.id, status="CONFIRMED")

    result = generate_raci_for_project(db_session, project.id)
    r_entries = [e for e in result["raci_matrix"] if e["raci_role"] == "R"]
    assert r_entries[0]["employee_id"] == responsible.id

    db_session.refresh(confirmed)
    assert confirmed.raci_role is None
    assert confirmed.status == "CONFIRMED"


def test_generate_raci_dry_run_does_not_persist(db_session):
    skill = _unique_skill()
    project = _project(db_session)
    task = _task(db_session, project.id, "T1", skill=skill)
    responsible = _employee(db_session, skills=[_strong_skill(skill)])
    _primary_assignment(db_session, task.id, responsible.id)

    result = generate_raci_for_project(db_session, project.id, persist=False)
    assert result["persisted"] is False

    rows = db_session.query(TaskAssignment).filter(TaskAssignment.task_id == task.id).all()
    assert len(rows) == 1
    assert rows[0].raci_role is None


def test_generate_raci_idempotent_on_rerun(db_session):
    skill = _unique_skill()
    project = _project(db_session)
    task = _task(db_session, project.id, "T1", skill=skill)
    responsible = _employee(db_session, skills=[_strong_skill(skill)])
    _employee(db_session, role="Project Manager", skills=[_strong_skill(skill)])
    _employee(db_session, skills=[_strong_skill(skill)])
    _primary_assignment(db_session, task.id, responsible.id)

    generate_raci_for_project(db_session, project.id)
    count_after_first = db_session.query(TaskAssignment).filter(TaskAssignment.task_id == task.id).count()

    generate_raci_for_project(db_session, project.id)
    count_after_second = db_session.query(TaskAssignment).filter(TaskAssignment.task_id == task.id).count()

    assert count_after_first == count_after_second
