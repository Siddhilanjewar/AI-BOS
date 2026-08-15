"""WBS generation service (Phase 3): turns a project's already-extracted
requirements (Project.extracted_requirements_json, produced by the existing
Project Analyzer Agent) into a project-specific work breakdown structure --
milestones, tasks, and their dependencies -- persisted as ProjectMilestone /
ProjectTask / TaskDependency rows.

This is a plain Python service, not a LangGraph agent node (see the Phase 1
plan: "no new LangGraph agents"). It reuses the existing provider-agnostic
LLM client for the one qualitative step -- proposing a *candidate* WBS
structure from free-text requirements -- and then validates that candidate
deterministically in Python before anything is persisted. The LLM never
decides final durations, dependency correctness, or scheduling; it only
proposes a starting point that Python checks and either accepts whole or
rejects whole (nothing partially-invalid is ever persisted).
"""
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.agents.llm import get_llm_client
from app.models.agent_run import AuditLog
from app.models.execution import ProjectMilestone, ProjectTask, TaskDependency
from app.models.project import Project
from app.services.dependency_utils import detect_cycle
from app.services.wbs_schemas import WBSCandidate

# Guards against an obviously nonsensical LLM value (e.g. a typo'd extra
# zero). This is NOT a scheduling or estimation decision -- that's Phase 5's
# Duration Estimator, which refines the provisional estimate stored here.
MAX_SANE_TASK_HOURS = 2000.0

WBS_GENERATION_SCHEMA = {
    "type": "object",
    "properties": {
        "milestones": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "description": {"type": "string"},
                    "sequence": {"type": "integer"},
                    "tasks": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "task_code": {"type": "string", "description": "Short unique code within this project, e.g. T1, T2"},
                                "name": {"type": "string"},
                                "description": {"type": "string"},
                                "task_type": {"type": "string", "description": "e.g. Design, Development, Testing, Deployment, Research, Documentation -- whatever fits this specific project, not a fixed list"},
                                "priority": {"type": "string", "enum": ["LOW", "MEDIUM", "HIGH", "CRITICAL"]},
                                "required_role": {"type": "string"},
                                "required_skills": {"type": "array", "items": {"type": "string"}},
                                "estimated_hours": {"type": "number", "description": "Rough effort estimate in hours based on this task's scope and complexity"},
                                "depends_on": {"type": "array", "items": {"type": "string"}, "description": "task_codes of tasks that must finish before this one can start"},
                            },
                            "required": ["task_code", "name", "description", "task_type", "priority",
                                         "required_role", "required_skills", "estimated_hours", "depends_on"],
                        },
                    },
                },
                "required": ["name", "description", "sequence", "tasks"],
            },
        },
    },
    "required": ["milestones"],
}

SYSTEM_PROMPT = (
    "You are generating a project-specific Work Breakdown Structure (WBS). "
    "Read the project's requirements, deliverables, technologies, and phases below, and propose "
    "the milestones and tasks actually needed to deliver THIS project -- do not copy a generic "
    "template. Different kinds of projects (e-commerce, machine learning, data analytics, mobile "
    "apps, banking, etc.) require genuinely different tasks; base the WBS on what this specific "
    "project needs. Each task must have a short unique task_code (e.g. T1, T2, T3), a realistic "
    "effort estimate in hours, and depends_on listing the task_codes of any tasks that must finish "
    "first. Only propose dependencies that make real logical sense (e.g. you cannot test something "
    "before it is built)."
)


class WBSGenerationError(Exception):
    def __init__(self, errors: list[str]):
        super().__init__("; ".join(errors))
        self.errors = errors


def _build_user_prompt(project: Project) -> str:
    req = project.extracted_requirements_json or {}
    lines = [
        f"Project name: {project.name}",
        f"Business objective: {req.get('business_objective') or project.description}",
        f"Deliverables: {', '.join(req.get('deliverables', [])) or 'not specified'}",
        f"Technologies: {', '.join(req.get('technologies', [])) or 'not specified'}",
        f"Roles involved: {', '.join(req.get('roles', [])) or 'not specified'}",
        f"Required skills: {', '.join(req.get('skills', [])) or 'not specified'}",
        f"Known phases: {', '.join(req.get('timeline', {}).get('phases', [])) or 'not specified'}",
        f"Responsibilities: {', '.join(req.get('responsibilities', [])) or 'not specified'}",
    ]
    if project.start_date and project.end_date:
        lines.append(f"Target timeline: {project.start_date.isoformat()} to {project.end_date.isoformat()}")
    return "\n".join(lines) + "\n\nPropose the work breakdown structure for this project."


