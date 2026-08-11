"""AI Assistant -- a RAG + DB grounded Q&A endpoint, not a generic chatbot.
It answers strictly from retrieved proposal chunks and this project's actual
stored agent decisions/validation/audit rows, so it can answer questions like
"why wasn't E103 selected for the API activity?" with real evidence."""
import re

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.agents.llm import get_llm_client
from app.core.deps import get_current_user
from app.db.session import get_db
from app.models.agent_run import AgentRun, AuditLog, ValidationResult
from app.models.employee import Employee
from app.models.project import Project, ProjectActivity, ProjectAssignment
from app.models.user import User
from app.rag.retriever import retrieve_proposal_context

router = APIRouter(prefix="/api/assistant", tags=["assistant"])

SYSTEM_PROMPT = (
    "You are the AI Assistant for a RACI project-assignment system. Answer the user's question "
    "using ONLY the context provided below (proposal excerpts, agent decisions, validation results, "
    "and assignment records). If the context does not contain the answer, say so explicitly instead "
    "of guessing. Always be specific: cite employee IDs, activity names and scores from the context."
)

ANSWER_SCHEMA = {
    "type": "object",
    "properties": {
        "answer": {"type": "string"},
        "citations": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["answer", "citations"],
}

_EMPLOYEE_ID_RE = re.compile(r"\bE\d{3}\b")


class AssistantQuery(BaseModel):
    question: str
    project_id: int | None = None


@router.post("/query")
def query_assistant(payload: AssistantQuery, db: Session = Depends(get_db), _user: User = Depends(get_current_user)):
    if not payload.question.strip():
        raise HTTPException(400, "question must not be empty")

    context_lines = []

    if payload.project_id is not None:
        project = db.get(Project, payload.project_id)
        if not project:
            raise HTTPException(404, "Project not found")
        context_lines.append(f"Project: {project.name} (status={project.status})")
        if project.extracted_requirements_json:
            req = project.extracted_requirements_json
            context_lines.append(f"Business objective: {req.get('business_objective', '')}")
            context_lines.append(f"Required skills: {', '.join(req.get('skills', []))}")

        proposal_hits = retrieve_proposal_context(payload.project_id, payload.question, k=4)
        for h in proposal_hits:
            context_lines.append(f"[Proposal excerpt] {h['document']}")

        activities = {a.id: a.name for a in db.query(ProjectActivity).filter(ProjectActivity.project_id == payload.project_id).all()}
        assignments = db.query(ProjectAssignment).filter(ProjectAssignment.project_id == payload.project_id).all()
        for a in assignments:
            context_lines.append(
                f"[Assignment] Activity '{activities.get(a.activity_id, '')}': {a.employee_id} role={a.raci_role} "
                f"score={a.score} primary={a.is_primary} backup={a.is_backup}"
            )

        validations = db.query(ValidationResult).filter(ValidationResult.project_id == payload.project_id).all()
        for v in validations:
            context_lines.append(
                f"[Validation] {v.employee_id} on activity_id={v.activity_id}: {v.validation} "
                f"(confidence={v.confidence}) -- {v.reason}"
            )

    mentioned_employees = set(_EMPLOYEE_ID_RE.findall(payload.question.upper()))
    for eid in mentioned_employees:
        emp = db.get(Employee, eid)
        if not emp:
            continue
        context_lines.append(f"[Employee] {eid} = {emp.name}, {emp.role}, {emp.department}, status={emp.employment_status}")
        q = db.query(AuditLog).filter(AuditLog.employee_id == eid)
        if payload.project_id is not None:
            q = q.filter(AuditLog.project_id == payload.project_id)
        for log in q.order_by(AuditLog.timestamp.desc()).limit(5).all():
            context_lines.append(f"[Audit] {eid} -- {log.agent_name}: {log.decision} (validation={log.validation}, reason={log.reason})")

    if not context_lines:
        context_lines.append("No project_id or employee IDs were given; only general system knowledge is available.")

    client = get_llm_client()
    user_prompt = f"Context:\n" + "\n".join(context_lines) + f"\n\nQuestion: {payload.question}"
    response = client.structured(SYSTEM_PROMPT, user_prompt, ANSWER_SCHEMA)

    return {
        "answer": response.get("answer", ""),
        "citations": response.get("citations", []),
        "context_used": context_lines,
    }
