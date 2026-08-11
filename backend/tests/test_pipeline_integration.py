"""End-to-end wiring test for the full 11-agent LangGraph pipeline, using a
MockLLMClient so it runs with no network/API key. Verifies the graph
executes start-to-finish against real seeded data and real PDF/RAG/scoring
logic, and that the hard workload constraint actually excludes the
deliberately-overloaded seeded employee (E102) from being recommended."""
import os

import pytest

from app.agents import llm as llm_module
from app.agents.llm import MockLLMClient, _stub_from_schema
from app.agents.schemas import REQUIREMENTS_SCHEMA
from app.agents.graph import build_graph
from app.db.seed import seed_employees, seed_legacy_projects
from app.models.agent_run import AgentRun, ValidationResult
from app.models.project import Project, ProjectAssignment

SAMPLE_PDF = os.path.join(
    os.path.dirname(__file__), "..", "..", "sample_data", "proposals", "customer_loyalty_platform_proposal.pdf"
)

CANNED_REQUIREMENTS = {
    "project_name": "Customer Loyalty Rewards Platform",
    "business_objective": "Increase repeat purchases via a unified loyalty platform.",
    "roles": ["Backend Developer", "Frontend Developer", "DevOps Engineer", "QA Engineer", "Project Manager"],
    "skills": ["REST API Development", "React", "AWS", "Docker", "Test Automation", "Agile/Scrum"],
    "technologies": ["Python", "React", "AWS", "Docker"],
    "responsibilities": ["Backend owns the API", "Frontend owns the dashboard UI"],
    "experience_requirements": ["3+ years relevant experience"],
    "deliverables": ["REST API", "Web dashboard"],
    "timeline": {"start_date": "2026-08-15", "end_date": "2026-11-15", "phases": ["Design", "Build", "Launch"]},
    "activities": [
        {"name": "API Development", "description": "Build the points-engine REST API", "phase": "Build",
         "required_skills": ["REST API Development", "Python"]},
        {"name": "Frontend Development", "description": "Build the customer web dashboard", "phase": "Build",
         "required_skills": ["React"]},
        {"name": "Infrastructure Setup", "description": "Provision cloud infrastructure", "phase": "Build",
         "required_skills": ["AWS", "Docker"]},
        {"name": "QA Testing", "description": "Automated regression testing", "phase": "Stabilization",
         "required_skills": ["Test Automation"]},
    ],
}


def _mock_responder(system, user, schema):
    if schema is REQUIREMENTS_SCHEMA or "project_name" in schema.get("properties", {}):
        return CANNED_REQUIREMENTS
    return _stub_from_schema(schema)


@pytest.fixture()
def seeded_project(db_session):
    seed_employees(db_session)
    seed_legacy_projects(db_session)

    assert os.path.exists(SAMPLE_PDF), "run `python -m app.db.generate_proposals` before this test"
    project = Project(name="Pending Analysis", status="UPLOADED", proposal_pdf_path=SAMPLE_PDF, created_by="test")
    db_session.add(project)
    db_session.commit()
    db_session.refresh(project)
    return project


def test_full_pipeline_runs_end_to_end_and_excludes_overloaded_employee(db_session, seeded_project):
    llm_module.set_llm_client(MockLLMClient(responder=_mock_responder))

    pipeline = build_graph()
    initial_state = {
        "project_id": seeded_project.id,
        "db": db_session,
        "proposal_path": seeded_project.proposal_pdf_path,
        "agent_trace": [],
        "errors": [],
    }
    final_state = pipeline.invoke(initial_state, config={"recursion_limit": 50})

    db_session.refresh(seeded_project)
    assert seeded_project.status == "COMPLETED"

    # All 11 agents ran and completed.
    runs = db_session.query(AgentRun).filter(AgentRun.project_id == seeded_project.id).all()
    agent_names = {r.agent_name for r in runs}
    assert agent_names == {
        "Project Analyzer Agent", "Skill Matching Agent", "Experience Agent", "Availability Agent",
        "Workload Agent", "Performance Agent", "Hard Constraint Filter", "Recommendation Agent",
        "RACI Agent", "RACI Super Agent", "Validation Agent",
    }
    assert all(r.status == "COMPLETED" for r in runs)
    assert all(r.execution_time_ms is not None and r.execution_time_ms >= 0 for r in runs)

    # Requirements were actually extracted onto the project.
    assert seeded_project.name == "Customer Loyalty Rewards Platform"
    assert seeded_project.extracted_requirements_json["skills"] == CANNED_REQUIREMENTS["skills"]

    # E102 is deliberately overloaded (105% utilization from seed legacy projects)
    # and must never be selected as primary/backup/alternative anywhere.
    assert final_state["eligibility"]["E102"]["eligible"] is False
    assert "Workload" in final_state["eligibility"]["E102"]["failed_constraints"][0] or any(
        "Workload" in f for f in final_state["eligibility"]["E102"]["failed_constraints"]
    )
    for rec in final_state["activity_recommendations"]:
        assert rec["primary"] != "E102"
        assert rec["backup"] != "E102"
        assert rec["alternative"] != "E102"

    # RACI matrix and ProjectAssignment rows were persisted.
    assert len(final_state["raci_matrix"]) > 0
    assignments = db_session.query(ProjectAssignment).filter(
        ProjectAssignment.project_id == seeded_project.id, ProjectAssignment.status == "PROPOSED"
    ).all()
    assert len(assignments) == len(final_state["raci_matrix"])
    assert any(a.raci_role == "R" for a in assignments)

    # Validation ran and persisted results for primary/backup candidates.
    validations = db_session.query(ValidationResult).filter(ValidationResult.project_id == seeded_project.id).all()
    assert len(validations) > 0
    assert all(v.validation in ("PASS", "FAIL", "INSUFFICIENT_EVIDENCE", "CONFLICT") for v in validations)
