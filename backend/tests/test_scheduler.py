import datetime as dt

import pytest

from app.models.execution import ProjectSchedule, ProjectTask, TaskDependency
from app.models.project import Project
from app.services.scheduler import (
    SchedulingError,
    compute_forward_schedule,
    duration_in_working_days,
    generate_schedule,
    next_working_day,
    previous_working_day,
    working_days_earlier,
    working_days_later,
)


def _next_monday(d: dt.date) -> dt.date:
    while d.weekday() != 0:
        d += dt.timedelta(days=1)
    return d


MONDAY = _next_monday(dt.date(2026, 1, 1))
FRIDAY = MONDAY + dt.timedelta(days=4)
NEXT_MONDAY = MONDAY + dt.timedelta(days=7)
PRIOR_FRIDAY = MONDAY - dt.timedelta(days=3)


# --- pure date-arithmetic helpers -------------------------------------------

def test_duration_in_working_days():
    assert duration_in_working_days(40) == 5
    assert duration_in_working_days(4) == 1
    assert duration_in_working_days(0) == 0
    assert duration_in_working_days(9) == 2  # ceil(9/8)


def test_working_days_later_skips_weekend():
    assert working_days_later(FRIDAY, 1) == NEXT_MONDAY


def test_working_days_earlier_skips_weekend():
    assert working_days_earlier(MONDAY, 1) == PRIOR_FRIDAY


def test_next_working_day_snaps_weekend_forward():
    saturday = MONDAY + dt.timedelta(days=5)
    assert next_working_day(saturday) == NEXT_MONDAY


def test_previous_working_day_snaps_weekend_backward():
    sunday = MONDAY - dt.timedelta(days=1)
    assert previous_working_day(sunday) == PRIOR_FRIDAY


# --- compute_forward_schedule (pure, in-memory objects) ---------------------

def _project(start_date=MONDAY) -> Project:
    p = Project(name="Sched Test", status="UPLOADED", start_date=start_date)
    p.id = 1
    return p


def _task(id_, code, hours, actual_start=None, actual_end=None) -> ProjectTask:
    t = ProjectTask(project_id=1, task_code=code, name=code, estimated_hours=hours)
    t.id = id_
    t.actual_start = actual_start
    t.actual_end = actual_end
    return t


def _dep(pred_id, succ_id, dep_type="FS", lag_hours=0.0) -> TaskDependency:
    return TaskDependency(predecessor_task_id=pred_id, successor_task_id=succ_id, dependency_type=dep_type, lag_hours=lag_hours)


def test_compute_forward_schedule_no_dependencies_starts_at_project_anchor():
    a = _task(1, "A", 40)  # 5 working days
    schedule = compute_forward_schedule(_project(), [a], [])
    assert schedule[1] == (MONDAY, FRIDAY)


def test_compute_forward_schedule_fs_starts_next_working_day_after_predecessor():
    a, b = _task(1, "A", 40), _task(2, "B", 8)
    schedule = compute_forward_schedule(_project(), [a, b], [_dep(1, 2, "FS")])
    assert schedule[2][0] == NEXT_MONDAY


def test_compute_forward_schedule_ss_starts_same_time_as_predecessor():
    a, b = _task(1, "A", 40), _task(2, "B", 8)
    schedule = compute_forward_schedule(_project(), [a, b], [_dep(1, 2, "SS")])
    assert schedule[2][0] == MONDAY


def test_compute_forward_schedule_ff_finishes_with_predecessor():
    a, b = _task(1, "A", 40), _task(2, "B", 8)  # A: Mon-Fri, B: 1 day
    schedule = compute_forward_schedule(_project(), [a, b], [_dep(1, 2, "FF")])
    assert schedule[2] == (FRIDAY, FRIDAY)


def test_compute_forward_schedule_sf_uses_backward_date_math():
    # A: Mon-Fri (starts MONDAY). B (1 day) via SF with a 4-working-day lag:
    # B's finish >= A's start + 4 working days = MONDAY + 4wd = FRIDAY.
    # (SF's naturally-backward-computed date can fall before the project's
    # start_date for a short lag -- every task is clamped to never start
    # before the project anchor, so this case uses a longer lag to land
    # safely after it and isolate the SF arithmetic itself.)
    a, b = _task(1, "A", 40), _task(2, "B", 8)
    schedule = compute_forward_schedule(_project(), [a, b], [_dep(1, 2, "SF", lag_hours=32)])
    assert schedule[2] == (FRIDAY, FRIDAY)


