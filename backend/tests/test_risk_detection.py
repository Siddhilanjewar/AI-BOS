import datetime as dt

from app.db.seed import seed_employees
from app.models.employee import Employee, EmployeeSkill
from app.models.execution import ProjectEvent, ProjectRisk, ProjectTask, TaskAssignment, TaskDependency
from app.models.project import Project
from app.services.risk_detection import detect_project_risks


def _next_monday(d: dt.date) -> dt.date:
    while d.weekday() != 0:
        d += dt.timedelta(days=1)
    return d


MONDAY = _next_monday(dt.date(2026, 1, 1))
TUESDAY = MONDAY + dt.timedelta(days=1)
FRIDAY = MONDAY + dt.timedelta(days=4)
NEXT_MONDAY = MONDAY + dt.timedelta(days=7)

_next_id = {"n": 0}

# Distinct from every other test file's skill-word pool (see
# test_resource_optimizer.py for why: must be semantically UNRELATED real
# words, not "skill-<n>" tokens, or the semantic matcher false-positives).
_SKILL_POOL = ["Fern Taxonomy", "Yodeling", "Stilt Walking", "Calligraphy Inks"]
_skill_idx = {"i": 0}


def _unique_skill() -> str:
    idx = _skill_idx["i"]
    _skill_idx["i"] += 1
    return _SKILL_POOL[idx]


def _strong_skill(name: str) -> dict:
    return dict(skill_name=name, proficiency="EXPERT", years_experience=6.0, last_used_date=dt.date.today(), project_count=5)


def _employee(db_session, *, skills=None, hours_per_week=40.0) -> Employee:
    seed_employees(db_session)
    _next_id["n"] += 1
    e = Employee(
        id=f"ZRISK{_next_id['n']}", name=f"Employee {_next_id['n']}", role="Developer", department="Engineering",
        join_date=dt.date(2020, 1, 1), available_hours_per_week=hours_per_week,
    )
    db_session.add(e)
    db_session.commit()
    for s in (skills or []):
        db_session.add(EmployeeSkill(employee_id=e.id, **s))
    db_session.commit()
    return e


def _project(db_session, *, start_date=MONDAY, end_date=None) -> Project:
    p = Project(name="Risk Detection Test", status="UPLOADED", start_date=start_date, end_date=end_date)
    db_session.add(p)
    db_session.commit()
    return p


def _task(db_session, project_id, code, *, status="NOT_STARTED", is_critical=False,
          planned_start=MONDAY, planned_end=FRIDAY, hours=40.0, progress=0.0, actual_end=None) -> ProjectTask:
    t = ProjectTask(
        project_id=project_id, task_code=code, name=code, estimated_hours=hours, remaining_hours=hours,
        status=status, is_critical=is_critical, planned_start=planned_start, planned_end=planned_end,
        progress_percentage=progress, actual_end=actual_end,
    )
    db_session.add(t)
    db_session.commit()
    return t


# --- task-level risk rules ----------------------------------------------------

def test_detect_blocked_task_risk(db_session):
    project = _project(db_session)
    task = _task(db_session, project.id, "T1", status="BLOCKED")

    result = detect_project_risks(db_session, project.id, as_of=MONDAY)
    blocked = [r for r in result["risks"] if r["risk_type"] == "BLOCKED_TASK"]
    assert len(blocked) == 1
    assert blocked[0]["task_id"] == task.id
    assert result["health"]["status"] == "BLOCKED"


def test_detect_delayed_critical_task_produces_deadline_and_critical_path_risks(db_session):
    project = _project(db_session)
    task = _task(db_session, project.id, "T1", status="DELAYED", is_critical=True)

    result = detect_project_risks(db_session, project.id, as_of=NEXT_MONDAY)
    types = {r["risk_type"] for r in result["risks"] if r["task_id"] == task.id}
    assert "DEADLINE" in types
    assert "CRITICAL_PATH" in types
    assert result["health"]["status"] == "DELAYED"


def test_detect_at_risk_noncritical_task_is_medium_severity(db_session):
    project = _project(db_session)
    task = _task(db_session, project.id, "T1", status="AT_RISK")

    result = detect_project_risks(db_session, project.id, as_of=MONDAY)
    deadline_risks = [r for r in result["risks"] if r["risk_type"] == "DEADLINE" and r["task_id"] == task.id]
    assert len(deadline_risks) == 1
    assert deadline_risks[0]["severity"] == "MEDIUM"
    assert result["health"]["status"] == "AT_RISK"


def test_detect_dependency_risk(db_session):
    project = _project(db_session)
    predecessor = _task(db_session, project.id, "T1", status="IN_PROGRESS")
    successor = _task(db_session, project.id, "T2", status="NOT_STARTED", planned_start=MONDAY)
    db_session.add(TaskDependency(predecessor_task_id=predecessor.id, successor_task_id=successor.id))
    db_session.commit()

    result = detect_project_risks(db_session, project.id, as_of=TUESDAY)
    dep_risks = [r for r in result["risks"] if r["risk_type"] == "DEPENDENCY"]
    assert len(dep_risks) == 1
    assert dep_risks[0]["task_id"] == successor.id


def test_detect_skill_gap_risk(db_session):
    skill = _unique_skill()
    project = _project(db_session)
    task = _task(db_session, project.id, "T1", planned_start=MONDAY)
    task.required_skills_json = [skill]
    db_session.commit()

    result = detect_project_risks(db_session, project.id, as_of=MONDAY)
    skill_gap = [r for r in result["risks"] if r["risk_type"] == "SKILL_GAP" and r["task_id"] == task.id]
    assert len(skill_gap) == 1
    assert skill in skill_gap[0]["recommended_action"] or "eligible" in skill_gap[0]["reason"].lower()


