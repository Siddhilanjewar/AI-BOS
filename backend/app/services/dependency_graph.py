"""Dependency-graph read/validation service for a project's persisted
TaskDependency edges (Phase 4). Reuses the same cycle-detection algorithm
Phase 3 uses for in-memory LLM-proposed WBS candidates
(app/services/dependency_utils.py::detect_cycle), just sourced from the
database instead of an LLM candidate.

Every TaskDependency row is created through /api/task-dependencies, which
already guarantees predecessor and successor belong to the same project
(app/api/tasks.py::create_dependency) -- so filtering edges by the
predecessor's project_id is sufficient to get exactly that project's graph.
"""
from sqlalchemy.orm import Session

from app.models.execution import ProjectTask, TaskDependency
from app.services.dependency_utils import detect_cycle


def _project_dependencies(db: Session, project_id: int) -> list[TaskDependency]:
    return (
        db.query(TaskDependency)
        .join(ProjectTask, TaskDependency.predecessor_task_id == ProjectTask.id)
        .filter(ProjectTask.project_id == project_id)
        .all()
    )


def get_project_dependency_graph(db: Session, project_id: int) -> dict:
    """Returns the full dependency graph for a project: nodes (tasks) and
    edges (dependencies), suitable for a frontend graph visualization."""
    tasks = db.query(ProjectTask).filter(ProjectTask.project_id == project_id).all()
    dependencies = _project_dependencies(db, project_id)

    nodes = [
        {
            "id": t.id, "task_code": t.task_code, "name": t.name, "status": t.status,
            "milestone_id": t.milestone_id, "is_critical": t.is_critical,
        }
        for t in tasks
    ]
    edges = [
        {
            "id": d.id, "predecessor_task_id": d.predecessor_task_id, "successor_task_id": d.successor_task_id,
            "dependency_type": d.dependency_type, "lag_hours": d.lag_hours,
        }
        for d in dependencies
    ]
    return {"nodes": nodes, "edges": edges}


def validate_project_dependency_graph(db: Session, project_id: int) -> list[str]:
    """Validates the persisted dependency graph for a project. Currently only
    checks for cycles -- the one structural property that makes a graph
    unschedulable. Intended to be called by the scheduler (Phase 5) before
    computing the critical path, and available standalone via
    GET /api/projects/{id}/dependency-graph/validate."""
    edges = [(d.predecessor_task_id, d.successor_task_id) for d in _project_dependencies(db, project_id)]
    cycle = detect_cycle(edges)
    if cycle:
        return [f"Dependency cycle detected: {' -> '.join(str(c) for c in cycle)}"]
    return []


def would_create_cycle(db: Session, project_id: int, predecessor_task_id: int, successor_task_id: int) -> bool:
    """Checks whether adding a new edge (predecessor -> successor) to the
    project's EXISTING persisted graph would introduce a cycle. Called by
    the dependency-creation endpoint before the edge is committed."""
    edges = [(d.predecessor_task_id, d.successor_task_id) for d in _project_dependencies(db, project_id)]
    edges.append((predecessor_task_id, successor_task_id))
    return detect_cycle(edges) is not None
