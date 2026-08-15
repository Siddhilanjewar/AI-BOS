from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.deps import get_current_user
from app.db.session import get_db
from app.models.execution import ProjectMilestone, ProjectTask
from app.models.project import Project
from app.models.user import User
from app.services.wbs_generator import WBSGenerationError, generate_wbs

router = APIRouter(prefix="/api", tags=["wbs"])


@router.post("/projects/{project_id}/wbs/generate")
def generate_project_wbs(
    project_id: int,
    persist: bool = True,
    force: bool = False,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(404, "Project not found")
    if not project.extracted_requirements_json:
        raise HTTPException(400, "Project has no extracted requirements yet -- run the analysis pipeline first")

    existing_task_count = db.query(ProjectTask).filter(ProjectTask.project_id == project_id).count()
    if existing_task_count > 0 and not force:
        raise HTTPException(
            409,
            f"Project already has {existing_task_count} task(s). Pass force=true to regenerate "
            "(this deletes the existing WBS-owned milestones and their tasks first).",
        )

    if existing_task_count > 0 and force and persist:
        milestones = db.query(ProjectMilestone).filter(ProjectMilestone.project_id == project_id).all()
        for milestone in milestones:
            db.delete(milestone)
        db.commit()

    try:
        result = generate_wbs(db, project_id, persist=persist)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    except WBSGenerationError as exc:
        raise HTTPException(422, {"message": "Generated WBS failed validation", "errors": exc.errors})
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(502, f"WBS generation failed: {exc}")

    return result
