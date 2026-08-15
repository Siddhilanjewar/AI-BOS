import datetime as dt

import pytest

from app.models.execution import ProjectSchedule, ProjectTask, TaskDependency
from app.models.project import Project
from app.services.critical_path import compute_critical_path, generate_critical_path
from app.services.scheduler import SchedulingError, generate_schedule


def _next_monday(d: dt.date) -> dt.date:
    while d.weekday() != 0:
        d += dt.timedelta(days=1)
    return d


MONDAY = _next_monday(dt.date(2026, 1, 1))
FRIDAY = MONDAY + dt.timedelta(days=4)


# --- compute_critical_path (pure, in-memory objects) ------------------------

def _project(start_date=MONDAY) -> Project:
    p = Project(name="CPM Test", status="UPLOADED", start_date=start_date)
    p.id = 1
    return p


def _task(id_, code, hours) -> ProjectTask:
    t = ProjectTask(project_id=1, task_code=code, name=code, estimated_hours=hours)
    t.id = id_
    return t


def _dep(pred_id, succ_id, dep_type="FS", lag_hours=0.0) -> TaskDependency:
    return TaskDependency(predecessor_task_id=pred_id, successor_task_id=succ_id, dependency_type=dep_type, lag_hours=lag_hours)


def test_compute_critical_path_diamond_marks_correct_chain_critical():
    # A(5d) -> B(3d) -> D(1d)   [critical chain: shares A, then a tighter 4-day tail]
    # A(5d) -> C(1d)            [dead-ends immediately -> has slack]
    a, b, c, d = _task(1, "A", 40), _task(2, "B", 24), _task(3, "C", 8), _task(4, "D", 8)
    deps = [_dep(1, 2), _dep(2, 4), _dep(1, 3)]

    cpm = compute_critical_path(_project(), [a, b, c, d], deps)

    assert cpm[1]["is_critical"] is True   # A
    assert cpm[2]["is_critical"] is True   # B
    assert cpm[4]["is_critical"] is True   # D
    assert cpm[3]["is_critical"] is False  # C

    assert cpm[1]["slack_hours"] == 0
    assert cpm[2]["slack_hours"] == 0
    assert cpm[4]["slack_hours"] == 0
    assert cpm[3]["slack_hours"] == pytest.approx(24.0)  # 3 working days of slack * 8h

    assert cpm[1]["early_start"] == MONDAY
    assert cpm[1]["early_finish"] == FRIDAY
    assert cpm[1]["late_start"] == MONDAY
    assert cpm[1]["late_finish"] == FRIDAY
    assert cpm[4]["early_finish"] == cpm[4]["late_finish"]


def test_compute_critical_path_simple_chain_all_critical():
    a, b = _task(1, "A", 40), _task(2, "B", 16)
    cpm = compute_critical_path(_project(), [a, b], [_dep(1, 2)])
    assert cpm[1]["is_critical"] is True
    assert cpm[2]["is_critical"] is True
    assert cpm[1]["slack_hours"] == 0
    assert cpm[2]["slack_hours"] == 0


def test_compute_critical_path_single_task_is_critical():
    a = _task(1, "A", 8)
    cpm = compute_critical_path(_project(), [a], [])
    assert cpm[1]["is_critical"] is True
    assert cpm[1]["slack_hours"] == 0


# --- generate_critical_path (persistence, DB-backed) ------------------------

def _make_project(db_session, start_date=MONDAY) -> Project:
    p = Project(name="CPM Service Test", status="UPLOADED", start_date=start_date)
    db_session.add(p)
    db_session.commit()
    return p


def _make_task(db_session, project_id, code, hours) -> ProjectTask:
    t = ProjectTask(project_id=project_id, task_code=code, name=code, estimated_hours=hours)
    db_session.add(t)
    db_session.commit()
    return t


def test_generate_critical_path_requires_schedule_first(db_session):
    project = _make_project(db_session)
    _make_task(db_session, project.id, "A", 8)
    with pytest.raises(ValueError, match="schedule"):
        generate_critical_path(db_session, project.id)


def test_generate_critical_path_persists(db_session):
    project = _make_project(db_session)
    a = _make_task(db_session, project.id, "A", 40)
    b = _make_task(db_session, project.id, "B", 24)
    c = _make_task(db_session, project.id, "C", 8)
    d = _make_task(db_session, project.id, "D", 8)
    db_session.add_all([
        TaskDependency(predecessor_task_id=a.id, successor_task_id=b.id),
        TaskDependency(predecessor_task_id=b.id, successor_task_id=d.id),
        TaskDependency(predecessor_task_id=a.id, successor_task_id=c.id),
    ])
    db_session.commit()

    generate_schedule(db_session, project.id)
    result = generate_critical_path(db_session, project.id)

    assert result["persisted"] is True
    assert set(result["critical_path"]) == {"A", "B", "D"}

    db_session.refresh(a)
    db_session.refresh(b)
    db_session.refresh(c)
    db_session.refresh(d)
    assert a.is_critical is True
    assert b.is_critical is True
    assert d.is_critical is True
    assert c.is_critical is False
    assert c.slack_hours == pytest.approx(24.0)

    schedule_row = (
        db_session.query(ProjectSchedule)
        .filter(ProjectSchedule.project_id == project.id, ProjectSchedule.is_current.is_(True))
        .one()
    )
    assert set(schedule_row.critical_path_json) == {"A", "B", "D"}


def test_generate_critical_path_dry_run_does_not_persist(db_session):
    project = _make_project(db_session)
    a = _make_task(db_session, project.id, "A", 8)
    generate_schedule(db_session, project.id)

    result = generate_critical_path(db_session, project.id, persist=False)
    assert result["persisted"] is False

    db_session.refresh(a)
    assert a.is_critical is False
    assert a.slack_hours is None


def test_generate_critical_path_rejects_cyclic_graph(db_session):
    project = _make_project(db_session)
    a = _make_task(db_session, project.id, "A", 8)
    b = _make_task(db_session, project.id, "B", 8)
    db_session.add_all([
        TaskDependency(predecessor_task_id=a.id, successor_task_id=b.id),
        TaskDependency(predecessor_task_id=b.id, successor_task_id=a.id),
    ])
    db_session.commit()

    with pytest.raises(SchedulingError):
        generate_critical_path(db_session, project.id)
