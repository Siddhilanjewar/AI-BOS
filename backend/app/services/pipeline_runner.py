"""Entry point invoked by the API (as a background task) to run the full
multi-agent pipeline for one project."""
import logging

from app.agents.graph import get_pipeline
from app.db.session import SessionLocal
from app.models.project import Project

logger = logging.getLogger(__name__)


def run_pipeline_for_project(project_id: int, proposal_path: str) -> None:
    db = SessionLocal()
    try:
        initial_state = {
            "project_id": project_id,
            "db": db,
            "proposal_path": proposal_path,
            "agent_trace": [],
            "errors": [],
        }
        pipeline = get_pipeline()
        pipeline.invoke(initial_state, config={"recursion_limit": 50})
    except Exception:
        logger.exception("Pipeline failed for project %s", project_id)
        project = db.get(Project, project_id)
        if project:
            project.status = "FAILED"
            db.add(project)
            db.commit()
        raise
    finally:
        db.close()
