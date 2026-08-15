import datetime as dt

from app.db.seed import seed_employees
from app.models.employee import Employee
from app.models.execution import ProjectMilestone, ProjectTask, TaskAssignment, TaskStatusHistory
from app.models.project import Project
from app.services.execution_tracking import compute_expected_progress, predict_completion, record_task_progress


def _next_monday(d: dt.date) -> dt.date:
    while d.weekday() != 0:
        d += dt.timedelta(days=1)
    return d


MONDAY = _next_monday(dt.date(2026, 1, 1))
TUESDAY = MONDAY + dt.timedelta(days=1)
WEDNESDAY = MONDAY + dt.timedelta(days=2)
THURSDAY = MONDAY + dt.timedelta(days=3)
FRIDAY = MONDAY + dt.timedelta(days=4)
NEXT_MONDAY = MONDAY + dt.timedelta(days=7)

_next_id = {"n": 0}


def _project(db_session, start_date=MONDAY) -> Project:
    p = Project(name="Execution Tracking Test", status="UPLOADED", start_date=start_date)
    db_session.add(p)
    db_session.commit()
    return p


def _task(db_session, project_id, code, *, hours=40.0, start=MONDAY, end=FRIDAY, deadline=None, milestone_id=None) -> ProjectTask:
    t = ProjectTask(
        project_id=project_id, task_code=code, name=code, estimated_hours=hours,
        planned_start=start, planned_end=end, deadline=deadline, milestone_id=milestone_id,
    )
    db_session.add(t)
    db_session.commit()
    return t


def _employee(db_session, *, hours_per_week=40.0) -> Employee:
    seed_employees(db_session)
    _next_id["n"] += 1
    e = Employee(
        id=f"ZEXEC{_next_id['n']}", name=f"Employee {_next_id['n']}", role="Developer", department="Engineering",
        join_date=dt.date(2020, 1, 1), available_hours_per_week=hours_per_week,
    )
    db_session.add(e)
    db_session.commit()
    return e


# --- compute_expected_progress ------------------------------------------------

def test_compute_expected_progress_before_start_is_zero(db_session):
    project = _project(db_session)
    task = _task(db_session, project.id, "T1")
    assert compute_expected_progress(task, MONDAY - dt.timedelta(days=3)) == 0.0


def test_compute_expected_progress_after_end_is_100(db_session):
    project = _project(db_session)
    task = _task(db_session, project.id, "T1")
    assert compute_expected_progress(task, FRIDAY + dt.timedelta(days=3)) == 100.0


def test_compute_expected_progress_midpoint(db_session):
    project = _project(db_session)
    task = _task(db_session, project.id, "T1")  # Mon-Fri, 5 working days
    assert compute_expected_progress(task, WEDNESDAY) == 60.0  # day 3 of 5


def test_compute_expected_progress_no_plan_is_zero(db_session):
    project = _project(db_session)
    task = ProjectTask(project_id=project.id, task_code="T2", name="T2", estimated_hours=8)
    db_session.add(task)
    db_session.commit()
    assert compute_expected_progress(task) == 0.0


# --- predict_completion --------------------------------------------------------

def test_predict_completion_zero_remaining_hours(db_session):
    project = _project(db_session)
    task = _task(db_session, project.id, "T1")
    task.remaining_hours = 0
    db_session.commit()
    result = predict_completion(db_session, task, as_of=MONDAY)
    assert result["at_risk"] is False
    assert result["remaining_hours"] == 0.0


def test_predict_completion_uses_assignee_capacity_and_flags_at_risk(db_session):
    project = _project(db_session)
    task = _task(db_session, project.id, "T1", hours=40, deadline=FRIDAY)
    employee = _employee(db_session, hours_per_week=20.0)  # part-time, 4h/day
    db_session.add(TaskAssignment(task_id=task.id, employee_id=employee.id, is_primary=True, status="CONFIRMED"))
    db_session.commit()
    task.remaining_hours = 40.0
    db_session.commit()

    result = predict_completion(db_session, task, as_of=MONDAY)
    assert result["daily_capacity"] == 4.0
    # 40h remaining / 4h per day = 10 working days -- well past the Friday deadline (5 days out)
    assert result["at_risk"] is True


def test_predict_completion_within_deadline_not_at_risk(db_session):
    project = _project(db_session)
    task = _task(db_session, project.id, "T1", hours=8, deadline=FRIDAY)
    task.remaining_hours = 8.0
    db_session.commit()

    # no assignee -> falls back to settings.WORK_HOURS_PER_DAY (8) -> 1 day -> finishes MONDAY
    result = predict_completion(db_session, task, as_of=MONDAY)
    assert result["at_risk"] is False


