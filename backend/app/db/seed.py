"""Idempotent seed script. Run with: python -m app.db.seed
Populates the employee roster, legacy in-flight projects (for live workload
calculation), an admin user, and generates the sample proposal PDFs."""
import datetime as dt

from sqlalchemy.orm import Session

from app.db.session import SessionLocal
from app.db.init_db import create_all
from app.db import seed_data
from app.core.security import hash_password
from app.core.config import get_settings
from app.models.user import User
from app.models.employee import (
    Employee, EmployeeSkill, EmployeeCertification, EmployeeProjectHistory,
    EmployeePerformance, EmployeeAvailability,
)
from app.models.project import Project, ProjectActivity, ProjectAssignment
from app.db.generate_proposals import generate_all

settings = get_settings()


def _d(s: str | None) -> dt.date | None:
    return dt.date.fromisoformat(s) if s else None


def seed_employees(db: Session) -> None:
    if db.query(Employee).count() > 0:
        print("Employees already seeded, skipping.")
        return

    for e in seed_data.EMPLOYEES:
        emp = Employee(
            id=e["id"], name=e["name"], role=e["role"], department=e["department"],
            employment_status=e["employment_status"], join_date=_d(e["join_date"]),
            available_hours_per_week=e["available_hours_per_week"],
        )
        db.add(emp)
        for skill_name, prof, years in e["skills"]:
            db.add(EmployeeSkill(employee_id=e["id"], skill_name=skill_name, proficiency=prof, years_experience=years))
        for cert_name, issued, expiry in e["certs"]:
            db.add(EmployeeCertification(employee_id=e["id"], name=cert_name, issued_date=_d(issued), expiry_date=_d(expiry)))
        for h in e["history"]:
            db.add(EmployeeProjectHistory(
                employee_id=e["id"], project_name=h["project_name"], role=h["role"],
                technologies=h["technologies"], responsibilities=h["responsibilities"],
                start_date=_d(h["start_date"]), end_date=_d(h["end_date"]), outcome_rating=h["outcome_rating"],
            ))
        for p in e["performance"]:
            db.add(EmployeePerformance(
                employee_id=e["id"], review_period=p["review_period"], quality_score=p["quality_score"],
                delivery_score=p["delivery_score"], manager_eval_score=p["manager_eval_score"], notes=p["notes"],
            ))
        for a in e["availability"]:
            db.add(EmployeeAvailability(
                employee_id=e["id"], date_from=_d(a["date_from"]), date_to=_d(a["date_to"]),
                type=a["type"], reason=a["reason"],
            ))
    db.commit()
    print(f"Seeded {len(seed_data.EMPLOYEES)} employees.")


def seed_legacy_projects(db: Session) -> None:
    if db.query(Project).filter(Project.status == "RUNNING").count() > 0:
        print("Legacy projects already seeded, skipping.")
        return

    for lp in seed_data.LEGACY_PROJECTS:
        proj = Project(
            name=lp["name"], description=lp["description"], start_date=_d(lp["start_date"]),
            end_date=_d(lp["end_date"]), status=lp["status"], created_by="seed",
        )
        db.add(proj)
        db.flush()
        activity = ProjectActivity(project_id=proj.id, name=lp["activity_name"], description="", phase="Ongoing")
        db.add(activity)
        db.flush()
        for a in lp["assignments"]:
            db.add(ProjectAssignment(
                project_id=proj.id, activity_id=activity.id, employee_id=a["employee_id"],
                raci_role=a["raci_role"], is_primary=a["is_primary"], status="CONFIRMED",
                allocated_hours_per_week=a["allocated_hours_per_week"],
                reason="Pre-existing ongoing assignment (seed data).",
            ))
    db.commit()
    print(f"Seeded {len(seed_data.LEGACY_PROJECTS)} legacy/in-flight projects for live workload calculation.")


def seed_admin_user(db: Session) -> None:
    if db.query(User).count() > 0:
        print("Users already seeded, skipping.")
        return
    u = seed_data.DEFAULT_ADMIN_USER
    db.add(User(email=u["email"], full_name=u["full_name"], password_hash=hash_password(u["password"]), role=u["role"]))
    db.commit()
    print(f"Seeded admin user: {u['email']} / {u['password']} (change after first login).")


def seed_sample_proposals() -> None:
    import os
    out_dir = os.path.join(os.path.dirname(__file__), "..", "..", "..", "sample_data", "proposals")
    out_dir = os.path.abspath(out_dir)

    expected = ["customer_loyalty_platform_proposal.pdf", "hr_analytics_platform_proposal.pdf"]
    if os.path.isdir(out_dir) and all(os.path.exists(os.path.join(out_dir, f)) for f in expected):
        print(f"Sample proposal PDFs already present in {out_dir}, skipping.")
        return

    try:
        paths = generate_all(out_dir)
        print(f"Generated {len(paths)} sample proposal PDFs in {out_dir}")
    except OSError as exc:
        # Non-fatal: this only affects the bind-mounted host copy used for
        # convenience uploads via the UI file picker. The DB seed (employees,
        # legacy projects, admin user) already succeeded regardless.
        print(f"Warning: could not write sample proposal PDFs to {out_dir} ({exc}). Skipping.")


def run() -> None:
    create_all()
    db = SessionLocal()
    try:
        seed_employees(db)
        seed_legacy_projects(db)
        seed_admin_user(db)
    finally:
        db.close()
    seed_sample_proposals()


if __name__ == "__main__":
    run()