def test_compute_forward_schedule_clamps_start_to_project_anchor():
    # A short backward chain (FF/SF) can resolve to a start earlier than the
    # project's start_date -- no task may ever be scheduled before the
    # project itself begins, so the anchor date wins.
    a, b = _task(1, "A", 40), _task(2, "B", 16)  # A starts MONDAY, B: 2 days
    schedule = compute_forward_schedule(_project(), [a, b], [_dep(1, 2, "SF")])
    assert schedule[2] == (MONDAY, MONDAY + dt.timedelta(days=1))


def test_compute_forward_schedule_prefers_actual_dates_over_planned():
    # A was planned Mon-Fri but actually finished early, right on MONDAY itself
    a = _task(1, "A", 40, actual_start=MONDAY, actual_end=MONDAY)
    b = _task(2, "B", 8)
    schedule = compute_forward_schedule(_project(), [a, b], [_dep(1, 2, "FS")])
    assert schedule[2][0] == MONDAY + dt.timedelta(days=1)  # follows actual_end, not the hypothetical FRIDAY


def test_compute_forward_schedule_requires_start_date():
    with pytest.raises(SchedulingError):
        compute_forward_schedule(_project(start_date=None), [_task(1, "A", 8)], [])


def test_compute_forward_schedule_requires_estimated_hours():
    with pytest.raises(SchedulingError) as exc_info:
        compute_forward_schedule(_project(), [_task(1, "A", 0)], [])
    assert "estimated_hours" in exc_info.value.errors[0]


# --- generate_schedule (persistence, DB-backed) -----------------------------

def _make_project(db_session, start_date=MONDAY) -> Project:
    p = Project(name="Scheduler Service Test", status="UPLOADED", start_date=start_date)
    db_session.add(p)
    db_session.commit()
    return p


def _make_task(db_session, project_id, code, hours) -> ProjectTask:
    t = ProjectTask(project_id=project_id, task_code=code, name=code, estimated_hours=hours, remaining_hours=hours)
    db_session.add(t)
    db_session.commit()
    return t


def test_generate_schedule_persists_and_versions(db_session):
    project = _make_project(db_session)
    a = _make_task(db_session, project.id, "A", 40)
    b = _make_task(db_session, project.id, "B", 8)
    db_session.add(TaskDependency(predecessor_task_id=a.id, successor_task_id=b.id))
    db_session.commit()

    result1 = generate_schedule(db_session, project.id, triggered_by="pm@example.com")
    assert result1["persisted"] is True
    assert result1["version"] == 1

    db_session.refresh(a)
    db_session.refresh(b)
    assert a.planned_start == MONDAY
    assert a.planned_end == FRIDAY
    assert b.planned_start == NEXT_MONDAY

    schedules = db_session.query(ProjectSchedule).filter(ProjectSchedule.project_id == project.id).all()
    assert len(schedules) == 1
    assert schedules[0].is_current is True
    assert schedules[0].created_by == "pm@example.com"

    result2 = generate_schedule(db_session, project.id)
    assert result2["version"] == 2
    schedules = (
        db_session.query(ProjectSchedule)
        .filter(ProjectSchedule.project_id == project.id)
        .order_by(ProjectSchedule.version)
        .all()
    )
    assert len(schedules) == 2
    assert schedules[0].is_current is False
    assert schedules[1].is_current is True


def test_generate_schedule_dry_run_does_not_persist(db_session):
    project = _make_project(db_session)
    _make_task(db_session, project.id, "A", 8)

    result = generate_schedule(db_session, project.id, persist=False)
    assert result["persisted"] is False
    assert db_session.query(ProjectSchedule).filter(ProjectSchedule.project_id == project.id).count() == 0


def test_generate_schedule_requires_tasks(db_session):
    project = _make_project(db_session)
    with pytest.raises(ValueError, match="no tasks"):
        generate_schedule(db_session, project.id)


def test_generate_schedule_rejects_cyclic_graph(db_session):
    project = _make_project(db_session)
    a = _make_task(db_session, project.id, "A", 8)
    b = _make_task(db_session, project.id, "B", 8)
    db_session.add_all([
        TaskDependency(predecessor_task_id=a.id, successor_task_id=b.id),
        TaskDependency(predecessor_task_id=b.id, successor_task_id=a.id),
    ])
    db_session.commit()

    with pytest.raises(SchedulingError) as exc_info:
        generate_schedule(db_session, project.id)
    assert "cycle" in exc_info.value.errors[0].lower()