# --- record_task_progress -------------------------------------------------------

def test_record_task_progress_first_update_starts_task(db_session):
    project = _project(db_session)
    task = _task(db_session, project.id, "T1")

    result = record_task_progress(db_session, task.id, progress_percentage=20.0, changed_by="pm@example.com", as_of=MONDAY)
    assert result["status"] == "IN_PROGRESS"
    assert "TASK_STARTED" in result["events"]

    db_session.refresh(task)
    assert task.actual_start == MONDAY
    assert task.status == "IN_PROGRESS"

    history = db_session.query(TaskStatusHistory).filter(TaskStatusHistory.task_id == task.id).all()
    assert len(history) == 1
    assert history[0].new_status == "IN_PROGRESS"
    assert history[0].changed_by == "pm@example.com"


def test_record_task_progress_flags_at_risk_when_far_behind(db_session):
    project = _project(db_session)
    task = _task(db_session, project.id, "T1")  # Mon-Fri
    # as of Wednesday expected=60%; report only 10% -> variance -50 -> AT_RISK
    result = record_task_progress(db_session, task.id, progress_percentage=10.0, as_of=WEDNESDAY)
    assert result["expected_progress_percentage"] == 60.0
    assert result["variance"] == -50.0
    assert result["status"] == "AT_RISK"


def test_record_task_progress_not_at_risk_when_on_track(db_session):
    project = _project(db_session)
    task = _task(db_session, project.id, "T1")
    result = record_task_progress(db_session, task.id, progress_percentage=65.0, as_of=WEDNESDAY)
    assert result["variance"] == 5.0
    assert result["status"] == "IN_PROGRESS"


def test_record_task_progress_completing_on_time(db_session):
    project = _project(db_session)
    task = _task(db_session, project.id, "T1")
    result = record_task_progress(db_session, task.id, progress_percentage=100.0, actual_end=FRIDAY, as_of=FRIDAY)
    assert result["status"] == "COMPLETED"
    assert "TASK_COMPLETED" in result["events"]
    assert "TASK_COMPLETED_EARLY" not in result["events"]

    db_session.refresh(task)
    assert task.progress_percentage == 100.0
    assert task.remaining_hours == 0.0


def test_record_task_progress_completing_early_emits_distinct_event(db_session):
    project = _project(db_session)
    task = _task(db_session, project.id, "T1")  # planned end FRIDAY
    result = record_task_progress(db_session, task.id, progress_percentage=100.0, actual_end=WEDNESDAY, as_of=WEDNESDAY)
    assert "TASK_COMPLETED_EARLY" in result["events"]


def test_record_task_progress_overdue_and_incomplete_is_delayed(db_session):
    project = _project(db_session)
    task = _task(db_session, project.id, "T1")  # planned end FRIDAY
    result = record_task_progress(db_session, task.id, progress_percentage=80.0, as_of=NEXT_MONDAY)
    assert result["status"] == "DELAYED"
    assert "TASK_DELAYED" in result["events"]


def test_record_task_progress_explicit_status_overrides_derived(db_session):
    project = _project(db_session)
    task = _task(db_session, project.id, "T1")
    result = record_task_progress(db_session, task.id, progress_percentage=20.0, status="BLOCKED", as_of=WEDNESDAY)
    assert result["status"] == "BLOCKED"
    assert "TASK_BLOCKED" in result["events"]


def test_record_task_progress_repeat_same_status_does_not_duplicate_history(db_session):
    project = _project(db_session)
    task = _task(db_session, project.id, "T1")
    record_task_progress(db_session, task.id, progress_percentage=20.0, as_of=MONDAY)
    record_task_progress(db_session, task.id, progress_percentage=30.0, as_of=TUESDAY)

    history = db_session.query(TaskStatusHistory).filter(TaskStatusHistory.task_id == task.id).all()
    # both updates land as IN_PROGRESS -> only the FIRST transition (NOT_STARTED -> IN_PROGRESS) is logged
    assert len(history) == 1


def test_record_task_progress_rolls_up_milestone_on_completion(db_session):
    project = _project(db_session)
    milestone = ProjectMilestone(project_id=project.id, name="M1", sequence=1, planned_end=FRIDAY)
    db_session.add(milestone)
    db_session.commit()

    task = _task(db_session, project.id, "T1", milestone_id=milestone.id)
    record_task_progress(db_session, task.id, progress_percentage=100.0, actual_end=FRIDAY, as_of=FRIDAY)

    db_session.refresh(milestone)
    assert milestone.status == "COMPLETED"
    assert milestone.progress_percentage == 100.0
    assert milestone.actual_end == FRIDAY
