import datetime as dt

import pytest

from app.db.seed import seed_employees
from app.models.employee import Employee
from app.models.execution import ManagerApproval, ProjectTask, TaskAssignment
from app.models.project import Project
from app.services.manager_approval import decide_manager_approval

_next_id = {"n": 0}


def _employee(db_session) -> Employee:
    seed_employees(db_session)
    _next_id["n"] += 1
    e = Employee(
        id=f"ZAPPR{_next_id['n']}", name=f"Employee {_next_id['n']}", role="Developer", department="Engineering",
        join_date=dt.date(2020, 1, 1), available_hours_per_week=40.0,
    )
    db_session.add(e)
    db_session.commit()
    return e


def _project(db_session) -> Project:
    p = Project(name="Manager Approval Test", status="UPLOADED", start_date=dt.date.today())
    db_session.add(p)
    db_session.commit()
    return p


def _task(db_session, project_id, code="T1") -> ProjectTask:
    t = ProjectTask(project_id=project_id, task_code=code, name=code, estimated_hours=8, remaining_hours=8)
    db_session.add(t)
    db_session.commit()
    return t


def _confirmed_primary(db_session, task_id, employee_id) -> TaskAssignment:
    a = TaskAssignment(task_id=task_id, employee_id=employee_id, is_primary=True, status="CONFIRMED")
    db_session.add(a)
    db_session.commit()
    return a


def _reallocation_approval(db_session, project_id, task_id, assignment_id, *, current_id, recommended_id) -> ManagerApproval:
    approval = ManagerApproval(
        project_id=project_id, task_id=task_id, task_assignment_id=assignment_id,
        approval_type="REALLOCATION_APPROVAL", status="PROPOSED", proposed_by="system",
        proposed_changes_json={"current_employee_id": current_id, "recommended_employee_id": recommended_id},
        previous_value_json={"employee_id": current_id},
        new_value_json={"employee_id": recommended_id},
    )
    db_session.add(approval)
    db_session.commit()
    return approval


# --- validation -------------------------------------------------------------

def test_decide_requires_existing_approval(db_session):
    with pytest.raises(ValueError, match="not found"):
        decide_manager_approval(db_session, 999999, decision="APPROVED", decided_by="mgr@example.com")


def test_decide_rejects_invalid_decision_value(db_session):
    project = _project(db_session)
    task = _task(db_session, project.id)
    a, b = _employee(db_session), _employee(db_session)
    assignment = _confirmed_primary(db_session, task.id, a.id)
    approval = _reallocation_approval(db_session, project.id, task.id, assignment.id, current_id=a.id, recommended_id=b.id)

    with pytest.raises(ValueError, match="decision must be one of"):
        decide_manager_approval(db_session, approval.id, decision="MAYBE", decided_by="mgr@example.com")


def test_decide_twice_raises(db_session):
    project = _project(db_session)
    task = _task(db_session, project.id)
    a, b = _employee(db_session), _employee(db_session)
    assignment = _confirmed_primary(db_session, task.id, a.id)
    approval = _reallocation_approval(db_session, project.id, task.id, assignment.id, current_id=a.id, recommended_id=b.id)

    decide_manager_approval(db_session, approval.id, decision="REJECTED", decided_by="mgr@example.com")
    with pytest.raises(ValueError, match="already been decided"):
        decide_manager_approval(db_session, approval.id, decision="APPROVED", decided_by="mgr@example.com")


# --- rejection ----------------------------------------------------------------

def test_reject_records_decision_without_applying(db_session):
    project = _project(db_session)
    task = _task(db_session, project.id)
    a, b = _employee(db_session), _employee(db_session)
    assignment = _confirmed_primary(db_session, task.id, a.id)
    approval = _reallocation_approval(db_session, project.id, task.id, assignment.id, current_id=a.id, recommended_id=b.id)

    result = decide_manager_approval(
        db_session, approval.id, decision="REJECTED", decided_by="mgr@example.com", decision_reason="Not needed",
    )
    assert result["status"] == "REJECTED"
    assert result["applied"] is None

    db_session.refresh(approval)
    assert approval.status == "REJECTED"
    assert approval.decided_by == "mgr@example.com"
    assert approval.decision_reason == "Not needed"
    assert approval.decided_at is not None

    db_session.refresh(assignment)
    assert assignment.employee_id == a.id
    assert assignment.is_primary is True
    assert assignment.status == "CONFIRMED"


