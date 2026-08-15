"""Phase 17 end-to-end demonstration script: walks the ENTIRE dynamic
project-execution chain built across Phases 1-16 in one narrated run --

    Project -> WBS (milestones/tasks/dependencies) -> Schedule -> Critical
    Path -> Resource Optimization -> RACI -> Execution/Progress ->
    Risk Detection -> Dynamic Replanning -> Manager Approval ->
    What-If Simulation -> RAG Evaluation

Every prior phase already has its own smoke_phase*.py exercising it in
isolation (backend/scripts/smoke_phase12_replanning.py through
smoke_phase16_rag_evaluation.py) -- this script is the thing none of those
are: one continuous story showing how the phases compose, using the same
service-level calls (not HTTP) the smoke scripts already use.

Uses whatever DATABASE_URL is already set in the environment (real MySQL if
available, falls back to a local SQLite dev DB otherwise). Creates its own
project and cleans up every row it created at the end, in the same
FK-safe order the smoke scripts already established.
"""
import datetime as dt
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("DATABASE_URL", "mysql+pymysql://raci_user:raci_pass@localhost:3307/raci_db")

from app.db.session import SessionLocal
from app.models.agent_run import AuditLog
from app.models.execution import (
    ManagerApproval, ProjectEvent, ProjectMilestone, ProjectSchedule,
    ProjectTask, TaskAssignment, TaskDependency,
)
from app.models.project import Project
from app.rag.evaluation import evaluate_skill_retrieval
from app.services.critical_path import generate_critical_path
from app.services.execution_tracking import record_task_progress
from app.services.manager_approval import decide_manager_approval
from app.services.raci_engine import generate_raci_for_project
from app.services.replanning import replan_project
from app.services.resource_optimizer import optimize_project_assignments
from app.services.risk_detection import detect_project_risks
from app.services.scheduler import generate_schedule
from app.services.whatif import simulate_what_if


def heading(title: str) -> None:
    print(f"\n{'=' * 70}\n{title}\n{'=' * 70}")


def next_monday(d: dt.date) -> dt.date:
    while d.weekday() != 0:
        d += dt.timedelta(days=1)
    return d


START_DATE = next_monday(dt.date.today() + dt.timedelta(days=45))

