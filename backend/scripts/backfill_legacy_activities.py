"""One-time, explicitly-invoked backfill: turn existing ProjectActivity rows into the
new ProjectTask model so legacy projects (created before the WBS/task upgrade) show up
consistently in the new task-based pages.

This is NOT run automatically by `alembic upgrade head` or app startup — it must be
run manually by an operator, since it writes new rows derived from existing data and
should be reviewed per-environment before use.

Idempotent: for each project, creates at most one "Legacy Activities" ProjectMilestone,
and skips any ProjectActivity that already has a matching ProjectTask (matched by
task_code "LEGACY-{activity.id}") from a prior run.

Usage:
    python -m scripts.backfill_legacy_activities [--project-id N] [--dry-run]
"""
import argparse

from sqlalchemy.orm import Session

from app.db.session import SessionLocal
from app.models.project import Project, ProjectActivity
from app.models.execution import ProjectMilestone, ProjectTask

LEGACY_MILESTONE_NAME = "Legacy Activities"


def _get_or_create_legacy_milestone(db: Session, project: Project, dry_run: bool) -> ProjectMilestone | None:
    existing = (
        db.query(ProjectMilestone)
        .filter(
            ProjectMilestone.project_id == project.id,
            ProjectMilestone.name == LEGACY_MILESTONE_NAME,
        )
        .first()
    )
    if existing:
        return existing
    if dry_run:
        print(f"  [dry-run] would create milestone '{LEGACY_MILESTONE_NAME}' for project {project.id}")
        return None
    milestone = ProjectMilestone(
        project_id=project.id,
        name=LEGACY_MILESTONE_NAME,
        description="Auto-created to hold ProjectActivity records that predate the WBS/task model.",
        sequence=0,
        status="PLANNED",
    )
    db.add(milestone)
    db.flush()
    return milestone


def backfill_project(db: Session, project: Project, dry_run: bool) -> int:
    activities = db.query(ProjectActivity).filter(ProjectActivity.project_id == project.id).all()
    if not activities:
        return 0

    created = 0
    milestone = None
    for activity in activities:
        task_code = f"LEGACY-{activity.id}"
        existing_task = (
            db.query(ProjectTask)
            .filter(ProjectTask.project_id == project.id, ProjectTask.task_code == task_code)
            .first()
        )
        if existing_task:
            continue

        if milestone is None:
            milestone = _get_or_create_legacy_milestone(db, project, dry_run)
            if milestone is None and dry_run:
                pass  # dry-run: keep going to report what would be created

        if dry_run:
            print(f"  [dry-run] would create task {task_code} '{activity.name}' for project {project.id}")
            created += 1
            continue

        task = ProjectTask(
            project_id=project.id,
            milestone_id=milestone.id if milestone else None,
            task_code=task_code,
            name=activity.name,
            description=activity.description,
            required_skills_json=activity.required_skills_json,
            status="NOT_STARTED",
        )
        db.add(task)
        created += 1

    if not dry_run:
        db.commit()
    return created


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-id", type=int, default=None, help="Only backfill this project id")
    parser.add_argument("--dry-run", action="store_true", help="Report what would be created without writing")
    args = parser.parse_args()

    db = SessionLocal()
    try:
        query = db.query(Project)
        if args.project_id is not None:
            query = query.filter(Project.id == args.project_id)
        projects = query.all()

        total_created = 0
        for project in projects:
            created = backfill_project(db, project, args.dry_run)
            if created:
                print(f"Project {project.id} ({project.name}): {created} legacy task(s) {'would be ' if args.dry_run else ''}created")
            total_created += created

        print(f"\nDone. {total_created} legacy task(s) {'would be ' if args.dry_run else ''}created across {len(projects)} project(s).")
    finally:
        db.close()


if __name__ == "__main__":
    main()
