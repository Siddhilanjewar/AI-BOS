"""Phase 12 manual smoke test against the real MySQL container (not the
SQLite test DB) -- run with DATABASE_URL pointed at the dev MySQL instance.
Creates its own project/tasks, exercises replan_project() end to end, then
cleans up every row it created (AuditLog first -- no ORM cascade back to
Project, see PROJECT_EXECUTION_UPGRADE_STATUS.md section 5)."""
import datetime as dt
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("DATABASE_URL", "mysql+pymysql://raci_user:raci_pass@localhost:3307/raci_db")

from app.db.session import SessionLocal
from app.models.agent_run import AuditLog
from app.models.execution import ManagerApproval, ProjectSchedule, ProjectTask, TaskAssignment, TaskDependency
from app.models.project import Project
from app.services.critical_path import generate_critical_path
from app.services.replanning import replan_project
from app.services.scheduler import generate_schedule


def next_monday(d: dt.date) -> dt.date:
    while d.weekday() != 0:
        d += dt.timedelta(days=1)
    return d


MONDAY = next_monday(dt.date.today() + dt.timedelta(days=30))

db = SessionLocal()
project = None
try:
    project = Project(name="[SMOKE] Phase 12 Replanning", status="UPLOADED", start_date=MONDAY)
    db.add(project)
    db.commit()
    print(f"Created project {project.id}")

    a = ProjectTask(project_id=project.id, task_code="A", name="A", estimated_hours=40, remaining_hours=40)
    b = ProjectTask(project_id=project.id, task_code="B", name="B", estimated_hours=8, remaining_hours=8)
    db.add_all([a, b])
    db.commit()
    db.add(TaskDependency(predecessor_task_id=a.id, successor_task_id=b.id, dependency_type="FS"))
    db.commit()

    generate_schedule(db, project.id)
    generate_critical_path(db, project.id)
    db.refresh(a)
    db.refresh(b)
    print(f"Initial schedule: A {a.planned_start}..{a.planned_end}, B {b.planned_start}..{b.planned_end} "
          f"(is_critical A={a.is_critical} B={b.is_critical})")

    a.actual_end = a.planned_end + dt.timedelta(days=10)
    db.commit()

    result = replan_project(db, project.id, triggered_by="smoke-test")
    print("Replan result:")
    print(f"  schedule_changed={result['schedule_changed']} threatens_schedule={result['threatens_schedule']}")
    print(f"  project_end_shift_working_days={result['project_end_shift_working_days']}")
    print(f"  impacts={result['impacts']}")
    print(f"  reallocation_recommendations={result['reallocation_recommendations']}")

    assert result["schedule_changed"] is True, "expected B to shift after A finished 10 calendar days late"
    assert result["threatens_schedule"] is True, "expected a delay on the only chain to threaten the schedule"
    assert any(i["task_code"] == "B" for i in result["impacts"])

    versions = db.query(ProjectSchedule).filter(ProjectSchedule.project_id == project.id).count()
    assert versions == 2, f"expected 2 schedule versions (initial + replan), got {versions}"

    print("PASS: Phase 12 replanning smoke test succeeded against real MySQL.")
finally:
    if project:
        db.query(ManagerApproval).filter(ManagerApproval.project_id == project.id).delete()
        db.query(TaskAssignment).filter(
            TaskAssignment.task_id.in_(db.query(ProjectTask.id).filter(ProjectTask.project_id == project.id))
        ).delete(synchronize_session=False)
        db.query(TaskDependency).filter(
            TaskDependency.predecessor_task_id.in_(db.query(ProjectTask.id).filter(ProjectTask.project_id == project.id))
        ).delete(synchronize_session=False)
        db.query(ProjectSchedule).filter(ProjectSchedule.project_id == project.id).delete()
        db.query(ProjectTask).filter(ProjectTask.project_id == project.id).delete()
        db.query(AuditLog).filter(AuditLog.project_id == project.id).delete()
        db.query(Project).filter(Project.id == project.id).delete()
        db.commit()
        print(f"Cleaned up project {project.id}")
    db.close()
