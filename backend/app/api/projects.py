import os
import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, UploadFile, File, Form
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.deps import get_current_user
from app.db.session import get_db
from app.models.agent_run import AgentRun, ValidationResult
from app.models.employee import Employee
from app.models.project import Project, ProjectActivity, ProjectAssignment
from app.models.user import User
from app.schemas.project import AgentRunOut, ProjectCreate, ProjectOut, ProjectUploadResponse
from app.services.pipeline_runner import run_pipeline_for_project

router = APIRouter(prefix="/api/projects", tags=["projects"])
settings = get_settings()


@router.get("", response_model=list[ProjectOut])
def list_projects(db: Session = Depends(get_db), _user: User = Depends(get_current_user)):
    projects = db.query(Project).order_by(Project.created_at.desc()).all()
    return [ProjectOut.model_validate(p) for p in projects]


@router.post("", response_model=ProjectOut)
def create_project(
    payload: ProjectCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Plain project creation for the task-based execution flow (Phases 1-14),
    which needs no proposal PDF -- WBS can be built manually or generated from
    extracted_requirements_json set some other way. Distinct from /upload,
    which drives the OLD activity-based pipeline end to end."""
    project = Project(
        name=payload.name, description=payload.description,
        start_date=payload.start_date, end_date=payload.end_date,
        created_by=user.email,
    )
    db.add(project)
    db.commit()
    db.refresh(project)
    return ProjectOut.model_validate(project)


@router.post("/upload", response_model=ProjectUploadResponse)
def upload_proposal(
    file: UploadFile = File(...),
    name: str | None = Form(None),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    if not file.filename.lower().endswith(".pdf"):
        raise HTTPException(400, "Only PDF proposal files are supported")

    os.makedirs(settings.STORAGE_DIR, exist_ok=True)
    stored_name = f"{uuid.uuid4().hex}_{file.filename}"
    stored_path = os.path.join(settings.STORAGE_DIR, stored_name)
    with open(stored_path, "wb") as f:
        f.write(file.file.read())

    project = Project(
        name=name or file.filename.rsplit(".", 1)[0],
        status="UPLOADED",
        proposal_pdf_path=stored_path,
        created_by=user.email,
    )
    db.add(project)
    db.commit()
    db.refresh(project)
    return ProjectUploadResponse(project=ProjectOut.model_validate(project), message="Proposal uploaded. Call /run to start the agent pipeline.")


@router.post("/{project_id}/run")
def run_project_pipeline(
    project_id: int,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(404, "Project not found")
    if project.status == "RUNNING" or project.status == "ANALYZING":
        raise HTTPException(409, "Pipeline is already running for this project")

    project.status = "ANALYZING"
    db.add(project)
    db.commit()

    background_tasks.add_task(run_pipeline_for_project, project_id, project.proposal_pdf_path)
    return {"project_id": project_id, "status": "PIPELINE_STARTED"}


@router.get("/{project_id}", response_model=ProjectOut)
def get_project(project_id: int, db: Session = Depends(get_db), _user: User = Depends(get_current_user)):
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(404, "Project not found")
    return ProjectOut.model_validate(project)


@router.get("/{project_id}/requirements")
def get_requirements(project_id: int, db: Session = Depends(get_db), _user: User = Depends(get_current_user)):
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(404, "Project not found")
    activities = db.query(ProjectActivity).filter(ProjectActivity.project_id == project_id).all()
    return {
        "requirements": project.extracted_requirements_json,
        "activities": [
            {"id": a.id, "name": a.name, "description": a.description, "required_skills": a.required_skills_json, "phase": a.phase}
            for a in activities
        ],
    }


def _latest_run(db: Session, project_id: int, agent_name: str) -> AgentRun | None:
    return (
        db.query(AgentRun)
        .filter(AgentRun.project_id == project_id, AgentRun.agent_name == agent_name)
        .order_by(AgentRun.sequence.desc())
        .first()
    )


@router.get("/{project_id}/agent-runs", response_model=list[AgentRunOut])
def get_agent_runs(project_id: int, db: Session = Depends(get_db), _user: User = Depends(get_current_user)):
    runs = (
        db.query(AgentRun)
        .filter(AgentRun.project_id == project_id)
        .order_by(AgentRun.sequence.asc())
        .all()
    )
    return [AgentRunOut.model_validate(r) for r in runs]


@router.get("/{project_id}/agent-output/{agent_name}")
def get_agent_output(project_id: int, agent_name: str, db: Session = Depends(get_db), _user: User = Depends(get_current_user)):
    run = _latest_run(db, project_id, agent_name)
    if not run:
        raise HTTPException(404, f"No run found for agent '{agent_name}' on this project")
    return AgentRunOut.model_validate(run)


@router.get("/{project_id}/raci-matrix")
def get_raci_matrix(project_id: int, db: Session = Depends(get_db), _user: User = Depends(get_current_user)):
    rows = (
        db.query(ProjectAssignment)
        .filter(ProjectAssignment.project_id == project_id)
        .all()
    )
    employees = {e.id: e.name for e in db.query(Employee).all()}
    activities = {a.id: a.name for a in db.query(ProjectActivity).filter(ProjectActivity.project_id == project_id).all()}
    return [
        {
            "activity_id": r.activity_id, "activity_name": activities.get(r.activity_id, ""),
            "employee_id": r.employee_id, "employee_name": employees.get(r.employee_id, ""),
            "raci_role": r.raci_role, "is_primary": r.is_primary, "is_backup": r.is_backup,
            "is_alternative": r.is_alternative, "score": r.score, "status": r.status,
        }
        for r in rows
    ]


@router.get("/{project_id}/recommendations")
def get_recommendations(project_id: int, db: Session = Depends(get_db), _user: User = Depends(get_current_user)):
    run = _latest_run(db, project_id, "RACI Super Agent")
    if not run:
        raise HTTPException(404, "RACI Super Agent has not produced a final assignment yet")
    return run.output_json


@router.get("/{project_id}/validation")
def get_validation(project_id: int, db: Session = Depends(get_db), _user: User = Depends(get_current_user)):
    rows = db.query(ValidationResult).filter(ValidationResult.project_id == project_id).all()
    employees = {e.id: e.name for e in db.query(Employee).all()}
    activities = {a.id: a.name for a in db.query(ProjectActivity).filter(ProjectActivity.project_id == project_id).all()}
    return [
        {
            "employee_id": r.employee_id, "employee_name": employees.get(r.employee_id, ""),
            "activity_id": r.activity_id, "activity_name": activities.get(r.activity_id, ""),
            "validation": r.validation, "confidence": r.confidence,
            "evidence": r.evidence_json, "missing_requirements": r.missing_requirements_json,
            "reason": r.reason, "created_at": r.created_at,
        }
        for r in rows
    ]


@router.get("/{project_id}/evidence")
def get_evidence(project_id: int, employee_id: str | None = None, query: str | None = None,
                  db: Session = Depends(get_db), _user: User = Depends(get_current_user)):
    from app.rag.retriever import retrieve_proposal_context, retrieve_skill_evidence, retrieve_employee_history_evidence

    q = query or "project requirements and skills"
    proposal_hits = retrieve_proposal_context(project_id, q, k=5)
    result = {"proposal_evidence": proposal_hits}
    if employee_id:
        result["skill_evidence"] = retrieve_skill_evidence(employee_id, k=3)
        result["history_evidence"] = retrieve_employee_history_evidence(employee_id, q, k=3)
    return result
