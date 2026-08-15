import datetime as dt

import pytest

from app.db.seed import seed_employees
from app.models.employee import Employee, EmployeeAvailability
from app.models.execution import ProjectTask, ResourceCalendar, TaskAssignment
from app.models.project import Project
from app.services.resource_calendar import (
    check_employee_availability_for_task,
    compute_daily_capacity,
    rebuild_resource_calendar,
)


def _next_monday(d: dt.date) -> dt.date:
    while d.weekday() != 0:
        d += dt.timedelta(days=1)
    return d


MONDAY = _next_monday(dt.date(2026, 1, 1))
TUESDAY = MONDAY + dt.timedelta(days=1)
FRIDAY = MONDAY + dt.timedelta(days=4)
SATURDAY = MONDAY + dt.timedelta(days=5)
SUNDAY = MONDAY + dt.timedelta(days=6)


def _make_employee(db_session, employee_id, hours_per_week=40.0) -> Employee:
    # Ensure the real seeded roster exists first (idempotent, no-op if already
    # seeded) -- otherwise adding a raw employee here would trip seed_employees'
    # "already seeded, skip" guard for any test file that runs after this one
    # and expects the real roster via the client/auth_headers fixtures.
    seed_employees(db_session)

    existing = db_session.get(Employee, employee_id)
    if existing:
        return existing
    e = Employee(
        id=employee_id, name="Cal Test", role="Developer", department="Engineering",
        join_date=dt.date(2024, 1, 1), available_hours_per_week=hours_per_week,
    )
    db_session.add(e)
    db_session.commit()
    return e


def _make_project(db_session) -> Project:
    p = Project(name="Resource Calendar Test", status="UPLOADED")
    db_session.add(p)
    db_session.commit()
    return p


def _make_task(db_session, project_id, code, hours, planned_start, planned_end) -> ProjectTask:
    t = ProjectTask(
        project_id=project_id, task_code=code, name=code, estimated_hours=hours,
        planned_start=planned_start, planned_end=planned_end,
    )
    db_session.add(t)
    db_session.commit()
    return t


# --- compute_daily_capacity ---------------------------------------------------

def test_daily_available_hours_zero_on_weekend_and_correct_on_weekday(db_session):
    employee = _make_employee(db_session, "ZCAL1")
    capacity = compute_daily_capacity(db_session, employee.id, MONDAY, SUNDAY)
    assert capacity[MONDAY]["available_hours"] == 8.0
    assert capacity[SATURDAY]["available_hours"] == 0.0
    assert capacity[SUNDAY]["available_hours"] == 0.0


def test_daily_available_hours_scales_with_part_time_employee(db_session):
    employee = _make_employee(db_session, "ZCAL2", hours_per_week=20.0)
    capacity = compute_daily_capacity(db_session, employee.id, MONDAY, MONDAY)
    assert capacity[MONDAY]["available_hours"] == 4.0  # 20 / 5 working days


def test_compute_daily_capacity_reflects_leave(db_session):
    employee = _make_employee(db_session, "ZCAL3")
    db_session.add(EmployeeAvailability(employee_id=employee.id, date_from=MONDAY, date_to=MONDAY, type="LEAVE"))
    db_session.commit()

    capacity = compute_daily_capacity(db_session, employee.id, MONDAY, TUESDAY)
    assert capacity[MONDAY]["leave_hours"] == 8.0
    assert capacity[MONDAY]["remaining_hours"] == 0.0
    assert capacity[TUESDAY]["leave_hours"] == 0.0
    assert capacity[TUESDAY]["remaining_hours"] == 8.0


def test_compute_daily_capacity_reflects_confirmed_assignment(db_session):
    employee = _make_employee(db_session, "ZCAL4")
    project = _make_project(db_session)
    task = _make_task(db_session, project.id, "T1", 24, MONDAY, MONDAY + dt.timedelta(days=2))  # 3 days, 8h/day
    db_session.add(TaskAssignment(task_id=task.id, employee_id=employee.id, status="CONFIRMED"))
    db_session.commit()

    capacity = compute_daily_capacity(db_session, employee.id, MONDAY, FRIDAY)
    assert capacity[MONDAY]["allocated_hours"] == pytest.approx(8.0)
    assert capacity[MONDAY]["remaining_hours"] == pytest.approx(0.0)
    assert capacity[FRIDAY]["allocated_hours"] == 0.0


