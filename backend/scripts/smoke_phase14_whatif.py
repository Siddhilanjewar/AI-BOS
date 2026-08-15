"""Phase 14 manual smoke test against the real MySQL container -- runs a
what-if simulation (duration override on a critical task) and verifies the
real database rows were never touched, then cleans up what it created."""
import datetime as dt
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("DATABASE_URL", "mysql+pymysql://raci_user:raci_pass@localhost:3307/raci_db")

from app.db.session import SessionLocal
from app.models.agent_run import AuditLog
from app.models.execution import ProjectSchedule, ProjectTask, TaskDependency
from app.models.project import Project
from app.services.critical_path import generate_critical_path
from app.services.scheduler import generate_schedule
from app.services.whatif import simulate_what_if


def next_monday(d: dt.date) -> dt.date:
    while d.weekday() != 0:
        d += dt.timedelta(days=1)
    return d


MONDAY = next_monday(dt.date.today() + dt.timedelta(days=30))

db = SessionLocal()
project = None
try:
    project = Project(name="[SMOKE] Phase 14 What-If", status="UPLOADED", start_date=MONDAY)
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
    original_a_hours = a.estimated_hours
    original_b_start = b.planned_start
    print(f"Real schedule: A {a.planned_start}..{a.planned_end}, B {b.planned_start}..{b.planned_end}")

    result = simulate_what_if(db, project.id, task_hour_overrides={"A": 80})
    print(f"What-if (A: 40h -> 80h): hypothetical_planned_end_date={result['hypothetical_planned_end_date']} "
          f"(current={result['current_planned_end_date']})")
    print(f"Impacts: {result['impacts']}")
    assert result["hypothetical_planned_end_date"] > result["current_planned_end_date"]
    assert any(i["task_code"] == "B" for i in result["impacts"])

    db.expire_all()
    a_after = db.get(ProjectTask, a.id)
    b_after = db.get(ProjectTask, b.id)
    assert a_after.estimated_hours == original_a_hours, "what-if leaked into the real task!"
    assert b_after.planned_start == original_b_start, "what-if leaked into the real schedule!"
    schedule_count = db.query(ProjectSchedule).filter(ProjectSchedule.project_id == project.id).count()
    assert schedule_count == 1, f"expected exactly 1 schedule version (no new one from the simulation), got {schedule_count}"

    print("PASS: Phase 14 what-if smoke test succeeded against real MySQL -- no database mutation occurred.")
finally:
    if project:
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
