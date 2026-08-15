import datetime as dt

import pytest

from app.models.employee import EmployeeSkill
from app.models.project import Project


def _next_monday(d: dt.date) -> dt.date:
    while d.weekday() != 0:
        d += dt.timedelta(days=1)
    return d


MONDAY = _next_monday(dt.date(2026, 1, 1))

# Distinct from every other test file's skill pool (see test_resource_optimizer.py).
SKILL = "Falcon Husbandry"


@pytest.fixture()
def project(db_session) -> Project:
    p = Project(name="Replanning API Test", status="UPLOADED", start_date=MONDAY)
    db_session.add(p)
    db_session.commit()
    return p


def _build_two_task_chain(client, auth_headers, project_id, *, b_skill=None):
    a = client.post(
        f"/api/projects/{project_id}/tasks",
        json={"task_code": "A", "name": "A", "estimated_hours": 40},
        headers=auth_headers,
    ).json()
    b = client.post(
        f"/api/projects/{project_id}/tasks",
        json={"task_code": "B", "name": "B", "estimated_hours": 8, "required_skills_json": b_skill or []},
        headers=auth_headers,
    ).json()
    client.post(
        "/api/task-dependencies",
        json={"predecessor_task_id": a["id"], "successor_task_id": b["id"], "dependency_type": "FS"},
        headers=auth_headers,
    )
    client.post(f"/api/projects/{project_id}/schedule/generate", headers=auth_headers)
    client.post(f"/api/projects/{project_id}/critical-path/generate", headers=auth_headers)
    return a, b


def test_replan_endpoint_requires_tasks(client, auth_headers, project):
    resp = client.post(f"/api/projects/{project.id}/replan", headers=auth_headers)
    assert resp.status_code == 400


def test_replan_endpoint_requires_auth(client, project):
    resp = client.post(f"/api/projects/{project.id}/replan")
    assert resp.status_code == 401


def test_replan_endpoint_detects_delay_and_threatens_schedule(client, auth_headers, project):
    a, b = _build_two_task_chain(client, auth_headers, project.id)

    a = client.get(f"/api/tasks/{a['id']}", headers=auth_headers).json()
    late_end = (dt.date.fromisoformat(a["planned_end"]) + dt.timedelta(days=10)).isoformat()
    client.patch(f"/api/tasks/{a['id']}/progress", json={"actual_end": late_end}, headers=auth_headers)

    resp = client.post(f"/api/projects/{project.id}/replan", headers=auth_headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["schedule_changed"] is True
    assert body["threatens_schedule"] is True
    assert any(i["task_code"] == "B" for i in body["impacts"])
    assert body["schedule_version"] == 2


def test_replan_endpoint_dry_run(client, auth_headers, project):
    a, b = _build_two_task_chain(client, auth_headers, project.id)
    resp = client.get(f"/api/tasks/{a['id']}", headers=auth_headers)
    a = resp.json()
    late_end = (dt.date.fromisoformat(a["planned_end"]) + dt.timedelta(days=10)).isoformat()
    client.patch(f"/api/tasks/{a['id']}/progress", json={"actual_end": late_end}, headers=auth_headers)

    resp = client.post(f"/api/projects/{project.id}/replan?persist=false", headers=auth_headers)
    assert resp.status_code == 200, resp.text
    assert resp.json()["persisted"] is False

    history = client.get(f"/api/projects/{project.id}/schedule/history", headers=auth_headers).json()
    assert len(history) == 1  # dry run created no new version


def test_reallocation_recommendations_empty_when_no_confirmed_assignment(client, auth_headers, project):
    _build_two_task_chain(client, auth_headers, project.id)
    resp = client.get(f"/api/projects/{project.id}/reallocation-recommendations", headers=auth_headers)
    assert resp.status_code == 200
    assert resp.json() == []


def test_reallocation_recommended_via_replan_endpoint(client, auth_headers, db_session, project):
    a, b = _build_two_task_chain(client, auth_headers, project.id, b_skill=[SKILL])

    # E102 (no matching skill) is CONFIRMED primary on B; E101 gets the skill
    # and should be recommended as the replacement once B is threatened.
    assignment = client.post(
        f"/api/tasks/{b['id']}/assignments",
        json={"employee_id": "E102", "is_primary": True},
        headers=auth_headers,
    ).json()
    client.patch(f"/api/task-assignments/{assignment['id']}", json={"status": "CONFIRMED"}, headers=auth_headers)

    db_session.add(EmployeeSkill(
        employee_id="E101", skill_name=SKILL, proficiency="EXPERT",
        years_experience=5.0, last_used_date=dt.date.today(), project_count=4,
    ))
    db_session.commit()

    a_full = client.get(f"/api/tasks/{a['id']}", headers=auth_headers).json()
    late_end = (dt.date.fromisoformat(a_full["planned_end"]) + dt.timedelta(days=10)).isoformat()
    client.patch(f"/api/tasks/{a['id']}/progress", json={"actual_end": late_end}, headers=auth_headers)

    resp = client.post(f"/api/projects/{project.id}/replan", headers=auth_headers)
    assert resp.status_code == 200, resp.text
    recs = resp.json()["reallocation_recommendations"]
    assert len(recs) == 1
    assert recs[0]["current_employee_id"] == "E102"
    assert recs[0]["recommended_employee_id"] == "E101"

    list_resp = client.get(f"/api/projects/{project.id}/reallocation-recommendations", headers=auth_headers)
    assert list_resp.status_code == 200
    approvals = list_resp.json()
    assert len(approvals) == 1
    assert approvals[0]["approval_type"] == "REALLOCATION_APPROVAL"
    assert approvals[0]["status"] == "PROPOSED"

    filtered = client.get(
        f"/api/projects/{project.id}/reallocation-recommendations?status=PROPOSED", headers=auth_headers,
    ).json()
    assert len(filtered) == 1