def test_compute_daily_capacity_ignores_proposed_assignment(db_session):
    employee = _make_employee(db_session, "ZCAL5")
    project = _make_project(db_session)
    task = _make_task(db_session, project.id, "T1", 24, MONDAY, MONDAY + dt.timedelta(days=2))
    db_session.add(TaskAssignment(task_id=task.id, employee_id=employee.id, status="PROPOSED"))
    db_session.commit()

    capacity = compute_daily_capacity(db_session, employee.id, MONDAY, MONDAY)
    assert capacity[MONDAY]["allocated_hours"] == 0.0


def test_compute_daily_capacity_uses_manager_override_allocated_hours(db_session):
    employee = _make_employee(db_session, "ZCAL6")
    project = _make_project(db_session)
    task = _make_task(db_session, project.id, "T1", 24, MONDAY, MONDAY)
    db_session.add(TaskAssignment(task_id=task.id, employee_id=employee.id, status="CONFIRMED", allocated_hours=4.0))
    db_session.commit()

    capacity = compute_daily_capacity(db_session, employee.id, MONDAY, MONDAY)
    assert capacity[MONDAY]["allocated_hours"] == 4.0


# --- rebuild_resource_calendar -------------------------------------------------

def test_rebuild_resource_calendar_persists_and_is_idempotent(db_session):
    employee = _make_employee(db_session, "ZCAL7")
    count = rebuild_resource_calendar(db_session, employee.id, MONDAY, FRIDAY)
    assert count == 5

    rows = db_session.query(ResourceCalendar).filter(ResourceCalendar.employee_id == employee.id).all()
    assert len(rows) == 5
    assert {r.date for r in rows} == {MONDAY + dt.timedelta(days=i) for i in range(5)}

    count2 = rebuild_resource_calendar(db_session, employee.id, MONDAY, FRIDAY)
    assert count2 == 5
    rows2 = db_session.query(ResourceCalendar).filter(ResourceCalendar.employee_id == employee.id).all()
    assert len(rows2) == 5


def test_rebuild_resource_calendar_reflects_newly_added_leave(db_session):
    employee = _make_employee(db_session, "ZCAL8")
    rebuild_resource_calendar(db_session, employee.id, MONDAY, MONDAY)
    row = db_session.query(ResourceCalendar).filter(
        ResourceCalendar.employee_id == employee.id, ResourceCalendar.date == MONDAY
    ).one()
    assert row.remaining_hours == 8.0

    db_session.add(EmployeeAvailability(employee_id=employee.id, date_from=MONDAY, date_to=MONDAY, type="LEAVE"))
    db_session.commit()
    rebuild_resource_calendar(db_session, employee.id, MONDAY, MONDAY)

    row = db_session.query(ResourceCalendar).filter(
        ResourceCalendar.employee_id == employee.id, ResourceCalendar.date == MONDAY
    ).one()
    assert row.remaining_hours == 0.0


# --- check_employee_availability_for_task --------------------------------------

def test_check_employee_availability_for_task_available_when_free(db_session):
    employee = _make_employee(db_session, "ZCAL9")
    project = _make_project(db_session)
    task = _make_task(db_session, project.id, "T1", 16, MONDAY, TUESDAY)

    result = check_employee_availability_for_task(db_session, employee.id, task.id)
    assert result["available"] is True
    assert result["insufficient_days"] == []


def test_check_employee_availability_for_task_flags_insufficient_when_overloaded(db_session):
    employee = _make_employee(db_session, "ZCAL10")
    project = _make_project(db_session)

    busy_task = _make_task(db_session, project.id, "BUSY", 8, MONDAY, MONDAY)
    db_session.add(TaskAssignment(task_id=busy_task.id, employee_id=employee.id, status="CONFIRMED"))
    db_session.commit()

    candidate_task = _make_task(db_session, project.id, "T2", 8, MONDAY, MONDAY)
    result = check_employee_availability_for_task(db_session, employee.id, candidate_task.id)
    assert result["available"] is False
    assert MONDAY.isoformat() in result["insufficient_days"]


def test_check_employee_availability_for_task_requires_planned_window(db_session):
    employee = _make_employee(db_session, "ZCAL11")
    project = _make_project(db_session)
    task = ProjectTask(project_id=project.id, task_code="NOPLAN", name="No plan", estimated_hours=8)
    db_session.add(task)
    db_session.commit()

    with pytest.raises(ValueError, match="planned_start"):
        check_employee_availability_for_task(db_session, employee.id, task.id)