def _validate_candidate_semantics(candidate: WBSCandidate) -> list[str]:
    """Cross-field checks Pydantic field validators can't express: duplicate
    task codes, dangling/self dependency references, dependency cycles."""
    errors: list[str] = []

    all_codes: set[str] = {
        task.task_code for milestone in candidate.milestones for task in milestone.tasks
    }
    if not all_codes:
        return ["WBS candidate contains no tasks"]

    seen_codes: set[str] = set()
    edges: list[tuple[str, str]] = []

    for milestone in candidate.milestones:
        for task in milestone.tasks:
            if task.task_code in seen_codes:
                errors.append(f"Duplicate task_code '{task.task_code}'")
            seen_codes.add(task.task_code)

            if task.estimated_hours > MAX_SANE_TASK_HOURS:
                errors.append(f"Task '{task.task_code}' estimated_hours {task.estimated_hours} exceeds sanity bound of {MAX_SANE_TASK_HOURS}")

            for dep_code in task.depends_on:
                if dep_code == task.task_code:
                    errors.append(f"Task '{task.task_code}' cannot depend on itself")
                elif dep_code not in all_codes:
                    errors.append(f"Task '{task.task_code}' depends on unknown task_code '{dep_code}'")
                else:
                    edges.append((dep_code, task.task_code))

    if not errors:
        cycle = detect_cycle(edges)
        if cycle:
            errors.append(f"Dependency cycle detected: {' -> '.join(cycle)}")

    return errors


def generate_wbs(db: Session, project_id: int, *, persist: bool = True) -> dict:
    """Generates (and, by default, persists) a WBS for the given project.

    Raises ValueError if the project isn't ready, or WBSGenerationError if
    the LLM's candidate fails structural or semantic validation -- nothing
    is ever persisted from an invalid candidate.
    """
    project = db.get(Project, project_id)
    if not project:
        raise ValueError(f"Project {project_id} not found")
    if not project.extracted_requirements_json:
        raise ValueError("Project has no extracted requirements yet -- run the analysis pipeline first")

    client = get_llm_client()
    raw = client.structured(
        system=SYSTEM_PROMPT,
        user=_build_user_prompt(project),
        json_schema=WBS_GENERATION_SCHEMA,
    )

    try:
        candidate = WBSCandidate.model_validate(raw)
    except ValidationError as exc:
        errors = [f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in exc.errors()]
        _log_audit(db, project_id, success=False, errors=errors)
        raise WBSGenerationError(errors) from exc

    semantic_errors = _validate_candidate_semantics(candidate)
    if semantic_errors:
        _log_audit(db, project_id, success=False, errors=semantic_errors)
        raise WBSGenerationError(semantic_errors)

    task_count = sum(len(m.tasks) for m in candidate.milestones)

    if not persist:
        _log_audit(db, project_id, success=True, errors=[], task_count=task_count, dry_run=True)
        return {"milestones": len(candidate.milestones), "tasks": task_count, "dependencies": None, "persisted": False}

    milestones_created, tasks_created, dependencies_created = _persist_candidate(db, project_id, candidate)
    _log_audit(db, project_id, success=True, errors=[], task_count=tasks_created)
    return {
        "milestones": milestones_created,
        "tasks": tasks_created,
        "dependencies": dependencies_created,
        "persisted": True,
    }


def _persist_candidate(db: Session, project_id: int, candidate: WBSCandidate) -> tuple[int, int, int]:
    task_by_code: dict[str, ProjectTask] = {}
    milestones_created = 0
    tasks_created = 0

    for m in candidate.milestones:
        milestone = ProjectMilestone(
            project_id=project_id,
            name=m.name,
            description=m.description,
            sequence=m.sequence,
        )
        db.add(milestone)
        db.flush()
        milestones_created += 1

        for t in m.tasks:
            task = ProjectTask(
                project_id=project_id,
                milestone_id=milestone.id,
                task_code=t.task_code,
                name=t.name,
                description=t.description,
                task_type=t.task_type,
                priority=t.priority,
                required_role=t.required_role,
                required_skills_json=t.required_skills,
                estimated_hours=t.estimated_hours,
                remaining_hours=t.estimated_hours,
            )
            db.add(task)
            db.flush()
            task_by_code[t.task_code] = task
            tasks_created += 1

    dependencies_created = 0
    for m in candidate.milestones:
        for t in m.tasks:
            successor = task_by_code[t.task_code]
            for dep_code in t.depends_on:
                predecessor = task_by_code[dep_code]
                db.add(TaskDependency(predecessor_task_id=predecessor.id, successor_task_id=successor.id))
                dependencies_created += 1

    db.commit()
    return milestones_created, tasks_created, dependencies_created


def _log_audit(db: Session, project_id: int, *, success: bool, errors: list[str], task_count: int = 0, dry_run: bool = False) -> None:
    if success:
        decision = f"Generated WBS with {task_count} task(s)" + (" (dry run, not persisted)" if dry_run else "")
        reason = "LLM-proposed WBS candidate passed structural and semantic validation."
    else:
        decision = "WBS generation failed validation"
        reason = "; ".join(errors)
    db.add(AuditLog(
        project_id=project_id,
        agent_name="WBS Generator",
        decision=decision,
        evidence_json=errors or None,
        validation="PASS" if success else "FAIL",
        reason=reason,
    ))
    db.commit()
