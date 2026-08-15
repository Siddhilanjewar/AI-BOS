from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.deps import get_current_user
from app.db.session import get_db
from app.models.project import Project
from app.models.user import User
from app.schemas.whatif import WhatIfScenarioIn
from app.services.scheduler import SchedulingError
from app.services.whatif import simulate_what_if

router = APIRouter(prefix="/api", tags=["what-if"])


def _get_project_or_404(db: Session, project_id: int) -> Project:
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(404, "Project not found")
    return project


@router.post("/projects/{project_id}/what-if")
def simulate_what_if_endpoint(
    project_id: int,
    payload: WhatIfScenarioIn,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    _get_project_or_404(db, project_id)
    try:
        return simulate_what_if(
            db, project_id,
            task_hour_overrides=payload.task_hour_overrides,
            exclude_task_codes=payload.exclude_task_codes,
            add_dependencies=[d.model_dump() for d in payload.add_dependencies],
            remove_dependency_ids=payload.remove_dependency_ids,
            project_start_date_override=payload.project_start_date_override,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    except SchedulingError as exc:
        raise HTTPException(422, {"message": "What-if simulation failed schedule validation", "errors": exc.errors})
