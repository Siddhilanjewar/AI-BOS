import datetime as dt

import pytest
from sqlalchemy.exc import IntegrityError

from app.models.project import Project
from app.models.employee import Employee
from app.models.execution import (
    ProjectMilestone,
    ProjectTask,
    TaskDependency,
    TaskAssignment,
    ResourceCalendar,
)


def _make_project(db_session, name="Execution Model Test Project") -> Project:
    project = Project(name=name, status="UPLOADED")
    db_session.add(project)
    db_session.commit()
    return project


def _make_employee(db_session, employee_id="ZTEST1") -> Employee:
    employee = db_session.get(Employee, employee_id)
    if employee:
        return employee
    employee = Employee(
        id=employee_id,
        name="Test Employee",
        role="Developer",
        department="Engineering",
        join_date=dt.date(2024, 1, 1),
    )
    db_session.add(employee)
    db_session.commit()
    return employee


def test_milestone_task_dependency_assignment_chain_and_cascade(db_session):
    project = _make_project(db_session)
    employee = _make_employee(db_session)

    milestone = ProjectMilestone(project_id=project.id, name="Design", sequence=1)
    db_session.add(milestone)
    db_session.commit()

    task_a = ProjectTask(project_id=project.id, milestone_id=milestone.id, task_code="T1", name="Design DB schema")
    task_b = ProjectTask(project_id=project.id, milestone_id=milestone.id, task_code="T2", name="Build API")
    db_session.add_all([task_a, task_b])
    db_session.commit()

    dependency = TaskDependency(predecessor_task_id=task_a.id, successor_task_id=task_b.id, dependency_type="FS")
    db_session.add(dependency)
    db_session.commit()

    assignment = TaskAssignment(task_id=task_a.id, employee_id=employee.id, raci_role="R", is_primary=True)
    db_session.add(assignment)
    db_session.commit()

    assert milestone in project.milestones
    assert task_a in project.tasks
    assert task_a in milestone.tasks
    assert dependency in task_a.dependencies_out
    assert dependency in task_b.dependencies_in
    assert assignment in task_a.assignments
    assert assignment in employee.task_assignments

    milestone_id, task_a_id, dependency_id, assignment_id = milestone.id, task_a.id, dependency.id, assignment.id

    db_session.delete(project)
    db_session.commit()

    assert db_session.get(ProjectMilestone, milestone_id) is None
    assert db_session.get(ProjectTask, task_a_id) is None
    assert db_session.get(TaskDependency, dependency_id) is None
    assert db_session.get(TaskAssignment, assignment_id) is None
    # employee itself must NOT be cascade-deleted just because its assignment was
    assert db_session.get(Employee, employee.id) is not None


def test_subtask_self_reference(db_session):
    project = _make_project(db_session, name="Subtask Test Project")
    parent = ProjectTask(project_id=project.id, task_code="P1", name="Parent task")
    db_session.add(parent)
    db_session.commit()

    child = ProjectTask(project_id=project.id, task_code="P1-1", name="Child task", parent_task_id=parent.id)
    db_session.add(child)
    db_session.commit()

    assert child in parent.subtasks
    assert child.parent_task.id == parent.id

    db_session.delete(project)
    db_session.commit()


def test_project_task_code_unique_per_project(db_session):
    project = _make_project(db_session, name="Unique Task Code Project")
    db_session.add(ProjectTask(project_id=project.id, task_code="DUP", name="First"))
    db_session.commit()

    db_session.add(ProjectTask(project_id=project.id, task_code="DUP", name="Second"))
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    db_session.delete(project)
    db_session.commit()


def test_task_dependency_pair_unique(db_session):
    project = _make_project(db_session, name="Dependency Uniqueness Project")
    task_a = ProjectTask(project_id=project.id, task_code="A", name="A")
    task_b = ProjectTask(project_id=project.id, task_code="B", name="B")
    db_session.add_all([task_a, task_b])
    db_session.commit()

    db_session.add(TaskDependency(predecessor_task_id=task_a.id, successor_task_id=task_b.id))
    db_session.commit()

    db_session.add(TaskDependency(predecessor_task_id=task_a.id, successor_task_id=task_b.id))
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    db_session.delete(project)
    db_session.commit()


def test_resource_calendar_unique_per_employee_date(db_session):
    employee = _make_employee(db_session, employee_id="ZTEST2")
    day = dt.date(2026, 9, 1)
    db_session.add(ResourceCalendar(employee_id=employee.id, date=day, available_hours=8.0, remaining_hours=8.0))
    db_session.commit()

    db_session.add(ResourceCalendar(employee_id=employee.id, date=day, available_hours=8.0, remaining_hours=8.0))
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()
