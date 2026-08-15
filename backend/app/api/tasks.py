from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.deps import get_current_user
from app.db.session import get_db
from app.models.employee import Employee
from app.models.execution import (
    ProjectMilestone,
    ProjectTask,
    TaskAssignment,
    TaskComment,
    TaskDependency,
)
from app.models.project import Project
from app.models.user import User
from app.services.dependency_graph import (
    get_project_dependency_graph,
    validate_project_dependency_graph,
    would_create_cycle,
)
from app.services.task_status import record_status_change
from app.schemas.task import (
    TaskAssignmentCreate,
    TaskAssignmentOut,
    TaskAssignmentUpdate,
    TaskCommentCreate,
    TaskCommentOut,
    TaskCreate,
    TaskDependencyCreate,
    TaskDependencyOut,
    TaskOut,
    TaskStatusHistoryOut,
    TaskUpdate,
)

router = APIRouter(prefix="/api", tags=["tasks"])

VALID_DEPENDENCY_TYPES = {"FS", "SS", "FF", "SF"}


def _get_project_or_404(db: Session, project_id: int) -> Project:
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(404, "Project not found")
    return project


def _get_task_or_404(db: Session, task_id: int) -> ProjectTask:
    task = db.get(ProjectTask, task_id)
    if not task:
        raise HTTPException(404, "Task not found")
    return task




# --- Tasks -------------------------------------------------------------

@router.post("/projects/{project_id}/tasks", response_model=TaskOut)
def create_task(
    project_id: int,
    payload: TaskCreate,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    _get_project_or_404(db, project_id)

    if payload.milestone_id is not None:
        milestone = db.get(ProjectMilestone, payload.milestone_id)
        if not milestone or milestone.project_id != project_id:
            raise HTTPException(400, "milestone_id does not belong to this project")

    if payload.parent_task_id is not None:
        parent = db.get(ProjectTask, payload.parent_task_id)
        if not parent or parent.project_id != project_id:
            raise HTTPException(400, "parent_task_id does not belong to this project")

    task = ProjectTask(project_id=project_id, **payload.model_dump())
    # A freshly created task has done none of its estimated work yet -- default
    # remaining_hours to the full estimate rather than the column's bare 0.0
    # default, which would otherwise misread as "already complete" the moment
    # anything (e.g. Phase 10's progress tracking) looks at remaining_hours.
    # Mirrors what app/services/wbs_generator.py already does for generated tasks.
    task.remaining_hours = payload.estimated_hours
    db.add(task)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, f"Task code '{payload.task_code}' already exists in this project")
    db.refresh(task)
    return TaskOut.model_validate(task)