def test_detect_resource_risk_when_eligible_but_unassigned(db_session):
    skill = _unique_skill()
    project = _project(db_session)
    task = _task(db_session, project.id, "T1", planned_start=MONDAY)
    task.required_skills_json = [skill]
    db_session.commit()
    _employee(db_session, skills=[_strong_skill(skill)])

    result = detect_project_risks(db_session, project.id, as_of=MONDAY)
    resource_risks = [r for r in result["risks"] if r["risk_type"] == "RESOURCE" and r["task_id"] == task.id]
    assert len(resource_risks) == 1


def test_no_risk_for_far_future_unassigned_task(db_session):
    project = _project(db_session)
    _task(db_session, project.id, "T1", planned_start=NEXT_MONDAY + dt.timedelta(days=60))
    result = detect_project_risks(db_session, project.id, as_of=MONDAY)
    assert result["risks"] == []


# --- employee-level workload risk ----------------------------------------------

def test_detect_workload_risk_for_overallocated_employee(db_session):
    project = _project(db_session)
    employee = _employee(db_session, hours_per_week=8.0)  # ~1.6h/day
    task = _task(db_session, project.id, "T1", hours=40, planned_start=MONDAY, planned_end=MONDAY)
    db_session.add(TaskAssignment(task_id=task.id, employee_id=employee.id, is_primary=True, status="CONFIRMED"))
    db_session.commit()

    result = detect_project_risks(db_session, project.id, as_of=MONDAY)
    workload_risks = [r for r in result["risks"] if r["risk_type"] == "WORKLOAD" and r["employee_id"] == employee.id]
    assert len(workload_risks) == 1


# --- project-level deadline risk ------------------------------------------------

def test_detect_project_deadline_risk(db_session):
    project = _project(db_session, end_date=FRIDAY)
    task = _task(db_session, project.id, "T1", hours=200, planned_start=MONDAY, planned_end=FRIDAY)
    task.remaining_hours = 200.0
    db_session.commit()

    result = detect_project_risks(db_session, project.id, as_of=MONDAY)
    project_risks = [r for r in result["risks"] if r["risk_type"] == "DEADLINE" and r["task_id"] is None]
    assert len(project_risks) == 1
    assert project_risks[0]["severity"] == "CRITICAL"


# --- health rollup --------------------------------------------------------------

def test_health_completed_early(db_session):
    project = _project(db_session, end_date=NEXT_MONDAY)
    _task(db_session, project.id, "T1", status="COMPLETED", actual_end=FRIDAY)

    result = detect_project_risks(db_session, project.id, as_of=FRIDAY)
    assert result["health"]["status"] == "COMPLETED_EARLY"


# --- reconciliation: create / update / resolve ----------------------------------

def test_risk_reconciliation_create_update_resolve(db_session):
    project = _project(db_session)
    # far-future planned_start keeps this outside the RESOURCE-risk lookahead
    # window, isolating BLOCKED_TASK as the only risk this scenario produces
    far_future = NEXT_MONDAY + dt.timedelta(days=90)
    task = _task(db_session, project.id, "T1", status="BLOCKED", planned_start=far_future, planned_end=far_future + dt.timedelta(days=4))

    r1 = detect_project_risks(db_session, project.id, as_of=MONDAY)
    assert r1["created"] == 1
    assert r1["updated"] == 0

    r2 = detect_project_risks(db_session, project.id, as_of=MONDAY)
    assert r2["created"] == 0
    assert r2["updated"] == 1

    open_risks = db_session.query(ProjectRisk).filter(
        ProjectRisk.project_id == project.id, ProjectRisk.status != "RESOLVED"
    ).all()
    assert len(open_risks) == 1

    task.status = "IN_PROGRESS"
    db_session.commit()
    r3 = detect_project_risks(db_session, project.id, as_of=MONDAY)
    assert r3["resolved"] == 1

    resolved = db_session.query(ProjectRisk).filter(
        ProjectRisk.project_id == project.id, ProjectRisk.status == "RESOLVED"
    ).all()
    assert len(resolved) == 1


def test_detect_project_risks_dry_run_does_not_persist(db_session):
    project = _project(db_session)
    _task(db_session, project.id, "T1", status="BLOCKED")

    result = detect_project_risks(db_session, project.id, persist=False, as_of=MONDAY)
    assert result["persisted"] is False
    assert db_session.query(ProjectRisk).filter(ProjectRisk.project_id == project.id).count() == 0


def test_detect_project_risks_requires_tasks(db_session):
    project = _project(db_session)
    import pytest
    with pytest.raises(ValueError, match="no tasks"):
        detect_project_risks(db_session, project.id, as_of=MONDAY)


# --- project-level event transition gating --------------------------------------

def test_project_at_risk_event_not_duplicated_on_rerun(db_session):
    project = _project(db_session)
    _task(db_session, project.id, "T1", status="AT_RISK")

    detect_project_risks(db_session, project.id, as_of=MONDAY)
    detect_project_risks(db_session, project.id, as_of=MONDAY)

    events = db_session.query(ProjectEvent).filter(
        ProjectEvent.project_id == project.id, ProjectEvent.event_type == "PROJECT_AT_RISK"
    ).all()
    assert len(events) == 1
