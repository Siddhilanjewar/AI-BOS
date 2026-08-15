import datetime as dt

import pytest

from app.models.employee import EmployeeSkill
from app.models.project import Project


def _next_monday(d: dt.date) -> dt.date:
    while d.weekday() != 0:
        d += dt.timedelta(days=1)
    return d


MONDAY = _next_monday(dt.date(2026, 1, 1))

# Distinct from the ones used in test_resource_optimizer.py's pool, and from
# each other -- see that file for why these need to be semantically
# unrelated real words rather than "skill-<n>" style tokens.
SKILL_A = "Taxidermy"
SKILL_B = "Bonsai Cultivation"


@pytest.fixture()
def project(db_session) -> Project:
    p = Project(name="Resource Optimizer API Test", status="UPLOADED", start_date=MONDAY)
    db_session.add(p)
    db_session.commit()
    return p


def test_get_task_candidates_endpoint_requires_schedule(client, auth_headers, project):
    task = client.post(
        f"/api/projects/{project.id}/tasks",
        json={"task_code": "T1", "name": "T1", "estimated_hours": 8, "required_skills_json": [SKILL_A]},
        headers=auth_headers,
    ).json()
    resp = client.get(f"/api/tasks/{task['id']}/candidates", headers=auth_headers)
    assert resp.status_code == 400


def test_get_task_candidates_endpoint_ranks_and_flags_ineligible(client, auth_headers, db_session, project):
    task = client.post(
        f"/api/projects/{project.id}/tasks",
        json={"task_code": "T1", "name": "T1", "estimated_hours": 8, "required_skills_json": [SKILL_A]},
        headers=auth_headers,
    ).json()
    client.patch(
        f"/api/tasks/{task['id']}",
        json={"planned_start": MONDAY.isoformat(), "planned_end": MONDAY.isoformat()},
        headers=auth_headers,
    )

    db_session.add(EmployeeSkill(
        employee_id="E101", skill_name=SKILL_A, proficiency="EXPERT",
        years_experience=5.0, last_used_date=dt.date.today(), project_count=4,
    ))
    db_session.commit()

    resp = client.get(f"/api/tasks/{task['id']}/candidates", headers=auth_headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert any(r["employee_id"] == "E101" for r in body["ranked"])
    e101 = next(r for r in body["ranked"] if r["employee_id"] == "E101")
    assert e101["employee_name"]
    assert "breakdown" in e101
    assert len(body["ineligible"]) > 0  # every other active employee lacks this made-up skill


def test_optimize_assignments_endpoint_persists_and_dry_run(client, auth_headers, db_session, project):
    task = client.post(
        f"/api/projects/{project.id}/tasks",
        json={"task_code": "T1", "name": "T1", "estimated_hours": 8, "required_skills_json": [SKILL_B]},
        headers=auth_headers,
    ).json()
    client.patch(
        f"/api/tasks/{task['id']}",
        json={"planned_start": MONDAY.isoformat(), "planned_end": MONDAY.isoformat()},
        headers=auth_headers,
    )
    db_session.add(EmployeeSkill(
        employee_id="E102", skill_name=SKILL_B, proficiency="EXPERT",
        years_experience=5.0, last_used_date=dt.date.today(), project_count=4,
    ))
    db_session.commit()

    dry_resp = client.post(f"/api/projects/{project.id}/optimize-assignments?persist=false", headers=auth_headers)
    assert dry_resp.status_code == 200, dry_resp.text
    assert dry_resp.json()["persisted"] is False
    assert dry_resp.json()["assigned_count"] == 1

    assignments_before = client.get(f"/api/tasks/{task['id']}/assignments", headers=auth_headers).json()
    assert assignments_before == []

    real_resp = client.post(f"/api/projects/{project.id}/optimize-assignments", headers=auth_headers)
    assert real_resp.status_code == 200
    assert real_resp.json()["persisted"] is True

    assignments_after = client.get(f"/api/tasks/{task['id']}/assignments", headers=auth_headers).json()
    assert len(assignments_after) == 1
    assert assignments_after[0]["employee_id"] == "E102"
    assert assignments_after[0]["is_primary"] is True
    assert assignments_after[0]["status"] == "PROPOSED"


def test_optimize_assignments_endpoint_requires_scheduled_tasks(client, auth_headers, project):
    client.post(
        f"/api/projects/{project.id}/tasks",
        json={"task_code": "T1", "name": "T1", "estimated_hours": 8},
        headers=auth_headers,
    )
    resp = client.post(f"/api/projects/{project.id}/optimize-assignments", headers=auth_headers)
    assert resp.status_code == 400