# --- approval: applies the reallocation ----------------------------------------

def test_approve_reallocation_applies_swap(db_session):
    project = _project(db_session)
    task = _task(db_session, project.id)
    a, b = _employee(db_session), _employee(db_session)
    assignment = _confirmed_primary(db_session, task.id, a.id)
    approval = _reallocation_approval(db_session, project.id, task.id, assignment.id, current_id=a.id, recommended_id=b.id)

    result = decide_manager_approval(db_session, approval.id, decision="APPROVED", decided_by="mgr@example.com")
    assert result["status"] == "CONFIRMED"
    assert result["applied"]["applied"] is True
    assert result["applied"]["old_employee_id"] == a.id
    assert result["applied"]["new_employee_id"] == b.id

    db_session.refresh(assignment)
    assert assignment.is_primary is False
    assert assignment.status == "REJECTED"

    new_row = (
        db_session.query(TaskAssignment)
        .filter(TaskAssignment.task_id == task.id, TaskAssignment.employee_id == b.id)
        .one()
    )
    assert new_row.is_primary is True
    assert new_row.status == "CONFIRMED"


def test_approve_reallocation_reuses_existing_assignment_row(db_session):
    project = _project(db_session)
    task = _task(db_session, project.id)
    a, b = _employee(db_session), _employee(db_session)
    assignment = _confirmed_primary(db_session, task.id, a.id)
    # b is already a backup on this task -- should be promoted, not duplicated
    backup = TaskAssignment(task_id=task.id, employee_id=b.id, is_backup=True, status="PROPOSED")
    db_session.add(backup)
    db_session.commit()
    approval = _reallocation_approval(db_session, project.id, task.id, assignment.id, current_id=a.id, recommended_id=b.id)

    decide_manager_approval(db_session, approval.id, decision="APPROVED", decided_by="mgr@example.com")

    rows = db_session.query(TaskAssignment).filter(TaskAssignment.task_id == task.id, TaskAssignment.employee_id == b.id).all()
    assert len(rows) == 1
    assert rows[0].id == backup.id
    assert rows[0].is_primary is True
    assert rows[0].is_backup is False
    assert rows[0].status == "CONFIRMED"


def test_approve_reallocation_noop_when_target_already_current(db_session):
    project = _project(db_session)
    task = _task(db_session, project.id)
    a = _employee(db_session)
    assignment = _confirmed_primary(db_session, task.id, a.id)
    approval = _reallocation_approval(db_session, project.id, task.id, assignment.id, current_id=a.id, recommended_id=a.id)

    result = decide_manager_approval(db_session, approval.id, decision="APPROVED", decided_by="mgr@example.com")
    assert result["applied"]["applied"] is False

    db_session.refresh(assignment)
    assert assignment.is_primary is True
    assert assignment.status == "CONFIRMED"


# --- modification: manager overrides the proposed target -----------------------

def test_modified_reallocation_overrides_target_employee(db_session):
    project = _project(db_session)
    task = _task(db_session, project.id)
    a, b, c = _employee(db_session), _employee(db_session), _employee(db_session)
    assignment = _confirmed_primary(db_session, task.id, a.id)
    approval = _reallocation_approval(db_session, project.id, task.id, assignment.id, current_id=a.id, recommended_id=b.id)

    result = decide_manager_approval(
        db_session, approval.id, decision="MODIFIED", decided_by="mgr@example.com",
        modified_changes={"employee_id": c.id},
    )
    assert result["status"] == "CONFIRMED"
    assert result["applied"]["new_employee_id"] == c.id

    db_session.refresh(approval)
    assert approval.new_value_json == {"employee_id": c.id}

    new_row = (
        db_session.query(TaskAssignment)
        .filter(TaskAssignment.task_id == task.id, TaskAssignment.employee_id == c.id)
        .one()
    )
    assert new_row.is_primary is True
    assert new_row.status == "CONFIRMED"

    # b (the originally-recommended employee) was never touched
    assert db_session.query(TaskAssignment).filter(
        TaskAssignment.task_id == task.id, TaskAssignment.employee_id == b.id
    ).count() == 0