db = SessionLocal()
project = None
try:
    # --- 1. Project + WBS (manual -- no proposal PDF needed for this flow) ---
    heading("1. PROJECT SETUP")
    project = Project(
        name="[DEMO] Customer Portal Rebuild", status="UPLOADED",
        start_date=START_DATE, description="End-to-end demo of the dynamic execution system.",
    )
    db.add(project)
    db.commit()
    print(f"Created project {project.id} '{project.name}', starting {START_DATE}")

    foundation = ProjectMilestone(project_id=project.id, name="Foundation", sequence=1)
    core_dev = ProjectMilestone(project_id=project.id, name="Core Development", sequence=2)
    launch = ProjectMilestone(project_id=project.id, name="Launch", sequence=3)
    db.add_all([foundation, core_dev, launch])
    db.commit()

    def make_task(code, name, hours, milestone, skills):
        t = ProjectTask(
            project_id=project.id, milestone_id=milestone.id, task_code=code, name=name,
            estimated_hours=hours, remaining_hours=hours, required_skills_json=skills,
        )
        db.add(t)
        db.commit()
        return t

    t1 = make_task("T1", "Design database schema", 16, foundation, ["PostgreSQL", "SQL"])
    t2 = make_task("T2", "Set up CI/CD pipeline", 8, foundation, ["AWS"])
    t3 = make_task("T3", "Build backend API", 40, core_dev, ["Python", "REST API Development"])
    t4 = make_task("T4", "Build frontend UI", 32, core_dev, ["React", "TypeScript"])
    t5 = make_task("T5", "Integration testing", 16, launch, ["Manual Testing"])
    t6 = make_task("T6", "Deploy to production", 8, launch, ["AWS"])

    db.add_all([
        TaskDependency(predecessor_task_id=t1.id, successor_task_id=t3.id),
        TaskDependency(predecessor_task_id=t2.id, successor_task_id=t4.id),
        TaskDependency(predecessor_task_id=t3.id, successor_task_id=t5.id),
        TaskDependency(predecessor_task_id=t4.id, successor_task_id=t5.id),
        TaskDependency(predecessor_task_id=t5.id, successor_task_id=t6.id),
    ])
    db.commit()
    print("Built WBS: 3 milestones, 6 tasks, 5 dependencies "
          "(two parallel chains -- T1->T3 and T2->T4 -- merging at T5->T6)")

    # --- 2. Schedule + Critical Path -----------------------------------------
    heading("2. SCHEDULE + CRITICAL PATH")
    schedule_result = generate_schedule(db, project.id, triggered_by="demo")
    print(f"Schedule generated: planned end date {schedule_result['planned_end_date']}")
    cp_result = generate_critical_path(db, project.id)
    print(f"Critical path: {' -> '.join(cp_result['critical_path'])}")

    # --- 3. Resource Optimization ---------------------------------------------
    heading("3. RESOURCE OPTIMIZATION")
    opt_result = optimize_project_assignments(db, project.id)
    print(f"Assigned {opt_result['assigned_count']}/{opt_result['task_count']} task(s), "
          f"{opt_result['unassignable_count']} unassignable")
    for a in opt_result["assignments"]:
        print(f"  {a['task_code']}: primary={a['primary']} backup={a['backup']} alternative={a['alternative']}")

    # A manager reviews and confirms the initial assignments -- normally
    # Phase 13's approval flow would gate a REALLOCATION, but Phase 8's
    # initial PROPOSED assignments still need an explicit sign-off before
    # they're real commitments (matches how every test in this repo sets up
    # a "confirmed primary" scenario directly).
    confirmed = (
        db.query(TaskAssignment)
        .join(ProjectTask, TaskAssignment.task_id == ProjectTask.id)
        .filter(ProjectTask.project_id == project.id, TaskAssignment.is_primary.is_(True))
        .all()
    )
    for a in confirmed:
        a.status = "CONFIRMED"
        db.add(a)
    db.commit()
    print(f"Manager confirmed {len(confirmed)} primary assignment(s).")

    # --- 4. RACI ---------------------------------------------------------------
    heading("4. RACI")
    raci_result = generate_raci_for_project(db, project.id)
    print(f"RACI generated for {raci_result['task_count']} task(s).")
    by_task: dict[str, dict[str, list[str]]] = {}
    for row in raci_result["raci_matrix"]:
        by_task.setdefault(row["task_code"], {"R": [], "A": [], "C": [], "I": []})[row["raci_role"]].append(row["employee_id"])
    for task_code, roles in list(by_task.items())[:3]:
        print(f"  {task_code}: R={roles['R']} A={roles['A']} C={roles['C']} I={roles['I']}")

    # --- 5. Execution: record real progress (with a real delay) ----------------
    heading("5. EXECUTION -- RECORDING PROGRESS")
    db.refresh(t1)
    delay_days = 10
    late_end = t1.planned_end + dt.timedelta(days=delay_days)
    progress_result = record_task_progress(
        db, t1.id, actual_end=late_end, comment="Schema took longer than estimated -- extra normalization needed.",
        changed_by="demo",
    )
    print(f"T1 recorded as {progress_result['status']} (actual_end={late_end}, "
          f"{delay_days} calendar days past its planned end).")

    # --- 6. Risk Detection -------------------------------------------------------
    heading("6. RISK DETECTION")
    risk_result = detect_project_risks(db, project.id)
    print(f"Project health: {risk_result['health']['status']}")
    print(f"Risks: {risk_result['created']} created, {risk_result['updated']} updated, {risk_result['resolved']} resolved")
    for r in risk_result["risks"][:5]:
        print(f"  [{r['severity']}] {r['risk_type']}: {r['reason']}")

    # --- 7. Dynamic Replanning ----------------------------------------------------
    heading("7. DYNAMIC REPLANNING")
    replan_result = replan_project(db, project.id, triggered_by="demo")
    print(f"Schedule changed: {replan_result['schedule_changed']} | "
          f"Threatens schedule: {replan_result['threatens_schedule']} | "
          f"New planned end: {replan_result['new_planned_end_date']}")
    for impact in replan_result["impacts"]:
        print(f"  {impact['task_code']}: {impact['old_planned_end']} -> {impact['new_planned_end']} "
              f"({impact['direction']}, critical={impact['is_critical']})")

    # --- 8. Manager Approval (only if replanning proposed a reallocation) --------
    heading("8. MANAGER APPROVAL")
    if replan_result["reallocation_recommendations"]:
        approval = (
            db.query(ManagerApproval)
            .filter(ManagerApproval.project_id == project.id, ManagerApproval.status == "PROPOSED")
            .first()
        )
        rec = replan_result["reallocation_recommendations"][0]
        print(f"Reallocation proposed for {rec['task_code']}: {rec['current_employee_id']} -> "
              f"{rec['recommended_employee_id']} ({rec['reason']})")
        decision = decide_manager_approval(
            db, approval.id, decision="APPROVED", decided_by="demo-manager", decision_reason="Approved via demo.",
        )
        print(f"Manager decision recorded: {decision['status']} (applied={decision['applied']})")
    else:
        print("No reallocation was necessary this run -- the delay didn't make any CONFIRMED "
              "assignee ineligible or clearly suboptimal. (This is real system behavior, not "
              "scripted -- the demo reports whatever actually happened.)")

    # --- 9. What-If Simulation ------------------------------------------------------
    heading("9. WHAT-IF SIMULATION")
    whatif_result = simulate_what_if(
        db, project.id,
        task_hour_overrides={"T5": 32},  # "what if integration testing takes twice as long?"
    )
    print(f"Scenario: T5 (Integration testing) takes 32h instead of 16h.")
    print(f"Planned end: {whatif_result['current_planned_end_date']} -> {whatif_result['hypothetical_planned_end_date']}")
    for impact in whatif_result["impacts"]:
        print(f"  {impact['task_code']}: {impact['old_planned_end']} -> {impact['new_planned_end']} ({impact['direction']})")

    # --- 10. RAG Evaluation (Phase 16 -- independent of this project) ---------------
    heading("10. RAG EVALUATION")
    rag_result = evaluate_skill_retrieval(db)
    print(f"Evaluated {rag_result['query_count']} skill queries against the employee_skills collection.")
    print(f"Mean Reciprocal Rank: {rag_result['aggregate']['mean_reciprocal_rank']:.3f}")
    print(f"Precision@1: {rag_result['aggregate']['mean_precision_at_1']:.3f}")

    heading("DEMO COMPLETE")
    print("Exercised: WBS, Scheduling, Critical Path, Resource Optimization, RACI, Execution\n"
          "Tracking, Risk Detection, Dynamic Replanning, Manager Approval, What-If Simulation,\n"
          "and RAG Evaluation -- the full Phase 1-16 chain in one run.")

finally:
    if project:
        db.query(ManagerApproval).filter(ManagerApproval.project_id == project.id).delete()
        task_ids_subq = db.query(ProjectTask.id).filter(ProjectTask.project_id == project.id)
        db.query(TaskAssignment).filter(TaskAssignment.task_id.in_(task_ids_subq)).delete(synchronize_session=False)
        db.query(TaskDependency).filter(TaskDependency.predecessor_task_id.in_(task_ids_subq)).delete(synchronize_session=False)
        db.query(ProjectEvent).filter(ProjectEvent.project_id == project.id).delete()
        db.query(ProjectSchedule).filter(ProjectSchedule.project_id == project.id).delete()
        db.query(ProjectTask).filter(ProjectTask.project_id == project.id).delete()
        db.query(ProjectMilestone).filter(ProjectMilestone.project_id == project.id).delete()
        db.query(AuditLog).filter(AuditLog.project_id == project.id).delete()
        db.query(Project).filter(Project.id == project.id).delete()
        db.commit()
        print(f"\nCleaned up demo project {project.id} and all its rows.")
    db.close()
