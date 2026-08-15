import pytest

from app.agents import llm as llm_module
from app.agents.llm import MockLLMClient
from app.models.project import Project

VALID_WBS = {
    "milestones": [{
        "name": "M1", "description": "", "sequence": 1,
        "tasks": [
            {"task_code": "T1", "name": "Task One", "description": "", "task_type": "Development",
             "priority": "HIGH", "required_role": "Developer", "required_skills": ["Python"],
             "estimated_hours": 10, "depends_on": []},
        ],
    }],
}


@pytest.fixture()
def project_with_requirements(db_session) -> Project:
    project = Project(
        name="WBS API Test Project", status="ANALYZING",
        extracted_requirements_json={"business_objective": "test", "deliverables": [], "technologies": []},
    )
    db_session.add(project)
    db_session.commit()
    return project


def test_generate_wbs_endpoint_persists(client, auth_headers, project_with_requirements):
    llm_module.set_llm_client(MockLLMClient(responder=lambda s, u, sc: VALID_WBS))

    resp = client.post(f"/api/projects/{project_with_requirements.id}/wbs/generate", headers=auth_headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["persisted"] is True
    assert body["milestones"] == 1
    assert body["tasks"] == 1

    tasks_resp = client.get(f"/api/projects/{project_with_requirements.id}/tasks", headers=auth_headers)
    assert len(tasks_resp.json()) == 1


def test_generate_wbs_endpoint_dry_run_does_not_persist(client, auth_headers, project_with_requirements):
    llm_module.set_llm_client(MockLLMClient(responder=lambda s, u, sc: VALID_WBS))

    resp = client.post(
        f"/api/projects/{project_with_requirements.id}/wbs/generate?persist=false", headers=auth_headers
    )
    assert resp.status_code == 200
    assert resp.json()["persisted"] is False

    tasks_resp = client.get(f"/api/projects/{project_with_requirements.id}/tasks", headers=auth_headers)
    assert len(tasks_resp.json()) == 0


def test_generate_wbs_endpoint_requires_requirements(client, auth_headers, db_session):
    project = Project(name="No requirements", status="UPLOADED")
    db_session.add(project)
    db_session.commit()

    resp = client.post(f"/api/projects/{project.id}/wbs/generate", headers=auth_headers)
    assert resp.status_code == 400


def test_generate_wbs_endpoint_conflicts_without_force_then_succeeds_with_force(
    client, auth_headers, project_with_requirements
):
    llm_module.set_llm_client(MockLLMClient(responder=lambda s, u, sc: VALID_WBS))

    first = client.post(f"/api/projects/{project_with_requirements.id}/wbs/generate", headers=auth_headers)
    assert first.status_code == 200

    conflict = client.post(f"/api/projects/{project_with_requirements.id}/wbs/generate", headers=auth_headers)
    assert conflict.status_code == 409

    forced = client.post(
        f"/api/projects/{project_with_requirements.id}/wbs/generate?force=true", headers=auth_headers
    )
    assert forced.status_code == 200
    assert forced.json()["persisted"] is True

    tasks_resp = client.get(f"/api/projects/{project_with_requirements.id}/tasks", headers=auth_headers)
    # regeneration replaced the old WBS-owned milestone/task rather than duplicating them
    assert len(tasks_resp.json()) == 1


def test_generate_wbs_endpoint_invalid_candidate_returns_422(client, auth_headers, project_with_requirements):
    cyclic = {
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
    llm_module.set_llm_client(MockLLMClient(responder=lambda s, u, sc: cyclic))

    resp = client.post(f"/api/projects/{project_with_requirements.id}/wbs/generate", headers=auth_headers)
    assert resp.status_code == 422
