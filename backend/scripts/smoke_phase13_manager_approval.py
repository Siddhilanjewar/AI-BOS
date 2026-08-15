"""Phase 13 manual smoke test against the real MySQL container -- exercises
the full replan -> reallocation-recommendation -> manager-decision loop and
cleans up every row it created."""
import datetime as dt
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("DATABASE_URL", "mysql+pymysql://raci_user:raci_pass@localhost:3307/raci_db")

from app.db.session import SessionLocal
from app.models.agent_run import AuditLog
from app.models.employee import Employee, EmployeeSkill
from app.models.execution import ManagerApproval, ProjectEvent, ProjectSchedule, ProjectTask, TaskAssignment, TaskDependency
from app.models.project import Project
from app.services.critical_path import generate_critical_path
from app.services.manager_approval import decide_manager_approval
from app.services.replanning import replan_project
from app.services.scheduler import generate_schedule

SKILL = "[SMOKE] Phase 13 Fictional Skill"


def next_monday(d: dt.date) -> dt.date:
    while d.weekday() != 0:
        d += dt.timedelta(days=1)
    return d


MONDAY = next_monday(dt.date.today() + dt.timedelta(days=30))

db = SessionLocal()
project = None
employees = []
try:
    project = Project(name="[SMOKE] Phase 13 Manager Approval", status="UPLOADED", start_date=MONDAY)
    db.add(project)
    db.commit()
    print(f"Created project {project.id}")

    a = ProjectTask(project_id=project.id, task_code="A", name="A", estimated_hours=40, remaining_hours=40)
    b = ProjectTask(
        project_id=project.id, task_code="B", name="B", estimated_hours=8, remaining_hours=8,
        required_skills_json=[SKILL],
    )
    db.add_all([a, b])
    db.commit()
    db.add(TaskDependency(predecessor_task_id=a.id, successor_task_id=b.id, dependency_type="FS"))
    db.commit()

    current = Employee(
        id="ZSMOKE13A", name="Smoke Current", role="Developer", department="Engineering",
        join_date=dt.date(2020, 1, 1), available_hours_per_week=40.0,
    )
    recommended = Employee(
        id="ZSMOKE13B", name="Smoke Recommended", role="Developer", department="Engineering",
        join_date=dt.date(2020, 1, 1), available_hours_per_week=40.0,
    )
    db.add_all([current, recommended])
    db.commit()
    employees = [current, recommended]
    db.add(EmployeeSkill(
        employee_id=recommended.id, skill_name=SKILL, proficiency="EXPERT",
        years_experience=5.0, last_used_date=dt.date.today(), project_count=4,
    ))
    db.commit()

    generate_schedule(db, project.id)
    generate_critical_path(db, project.id)

    primary = TaskAssignment(task_id=b.id, employee_id=current.id, is_primary=True, status="CONFIRMED")
    db.add(primary)
    db.commit()

    a.actual_end = a.planned_end + dt.timedelta(days=10)
    db.commit()

    replan_result = replan_project(db, project.id, triggered_by="smoke-test")
    print(f"Replan: threatens_schedule={replan_result['threatens_schedule']} "
          f"reallocations={replan_result['reallocation_recommendations']}")
    assert len(replan_result["reallocation_recommendations"]) == 1

    approval = db.query(ManagerApproval).filter(ManagerApproval.project_id == project.id).one()
    print(f"ManagerApproval {approval.id}: status={approval.status} type={approval.approval_type}")
    assert approval.status == "PROPOSED"

    event = (
        db.query(ProjectEvent)
        .filter(ProjectEvent.project_id == project.id, ProjectEvent.event_type == "RESOURCE_REALLOCATION_RECOMMENDED")
        .one()
    )
    print(f"ProjectEvent emitted: {event.event_type}")

    decision = decide_manager_approval(
        db, approval.id, decision="APPROVED", decided_by="smoke-manager@example.com", decision_reason="Smoke test approval",
    )
    print(f"Decision result: {decision}")
    assert decision["status"] == "CONFIRMED"
    assert decision["applied"]["new_employee_id"] == recommended.id

    db.refresh(primary)
    assert primary.is_primary is False
    assert primary.status == "REJECTED"

    new_row = db.query(TaskAssignment).filter(
        TaskAssignment.task_id == b.id, TaskAssignment.employee_id == recommended.id
    ).one()
    assert new_row.is_primary is True
    assert new_row.status == "CONFIRMED"

    print("PASS: Phase 13 manager approval smoke test succeeded against real MySQL.")
finally:
    if project:
        db.query(ManagerApproval).filter(ManagerApproval.project_id == project.id).delete()
        task_ids_subq = db.query(ProjectTask.id).filter(ProjectTask.project_id == project.id)
        db.query(TaskAssignment).filter(TaskAssignment.task_id.in_(task_ids_subq)).delete(synchronize_session=False)
        db.query(TaskDependency).filter(TaskDependency.predecessor_task_id.in_(task_ids_subq)).delete(synchronize_session=False)
        db.query(ProjectEvent).filter(ProjectEvent.project_id == project.id).delete()
        db.query(ProjectSchedule).filter(ProjectSchedule.project_id == project.id).delete()
        db.query(ProjectTask).filter(ProjectTask.project_id == project.id).delete()
        db.query(AuditLog).filter(AuditLog.project_id == project.id).delete()
        db.query(Project).filter(Project.id == project.id).delete()
    for e in employees:
        db.query(EmployeeSkill).filter(EmployeeSkill.employee_id == e.id).delete()
        db.query(Employee).filter(Employee.id == e.id).delete()
    db.commit()
    print("Cleaned up smoke test rows")
    db.close()
