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
    p = Project(name="Schedule API Test", status="UPLOADED", start_date=MONDAY)
    db_session.add(p)
    db_session.commit()
    return p


def test_generate_schedule_endpoint(client, auth_headers, project):
    client.post(
        f"/api/projects/{project.id}/tasks",
        json={"task_code": "A", "name": "A", "estimated_hours": 40},
        headers=auth_headers,
    )

    resp = client.post(f"/api/projects/{project.id}/schedule/generate", headers=auth_headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["persisted"] is True
    assert body["task_count"] == 1
    assert body["tasks"]["A"]["planned_start"] == MONDAY.isoformat()


def test_generate_schedule_endpoint_requires_tasks(client, auth_headers, project):
    resp = client.post(f"/api/projects/{project.id}/schedule/generate", headers=auth_headers)
    assert resp.status_code == 400


def test_get_current_schedule_endpoint(client, auth_headers, project):
    client.post(
        f"/api/projects/{project.id}/tasks",
        json={"task_code": "A", "name": "A", "estimated_hours": 8},
        headers=auth_headers,
    )

    resp = client.get(f"/api/projects/{project.id}/schedule", headers=auth_headers)
    assert resp.status_code == 404

    client.post(f"/api/projects/{project.id}/schedule/generate", headers=auth_headers)

    resp = client.get(f"/api/projects/{project.id}/schedule", headers=auth_headers)
    assert resp.status_code == 200
    assert resp.json()["is_current"] is True
    assert resp.json()["version"] == 1


def test_schedule_history_endpoint(client, auth_headers, project):
    client.post(
        f"/api/projects/{project.id}/tasks",
        json={"task_code": "A", "name": "A", "estimated_hours": 8},
        headers=auth_headers,
    )
    client.post(f"/api/projects/{project.id}/schedule/generate", headers=auth_headers)
    client.post(f"/api/projects/{project.id}/schedule/generate", headers=auth_headers)

    resp = client.get(f"/api/projects/{project.id}/schedule/history", headers=auth_headers)
    assert resp.status_code == 200
    versions = [s["version"] for s in resp.json()]
    assert versions == [2, 1]
