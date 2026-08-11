"""1. Project Analyzer Agent -- reads the proposal PDF and extracts a
structured project requirement object."""
import datetime as dt

from app.agents.llm import get_llm_client
from app.agents.schemas import REQUIREMENTS_SCHEMA
from app.agents.state import PipelineState
from app.agents.tracing import trace_agent
from app.models.project import Project, ProjectActivity
from app.rag.loader import load_pdf_text
from app.rag.retriever import index_proposal

SYSTEM_PROMPT = (
    "You are the Project Analyzer Agent in a RACI project-assignment system. "
    "Read the project proposal text and extract a structured requirement object. "
    "Only use information present in the proposal text -- do not invent roles, skills, "
    "dates or activities that are not stated or clearly implied by the text."
)


def _parse_date(s: str | None) -> dt.date | None:
    if not s:
        return None
    try:
        return dt.date.fromisoformat(s.strip())
    except ValueError:
        return None


def run(state: PipelineState) -> PipelineState:
    db = state["db"]
    project_id = state["project_id"]
    proposal_path = state["proposal_path"]

    project = db.get(Project, project_id)
    project.status = "ANALYZING"
    db.add(project)
    db.commit()

    proposal_text = load_pdf_text(proposal_path)
    index_proposal(project_id, proposal_path)  # RAG ingestion for the Evidence page

    with trace_agent(db, project_id, "Project Analyzer Agent", {"proposal_path": proposal_path}) as result:
        client = get_llm_client()
        requirements = client.structured(
            system=SYSTEM_PROMPT,
            user=f"Project proposal text:\n\n{proposal_text}\n\nExtract the structured requirement object.",
            json_schema=REQUIREMENTS_SCHEMA,
        )

        project.name = requirements.get("project_name") or project.name
        project.description = requirements.get("business_objective", "")
        timeline = requirements.get("timeline", {})
        project.start_date = _parse_date(timeline.get("start_date"))
        project.end_date = _parse_date(timeline.get("end_date"))
        project.extracted_requirements_json = requirements
        db.add(project)

        activities_out = []
        for act in requirements.get("activities", []):
            activity = ProjectActivity(
                project_id=project_id,
                name=act.get("name", "Untitled Activity"),
                description=act.get("description", ""),
                required_skills_json=act.get("required_skills", []),
                phase=act.get("phase", ""),
            )
            db.add(activity)
            db.flush()
            activities_out.append({
                "id": activity.id,
                "name": activity.name,
                "description": activity.description,
                "required_skills": activity.required_skills_json,
                "phase": activity.phase,
            })
        db.commit()

        result["output"] = requirements
        result["decision"] = f"Extracted {len(activities_out)} activities, {len(requirements.get('skills', []))} required skills."
        result["evidence"] = [{"source": "proposal_pdf", "path": proposal_path}]
        result["confidence"] = 90.0 if activities_out else 40.0

    state["requirements"] = requirements
    state["activities"] = activities_out
    state.setdefault("agent_trace", []).append({"agent": "Project Analyzer Agent", "status": "COMPLETED"})
    return state
