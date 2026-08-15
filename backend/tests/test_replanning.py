import datetime as dt

import pytest

from app.db.seed import seed_employees
from app.models.employee import Employee, EmployeeSkill
from app.models.execution import ManagerApproval, ProjectSchedule, ProjectTask, TaskAssignment, TaskDependency
from app.models.project import Project
from app.services.critical_path import generate_critical_path
from app.services.replanning import replan_project
from app.services.scheduler import generate_schedule


def _next_monday(d: dt.date) -> dt.date:
    while d.weekday() != 0:
        d += dt.timedelta(days=1)
    return d


MONDAY = _next_monday(dt.date(2026, 1, 1))

_next_id = {"n": 0}

# Real, semantically UNRELATED words distinct from every other test file's
# skill pool (see test_resource_optimizer.py for why "skill-<n>"-style tokens
# false-positive-match each other on the semantic matcher).
_SKILL_POOL = ["Marquetry", "Tightrope Walking", "Alpaca Shearing", "Kombucha Brewing"]
_skill_idx = {"i": 0}


def _unique_skill() -> str:
    idx = _skill_idx["i"]
    _skill_idx["i"] += 1
    return _SKILL_POOL[idx]


def _strong_skill(name: str) -> dict:
    return dict(skill_name=name, proficiency="EXPERT", years_experience=6.0, last_used_date=dt.date.today(), project_count=5)


def _employee(db_session, *, skills=None) -> Employee:
    seed_employees(db_session)
    _next_id["n"] += 1
    e = Employee(
        id=f"ZREPL{_next_id['n']}", name=f"Employee {_next_id['n']}", role="Developer", department="Engineering",
        join_date=dt.date(2020, 1, 1), available_hours_per_week=40.0,
    )
    db_session.add(e)
    db_session.commit()
    for s in (skills or []):
        db_session.add(EmployeeSkill(employee_id=e.id, **s))
    db_session.commit()
    return e


def _project(db_session) -> Project:
    p = Project(name="Replanning Test", status="UPLOADED", start_date=MONDAY)
    db_session.add(p)
    db_session.commit()
    return p


def _task(db_session, project_id, code, hours) -> ProjectTask:
    t = ProjectTask(project_id=project_id, task_code=code, name=code, estimated_hours=hours, remaining_hours=hours)
    db_session.add(t)
    db_session.commit()
    return t


def _dep(db_session, pred_id, succ_id, dep_type="FS") -> TaskDependency:
    d = TaskDependency(predecessor_task_id=pred_id, successor_task_id=succ_id, dependency_type=dep_type)
    db_session.add(d)
    db_session.commit()
    return d


def _diamond_with_slack(db_session, project_id):
    """A(5d) -> B(3d) -> F(1d)  [critical chain, 9 working days total]
    A(5d) -> C(1d) -> E(1d)    [C/E chain, 7 working days total -> 2 days / 16h slack]
    Schedules + computes critical path so is_critical/slack_hours are real."""
    a = _task(db_session, project_id, "A", 40)
    b = _task(db_session, project_id, "B", 24)
    f = _task(db_session, project_id, "F", 8)
    c = _task(db_session, project_id, "C", 8)
    e = _task(db_session, project_id, "E", 8)
    _dep(db_session, a.id, b.id)
    _dep(db_session, b.id, f.id)
    _dep(db_session, a.id, c.id)
    _dep(db_session, c.id, e.id)

    generate_schedule(db_session, project_id)
    generate_critical_path(db_session, project_id)
    for t in (a, b, f, c, e):
        db_session.refresh(t)
    return {"A": a, "B": b, "F": f, "C": c, "E": e}


# --- no-op replan ---------------------------------------------------------------

def test_replan_requires_tasks(db_session):
    project = _project(db_session)
    with pytest.raises(ValueError, match="no tasks"):
        replan_project(db_session, project.id)


def test_replan_with_nothing_changed_is_a_noop(db_session):
    project = _project(db_session)
    _diamond_with_slack(db_session, project.id)

    result = replan_project(db_session, project.id)

    assert result["schedule_changed"] is False
    assert result["threatens_schedule"] is False
    assert result["impacts"] == []
    assert result["reallocation_recommendations"] == []


# --- slack absorbs a delay -------------------------------------------------------

def test_delay_within_slack_shows_impact_but_does_not_threaten(db_session):
    project = _project(db_session)
    tasks = _diamond_with_slack(db_session, project.id)
    c = tasks["C"]

    # C has ~2 working days of slack; delay its finish by 1 working day --
    # E (its successor) shifts, but E is not critical and the project's
    # overall finish (driven by F) is untouched.
    c.actual_end = c.planned_end + dt.timedelta(days=1)
    if c.actual_end.weekday() >= 5:
        c.actual_end += dt.timedelta(days=2)
    db_session.commit()

    result = replan_project(db_session, project.id)

    assert result["schedule_changed"] is True
    shifted_codes = {i["task_code"] for i in result["impacts"]}
    assert "E" in shifted_codes
    e_impact = next(i for i in result["impacts"] if i["task_code"] == "E")
    assert e_impact["direction"] == "DELAYED"
    assert e_impact["is_critical"] is False

    assert result["threatened_impacts"] == []
    assert result["threatens_schedule"] is False
    assert result["reallocation_recommendations"] == []
    assert result["project_end_shift_working_days"] in (0, None)


# --- a critical-path delay threatens the schedule --------------------------------

