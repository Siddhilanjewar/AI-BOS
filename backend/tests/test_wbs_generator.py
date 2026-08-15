import pytest
from pydantic import ValidationError

from app.agents import llm as llm_module
from app.agents.llm import MockLLMClient
from app.models.execution import ProjectMilestone, ProjectTask, TaskDependency
from app.models.project import Project
from app.services.dependency_utils import detect_cycle
from app.services.wbs_generator import WBSGenerationError, generate_wbs
from app.services.wbs_schemas import WBSCandidate, WBSTaskCandidate

ECOMMERCE_WBS = {
    "milestones": [
        {
            "name": "Requirements & Design", "description": "", "sequence": 1,
            "tasks": [
                {"task_code": "T1", "name": "Requirement Analysis", "description": "", "task_type": "Analysis",
                 "priority": "HIGH", "required_role": "Business Analyst", "required_skills": ["Requirements Gathering"],
                 "estimated_hours": 20, "depends_on": []},
                {"task_code": "T2", "name": "UI/UX Design", "description": "", "task_type": "Design",
                 "priority": "MEDIUM", "required_role": "Designer", "required_skills": ["Figma"],
                 "estimated_hours": 30, "depends_on": ["T1"]},
            ],
        },
        {
            "name": "Build", "description": "", "sequence": 2,
            "tasks": [
                {"task_code": "T3", "name": "Database Design", "description": "", "task_type": "Development",
                 "priority": "HIGH", "required_role": "Backend Developer", "required_skills": ["SQL"],
                 "estimated_hours": 25, "depends_on": ["T1"]},
                {"task_code": "T4", "name": "Payment Integration", "description": "", "task_type": "Development",
                 "priority": "CRITICAL", "required_role": "Backend Developer", "required_skills": ["Stripe API"],
                 "estimated_hours": 40, "depends_on": ["T3"]},
            ],
        },
    ],
}

ML_WBS = {
    "milestones": [
        {
            "name": "Data Preparation", "description": "", "sequence": 1,
            "tasks": [
                {"task_code": "T1", "name": "Data Collection", "description": "", "task_type": "Data Engineering",
                 "priority": "HIGH", "required_role": "Data Engineer", "required_skills": ["ETL"],
                 "estimated_hours": 20, "depends_on": []},
                {"task_code": "T2", "name": "Data Cleaning", "description": "", "task_type": "Data Engineering",
                 "priority": "HIGH", "required_role": "Data Engineer", "required_skills": ["Pandas"],
                 "estimated_hours": 15, "depends_on": ["T1"]},
            ],
        },
        {
            "name": "Model Development", "description": "", "sequence": 2,
            "tasks": [
                {"task_code": "T3", "name": "Feature Engineering", "description": "", "task_type": "Machine Learning",
                 "priority": "HIGH", "required_role": "ML Engineer", "required_skills": ["scikit-learn"],
                 "estimated_hours": 25, "depends_on": ["T2"]},
                {"task_code": "T4", "name": "Model Training", "description": "", "task_type": "Machine Learning",
                 "priority": "CRITICAL", "required_role": "ML Engineer", "required_skills": ["PyTorch"],
                 "estimated_hours": 40, "depends_on": ["T3"]},
            ],
        },
    ],
}


def _responder(canned):
    return lambda system, user, schema: canned


def _make_project(db_session, name="WBS Test Project", requirements=None) -> Project:
    project = Project(
        name=name,
        status="ANALYZING",
        extracted_requirements_json=requirements or {"business_objective": "test", "deliverables": [], "technologies": []},
    )
    db_session.add(project)
    db_session.commit()
    return project


# --- detect_cycle ---------------------------------------------------------

def test_detect_cycle_returns_none_for_dag():
    edges = [("T1", "T2"), ("T1", "T3"), ("T2", "T4"), ("T3", "T4")]
    assert detect_cycle(edges) is None


def test_detect_cycle_finds_cycle():
    edges = [("T1", "T2"), ("T2", "T3"), ("T3", "T1")]
    cycle = detect_cycle(edges)
    assert cycle is not None
    assert set(cycle) == {"T1", "T2", "T3"}


# --- WBSCandidate pydantic-level validation --------------------------------

def test_wbs_task_candidate_rejects_blank_name():
    with pytest.raises(ValidationError):
        WBSTaskCandidate(task_code="T1", name="   ", estimated_hours=10)


def test_wbs_task_candidate_rejects_nonpositive_hours():
    with pytest.raises(ValidationError):
        WBSTaskCandidate(task_code="T1", name="Task", estimated_hours=0)


# --- generate_wbs: happy path, proves different projects get different structures ---

