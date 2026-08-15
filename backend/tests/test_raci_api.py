import datetime as dt

import pytest

from app.models.employee import EmployeeSkill
from app.models.execution import TaskAssignment
from app.models.project import Project

# Distinct from every other test file's skill-word pool.
SKILL = "Basket Weaving"


def _next_monday(d: dt.date) -> dt.date:
    while d.weekday() != 0:
        d += dt.timedelta(days=1)
    return d


MONDAY = _next_monday(dt.date(2026, 1, 1))


@pytest.fixture()
def project(db_session) -> Project:
    p = Project(name="RACI API Test", status="UPLOADED", start_date=MONDAY)
    db_session.add(p)
    db_session.commit()
    return p


def test_generate_raci_endpoint_requires_primary_assignment(client, auth_headers, project):
    client.post(
        f"/api/projects/{project.id}/tasks",
        json={"task_code": "T1", "name": "T1", "estimated_hours": 8, "required_skills_json": [SKILL]},
        headers=auth_headers,
    )
    resp = client.post(f"/api/projects/{project.id}/raci/generate", headers=auth_headers)
    assert resp.status_code == 400


def test_generate_and_get_raci_endpoints(client, auth_headers, db_session, project):
    task = client.post(
        f"/api/projects/{project.id}/tasks",
        json={"task_code": "T1", "name": "T1", "estimated_hours": 8, "required_skills_json": [SKILL]},
        headers=auth_headers,
    ).json()
    client.patch(
        f"/api/tasks/{task['id']}",
        json={"planned_start": MONDAY.isoformat(), "planned_end": MONDAY.isoformat()},
        headers=auth_headers,
    )
    db_session.add(EmployeeSkill(
        employee_id="E101", skill_name=SKILL, proficiency="EXPERT",
        years_experience=5.0, last_used_date=dt.date.today(), project_count=4,
    ))
    db_session.commit()

    # simulate Phase 8 having already run: E101 is the primary assignee
    db_session.add(TaskAssignment(task_id=task["id"], employee_id="E101", is_primary=True, status="PROPOSED", score=90.0))
    db_session.commit()

    gen_resp = client.post(f"/api/projects/{project.id}/raci/generate", headers=auth_headers)
    assert gen_resp.status_code == 200, gen_resp.text
    body = gen_resp.json()
    r_entries = [e for e in body["raci_matrix"] if e["raci_role"] == "R"]
    assert r_entries[0]["employee_id"] == "E101"

    get_resp = client.get(f"/api/projects/{project.id}/raci", headers=auth_headers)
    assert get_resp.status_code == 200
    rows = get_resp.json()
    assert any(r["employee_id"] == "E101" and r["raci_role"] == "R" for r in rows)
    assert any(r["task_code"] == "T1" for r in rows)


def test_get_raci_endpoint_empty_before_generation(client, auth_headers, project):
    resp = client.get(f"/api/projects/{project.id}/raci", headers=auth_headers)
    assert resp.status_code == 200
    assert resp.json() == []