def test_critical_delay_shifts_downstream_and_threatens_schedule(db_session):
    project = _project(db_session)
    tasks = _diamond_with_slack(db_session, project.id)
    b = tasks["B"]

    b.actual_end = b.planned_end + dt.timedelta(days=1)
    if b.actual_end.weekday() >= 5:
        b.actual_end += dt.timedelta(days=2)
    db_session.commit()

    result = replan_project(db_session, project.id)

    assert result["schedule_changed"] is True
    f_impact = next(i for i in result["impacts"] if i["task_code"] == "F")
    assert f_impact["direction"] == "DELAYED"
    assert f_impact["is_critical"] is True

    assert result["threatens_schedule"] is True
    assert any(i["task_code"] == "F" for i in result["threatened_impacts"])
    assert result["project_end_shift_working_days"] == 1


def test_replan_creates_a_new_schedule_version(db_session):
    project = _project(db_session)
    tasks = _diamond_with_slack(db_session, project.id)
    b = tasks["B"]
    b.actual_end = b.planned_end + dt.timedelta(days=1)
    if b.actual_end.weekday() >= 5:
        b.actual_end += dt.timedelta(days=2)
    db_session.commit()

    result = replan_project(db_session, project.id)

    versions = (
        db_session.query(ProjectSchedule)
        .filter(ProjectSchedule.project_id == project.id)
        .order_by(ProjectSchedule.version.asc())
        .all()
    )
    assert len(versions) == 2
    assert versions[0].is_current is False
    assert versions[1].is_current is True
    assert versions[1].version == result["schedule_version"]


def test_replan_dry_run_does_not_persist(db_session):
    project = _project(db_session)
    tasks = _diamond_with_slack(db_session, project.id)
    b, f = tasks["B"], tasks["F"]
    original_f_planned_end = f.planned_end
    b.actual_end = b.planned_end + dt.timedelta(days=1)
    if b.actual_end.weekday() >= 5:
        b.actual_end += dt.timedelta(days=2)
    db_session.commit()

    result = replan_project(db_session, project.id, persist=False)

    assert result["persisted"] is False
    assert result["threatens_schedule"] is True
    # the diff was still computed correctly even though nothing was written
    f_impact = next(i for i in result["impacts"] if i["task_code"] == "F")
    assert f_impact["new_planned_end"] != original_f_planned_end.isoformat()

    versions = db_session.query(ProjectSchedule).filter(ProjectSchedule.project_id == project.id).count()
    assert versions == 1  # only the original schedule from _diamond_with_slack setup
    assert db_session.query(ManagerApproval).filter(ManagerApproval.project_id == project.id).count() == 0

    db_session.refresh(f)
    # F's planned dates were NOT overwritten by the dry run
    assert f.planned_end == original_f_planned_end


# --- reallocation recommendations ------------------------------------------------

def test_reallocation_recommended_when_confirmed_primary_becomes_ineligible(db_session):
    project = _project(db_session)
    tasks = _diamond_with_slack(db_session, project.id)
    b, f = tasks["B"], tasks["F"]

    skill = _unique_skill()
    f.required_skills_json = [skill]
    db_session.commit()

    bad_primary = _employee(db_session)  # no matching skill -> ineligible for F
    good_alternative = _employee(db_session, skills=[_strong_skill(skill)])
    db_session.add(TaskAssignment(task_id=f.id, employee_id=bad_primary.id, is_primary=True, status="CONFIRMED"))
    db_session.commit()

    b.actual_end = b.planned_end + dt.timedelta(days=1)
    if b.actual_end.weekday() >= 5:
        b.actual_end += dt.timedelta(days=2)
    db_session.commit()

    result = replan_project(db_session, project.id)

    assert len(result["reallocation_recommendations"]) == 1
    rec = result["reallocation_recommendations"][0]
    assert rec["task_id"] == f.id
    assert rec["current_employee_id"] == bad_primary.id
    assert rec["recommended_employee_id"] == good_alternative.id
    assert rec["current_eligible"] is False

    approvals = db_session.query(ManagerApproval).filter(ManagerApproval.project_id == project.id).all()
    assert len(approvals) == 1
    assert approvals[0].approval_type == "REALLOCATION_APPROVAL"
    assert approvals[0].status == "PROPOSED"
    assert approvals[0].task_assignment_id is not None

    # The CONFIRMED assignment itself is never touched -- only proposed.
    db_session.refresh(bad_primary)
    confirmed = (
        db_session.query(TaskAssignment)
        .filter(TaskAssignment.task_id == f.id, TaskAssignment.status == "CONFIRMED")
        .one()
    )
    assert confirmed.employee_id == bad_primary.id


def test_no_reallocation_when_confirmed_primary_is_still_the_best_candidate(db_session):
    project = _project(db_session)
    tasks = _diamond_with_slack(db_session, project.id)
    b, f = tasks["B"], tasks["F"]

    skill = _unique_skill()
    f.required_skills_json = [skill]
    db_session.commit()

    good_primary = _employee(db_session, skills=[_strong_skill(skill)])
    db_session.add(TaskAssignment(task_id=f.id, employee_id=good_primary.id, is_primary=True, status="CONFIRMED"))
    db_session.commit()

    b.actual_end = b.planned_end + dt.timedelta(days=1)
    if b.actual_end.weekday() >= 5:
        b.actual_end += dt.timedelta(days=2)
    db_session.commit()

    result = replan_project(db_session, project.id)

    assert result["threatens_schedule"] is True
    assert result["reallocation_recommendations"] == []
    assert db_session.query(ManagerApproval).filter(ManagerApproval.project_id == project.id).count() == 0