def test_generate_wbs_persists_different_structures_for_different_projects(db_session):
    ecommerce_project = _make_project(db_session, name="E-commerce Platform")
    ml_project = _make_project(db_session, name="AI Inventory Forecasting")

    llm_module.set_llm_client(MockLLMClient(responder=_responder(ECOMMERCE_WBS)))
    ecommerce_result = generate_wbs(db_session, ecommerce_project.id)

    llm_module.set_llm_client(MockLLMClient(responder=_responder(ML_WBS)))
    ml_result = generate_wbs(db_session, ml_project.id)

    assert ecommerce_result["persisted"] is True
    assert ecommerce_result["milestones"] == 2
    assert ecommerce_result["tasks"] == 4
    assert ecommerce_result["dependencies"] == 3

    ecommerce_tasks = {t.name for t in db_session.query(ProjectTask).filter(ProjectTask.project_id == ecommerce_project.id)}
    ml_tasks = {t.name for t in db_session.query(ProjectTask).filter(ProjectTask.project_id == ml_project.id)}

    assert ecommerce_tasks == {"Requirement Analysis", "UI/UX Design", "Database Design", "Payment Integration"}
    assert ml_tasks == {"Data Collection", "Data Cleaning", "Feature Engineering", "Model Training"}
    assert ecommerce_tasks.isdisjoint(ml_tasks)

    # dependency wiring: Payment Integration depends on Database Design
    payment_task = db_session.query(ProjectTask).filter(
        ProjectTask.project_id == ecommerce_project.id, ProjectTask.task_code == "T4"
    ).one()
    db_task = db_session.query(ProjectTask).filter(
        ProjectTask.project_id == ecommerce_project.id, ProjectTask.task_code == "T3"
    ).one()
    dep = db_session.query(TaskDependency).filter(TaskDependency.successor_task_id == payment_task.id).one()
    assert dep.predecessor_task_id == db_task.id

    # provisional estimated_hours/remaining_hours came straight from the LLM proposal
    assert payment_task.estimated_hours == 40
    assert payment_task.remaining_hours == 40


def test_generate_wbs_dry_run_does_not_persist(db_session):
    project = _make_project(db_session)
    llm_module.set_llm_client(MockLLMClient(responder=_responder(ECOMMERCE_WBS)))

    result = generate_wbs(db_session, project.id, persist=False)

    assert result["persisted"] is False
    assert result["milestones"] == 2
    assert result["tasks"] == 4
    assert db_session.query(ProjectMilestone).filter(ProjectMilestone.project_id == project.id).count() == 0
    assert db_session.query(ProjectTask).filter(ProjectTask.project_id == project.id).count() == 0


def test_generate_wbs_requires_extracted_requirements(db_session):
    project = Project(name="No requirements yet", status="UPLOADED")
    db_session.add(project)
    db_session.commit()

    with pytest.raises(ValueError, match="extracted requirements"):
        generate_wbs(db_session, project.id)


# --- validation rejection paths --------------------------------------------

def test_generate_wbs_rejects_duplicate_task_codes(db_session):
    project = _make_project(db_session)
    bad = {
        "milestones": [{
            "name": "M1", "description": "", "sequence": 1,
            "tasks": [
                {"task_code": "T1", "name": "A", "description": "", "task_type": "", "priority": "MEDIUM",
                 "required_role": "", "required_skills": [], "estimated_hours": 5, "depends_on": []},
                {"task_code": "T1", "name": "B", "description": "", "task_type": "", "priority": "MEDIUM",
                 "required_role": "", "required_skills": [], "estimated_hours": 5, "depends_on": []},
            ],
        }],
    }
    llm_module.set_llm_client(MockLLMClient(responder=_responder(bad)))

    with pytest.raises(WBSGenerationError) as exc_info:
        generate_wbs(db_session, project.id)
    assert any("Duplicate task_code" in e for e in exc_info.value.errors)
    assert db_session.query(ProjectTask).filter(ProjectTask.project_id == project.id).count() == 0


def test_generate_wbs_rejects_unknown_dependency_reference(db_session):
    project = _make_project(db_session)
    bad = {
        "milestones": [{
            "name": "M1", "description": "", "sequence": 1,
            "tasks": [
                {"task_code": "T1", "name": "A", "description": "", "task_type": "", "priority": "MEDIUM",
                 "required_role": "", "required_skills": [], "estimated_hours": 5, "depends_on": ["T99"]},
            ],
        }],
    }
    llm_module.set_llm_client(MockLLMClient(responder=_responder(bad)))

    with pytest.raises(WBSGenerationError) as exc_info:
        generate_wbs(db_session, project.id)
    assert any("unknown task_code" in e for e in exc_info.value.errors)


def test_generate_wbs_rejects_cyclic_dependencies(db_session):
    project = _make_project(db_session)
    bad = {
        "milestones": [{
            "name": "M1", "description": "", "sequence": 1,
            "tasks": [
                {"task_code": "T1", "name": "A", "description": "", "task_type": "", "priority": "MEDIUM",
                 "required_role": "", "required_skills": [], "estimated_hours": 5, "depends_on": ["T2"]},
                {"task_code": "T2", "name": "B", "description": "", "task_type": "", "priority": "MEDIUM",
                 "required_role": "", "required_skills": [], "estimated_hours": 5, "depends_on": ["T1"]},
            ],
        }],
    }
    llm_module.set_llm_client(MockLLMClient(responder=_responder(bad)))

    with pytest.raises(WBSGenerationError) as exc_info:
        generate_wbs(db_session, project.id)
    assert any("cycle" in e.lower() for e in exc_info.value.errors)
    assert db_session.query(ProjectTask).filter(ProjectTask.project_id == project.id).count() == 0
