import datetime as dt

import pytest

from app.models.project import Project


def _next_monday(d: dt.date) -> dt.date:
    while d.weekday() != 0:
        d += dt.timedelta(days=1)
    return d


MONDAY = _next_monday(dt.date(2026, 1, 1))


@pytest.fixture()
def project(db_session) -> Project:
    p = Project(name="What-If API Test", status="UPLOADED", start_date=MONDAY)
    db_session.add(p)
    db_session.commit()
    return p


def _build_two_task_chain(client, auth_headers, project_id):
    a = client.post(
        f"/api/projects/{project_id}/tasks", json={"task_code": "A", "name": "A", "estimated_hours": 40},
        headers=auth_headers,
    ).json()
    b = client.post(
        f"/api/projects/{project_id}/tasks", json={"task_code": "B", "name": "B", "estimated_hours": 8},
        headers=auth_headers,
    ).json()
    dep = client.post(
        "/api/task-dependencies",
        json={"predecessor_task_id": a["id"], "successor_task_id": b["id"], "dependency_type": "FS"},
        headers=auth_headers,
    ).json()
    client.post(f"/api/projects/{project_id}/schedule/generate", headers=auth_headers)
    client.post(f"/api/projects/{project_id}/critical-path/generate", headers=auth_headers)
    return a, b, dep


def test_whatif_endpoint_requires_auth(client, project):
    resp = client.post(f"/api/projects/{project.id}/what-if", json={})
    assert resp.status_code == 401


def test_whatif_endpoint_requires_schedule(client, auth_headers, project):
    client.post(
        f"/api/projects/{project.id}/tasks", json={"task_code": "A", "name": "A", "estimated_hours": 8},
        headers=auth_headers,
    )
    resp = client.post(f"/api/projects/{project.id}/what-if", json={}, headers=auth_headers)
    assert resp.status_code == 400


def test_whatif_endpoint_duration_override(client, auth_headers, project):
    a, b, dep = _build_two_task_chain(client, auth_headers, project.id)

    resp = client.post(
        f"/api/projects/{project.id}/what-if",
        json={"task_hour_overrides": {"A": 80}},  # doubles A's duration
        headers=auth_headers,
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert any(i["task_code"] == "B" for i in body["impacts"])
    b_impact = next(i for i in body["impacts"] if i["task_code"] == "B")
    assert b_impact["direction"] == "DELAYED"
    assert body["hypothetical_planned_end_date"] > body["current_planned_end_date"]


def test_whatif_endpoint_does_not_persist(client, auth_headers, project):
    a, b, dep = _build_two_task_chain(client, auth_headers, project.id)

    a_before = client.get(f"/api/tasks/{a['id']}", headers=auth_headers).json()

    client.post(
        f"/api/projects/{project.id}/what-if",
        json={"task_hour_overrides": {"A": 200}, "exclude_task_codes": []},
        headers=auth_headers,
    )
    client.post(
        f"/api/projects/{project.id}/what-if",
        json={"project_start_date_override": (MONDAY + dt.timedelta(days=60)).isoformat()},
        headers=auth_headers,
    )

    a_after = client.get(f"/api/tasks/{a['id']}", headers=auth_headers).json()
    assert a_after["estimated_hours"] == a_before["estimated_hours"]
    assert a_after["planned_start"] == a_before["planned_start"]
    assert a_after["planned_end"] == a_before["planned_end"]

    history = client.get(f"/api/projects/{project.id}/schedule/history", headers=auth_headers).json()
    assert len(history) == 1  # only the original schedule/generate call

    deps = client.get(f"/api/tasks/{a['id']}/dependencies", headers=auth_headers).json()
    assert deps  # the real dependency is still there


def test_whatif_endpoint_unknown_task_code_returns_400(client, auth_headers, project):
    _build_two_task_chain(client, auth_headers, project.id)
    resp = client.post(
        f"/api/projects/{project.id}/what-if",
        json={"task_hour_overrides": {"NOPE": 10}},
        headers=auth_headers,
    )
    assert resp.status_code == 400


def test_whatif_endpoint_cycle_returns_422(client, auth_headers, project):
    a, b, dep = _build_two_task_chain(client, auth_headers, project.id)
    resp = client.post(
        f"/api/projects/{project.id}/what-if",
        json={"add_dependencies": [{"predecessor_task_code": "B", "successor_task_code": "A"}]},
        headers=auth_headers,
    )
    assert resp.status_code == 422


def test_whatif_endpoint_project_not_found(client, auth_headers):
    resp = client.post("/api/projects/999999/what-if", json={}, headers=auth_headers)
    assert resp.status_code == 404