@router.get("/projects/{project_id}/tasks", response_model=list[TaskOut])
def list_tasks(
    project_id: int,
    milestone_id: int | None = None,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    _get_project_or_404(db, project_id)
    q = db.query(ProjectTask).filter(ProjectTask.project_id == project_id)
    if milestone_id is not None:
        q = q.filter(ProjectTask.milestone_id == milestone_id)
    tasks = q.order_by(ProjectTask.id.asc()).all()
    return [TaskOut.model_validate(t) for t in tasks]


@router.get("/tasks/{task_id}", response_model=TaskOut)
def get_task(task_id: int, db: Session = Depends(get_db), _user: User = Depends(get_current_user)):
    task = _get_task_or_404(db, task_id)
    return TaskOut.model_validate(task)


@router.patch("/tasks/{task_id}", response_model=TaskOut)
def update_task(
    task_id: int,
    payload: TaskUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    task = _get_task_or_404(db, task_id)
    updates = payload.model_dump(exclude_unset=True)

    if "milestone_id" in updates and updates["milestone_id"] is not None:
        milestone = db.get(ProjectMilestone, updates["milestone_id"])
        if not milestone or milestone.project_id != task.project_id:
            raise HTTPException(400, "milestone_id does not belong to this project")

    if "parent_task_id" in updates and updates["parent_task_id"] is not None:
        if updates["parent_task_id"] == task.id:
            raise HTTPException(400, "A task cannot be its own parent")
        parent = db.get(ProjectTask, updates["parent_task_id"])
        if not parent or parent.project_id != task.project_id:
            raise HTTPException(400, "parent_task_id does not belong to this project")

    new_status = updates.pop("status", None)
    for field, value in updates.items():
        setattr(task, field, value)
    if new_status is not None:
        record_status_change(db, task, new_status, changed_by=user.email)

    db.add(task)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, f"Task code '{updates.get('task_code')}' already exists in this project")
    db.refresh(task)
    return TaskOut.model_validate(task)


@router.delete("/tasks/{task_id}", status_code=204)
def delete_task(task_id: int, db: Session = Depends(get_db), _user: User = Depends(get_current_user)):
    task = _get_task_or_404(db, task_id)
    db.delete(task)
    db.commit()


@router.get("/tasks/{task_id}/status-history", response_model=list[TaskStatusHistoryOut])
def get_task_status_history(task_id: int, db: Session = Depends(get_db), _user: User = Depends(get_current_user)):
    task = _get_task_or_404(db, task_id)
    return [TaskStatusHistoryOut.model_validate(h) for h in task.status_history]


# --- Dependencies --------------------------------------------------------

@router.post("/task-dependencies", response_model=TaskDependencyOut)
def create_dependency(
    payload: TaskDependencyCreate,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    if payload.dependency_type not in VALID_DEPENDENCY_TYPES:
        raise HTTPException(400, f"dependency_type must be one of {sorted(VALID_DEPENDENCY_TYPES)}")
    if payload.predecessor_task_id == payload.successor_task_id:
        raise HTTPException(400, "A task cannot depend on itself")

    predecessor = _get_task_or_404(db, payload.predecessor_task_id)
    successor = _get_task_or_404(db, payload.successor_task_id)
    if predecessor.project_id != successor.project_id:
        raise HTTPException(400, "Both tasks must belong to the same project")

    if would_create_cycle(db, predecessor.project_id, payload.predecessor_task_id, payload.successor_task_id):
        raise HTTPException(400, "This dependency would create a cycle in the project's dependency graph")

    dependency = TaskDependency(**payload.model_dump())
    db.add(dependency)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "This dependency already exists")
    db.refresh(dependency)
    return TaskDependencyOut.model_validate(dependency)


@router.get("/tasks/{task_id}/dependencies")
def list_task_dependencies(task_id: int, db: Session = Depends(get_db), _user: User = Depends(get_current_user)):
    task = _get_task_or_404(db, task_id)
    return {
        "predecessors": [TaskDependencyOut.model_validate(d) for d in task.dependencies_in],
        "successors": [TaskDependencyOut.model_validate(d) for d in task.dependencies_out],
    }


@router.delete("/task-dependencies/{dependency_id}", status_code=204)
def delete_dependency(dependency_id: int, db: Session = Depends(get_db), _user: User = Depends(get_current_user)):
    dependency = db.get(TaskDependency, dependency_id)
    if not dependency:
        raise HTTPException(404, "Dependency not found")
    db.delete(dependency)
    db.commit()


@router.get("/projects/{project_id}/dependency-graph")
def get_dependency_graph(project_id: int, db: Session = Depends(get_db), _user: User = Depends(get_current_user)):
    _get_project_or_404(db, project_id)
    return get_project_dependency_graph(db, project_id)


@router.get("/projects/{project_id}/dependency-graph/validate")
def validate_dependency_graph(project_id: int, db: Session = Depends(get_db), _user: User = Depends(get_current_user)):
    _get_project_or_404(db, project_id)
    errors = validate_project_dependency_graph(db, project_id)
    return {"valid": len(errors) == 0, "errors": errors}


# --- Assignments ---------------------------------------------------------

@router.post("/tasks/{task_id}/assignments", response_model=TaskAssignmentOut)
def create_assignment(
    task_id: int,
    payload: TaskAssignmentCreate,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    _get_task_or_404(db, task_id)
    employee = db.get(Employee, payload.employee_id)
    if not employee:
        raise HTTPException(404, "Employee not found")

    assignment = TaskAssignment(task_id=task_id, **payload.model_dump())
    db.add(assignment)
    db.commit()
    db.refresh(assignment)
    return TaskAssignmentOut.model_validate(assignment)


@router.get("/tasks/{task_id}/assignments", response_model=list[TaskAssignmentOut])
def list_assignments(task_id: int, db: Session = Depends(get_db), _user: User = Depends(get_current_user)):
    task = _get_task_or_404(db, task_id)
    return [TaskAssignmentOut.model_validate(a) for a in task.assignments]


@router.patch("/task-assignments/{assignment_id}", response_model=TaskAssignmentOut)
def update_assignment(
    assignment_id: int,
    payload: TaskAssignmentUpdate,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    assignment = db.get(TaskAssignment, assignment_id)
    if not assignment:
        raise HTTPException(404, "Assignment not found")
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(assignment, field, value)
    db.add(assignment)
    db.commit()
    db.refresh(assignment)
    return TaskAssignmentOut.model_validate(assignment)


@router.delete("/task-assignments/{assignment_id}", status_code=204)
def delete_assignment(assignment_id: int, db: Session = Depends(get_db), _user: User = Depends(get_current_user)):
    assignment = db.get(TaskAssignment, assignment_id)
    if not assignment:
        raise HTTPException(404, "Assignment not found")
    db.delete(assignment)
    db.commit()


# --- Comments --------------------------------------------------------------

@router.post("/tasks/{task_id}/comments", response_model=TaskCommentOut)
def create_comment(
    task_id: int,
    payload: TaskCommentCreate,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    _get_task_or_404(db, task_id)
    comment = TaskComment(task_id=task_id, **payload.model_dump())
    db.add(comment)
    db.commit()
    db.refresh(comment)
    return TaskCommentOut.model_validate(comment)


@router.get("/tasks/{task_id}/comments", response_model=list[TaskCommentOut])
def list_comments(task_id: int, db: Session = Depends(get_db), _user: User = Depends(get_current_user)):
    task = _get_task_or_404(db, task_id)
    return [TaskCommentOut.model_validate(c) for c in task.comments]
