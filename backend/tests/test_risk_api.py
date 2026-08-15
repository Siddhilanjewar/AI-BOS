import datetime as dt

import pytest

from app.models.project import Project


@pytest.fixture()
def project(db_session) -> Project:
    p = Project(name="Risk API Test", status="UPLOADED", start_date=dt.date.today())
    db_session.add(p)
    db_session.commit()
    return p


def test_detect_and_list_risks_endpoint(client, auth_headers, project):
    task = client.post(
        f"/api/projects/{project.id}/tasks",
        json={"task_code": "T1", "name": "T1", "estimated_hours": 8},
        headers=auth_headers,
    ).json()
    client.patch(f"/api/tasks/{task['id']}", json={"status": "BLOCKED"}, headers=auth_headers)

    resp = client.post(f"/api/projects/{project.id}/risks/detect", headers=auth_headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["created"] >= 1
    assert body["health"]["status"] == "BLOCKED"

    list_resp = client.get(f"/api/projects/{project.id}/risks", headers=auth_headers)
    assert list_resp.status_code == 200
    assert any(r["risk_type"] == "BLOCKED_TASK" for r in list_resp.json())


def test_health_endpoint(client, auth_headers, project):
    client.post(
        f"/api/projects/{project.id}/tasks",
        json={"task_code": "T1", "name": "T1", "estimated_hours": 8},
        headers=auth_headers,
    )
    resp = client.get(f"/api/projects/{project.id}/health", headers=auth_headers)
    assert resp.status_code == 200
    assert "status" in resp.json()
    assert "task_counts" in resp.json()


def test_detect_risks_endpoint_requires_tasks(client, auth_headers, project):
    resp = client.post(f"/api/projects/{project.id}/risks/detect", headers=auth_headers)
    assert resp.status_code == 400


def test_list_risks_filter_by_status(client, auth_headers, project):
    task = client.post(
        f"/api/projects/{project.id}/tasks",
        json={"task_code": "T1", "name": "T1", "estimated_hours": 8},
        headers=auth_headers,
    ).json()
    client.patch(f"/api/tasks/{task['id']}", json={"status": "BLOCKED"}, headers=auth_headers)
    client.post(f"/api/projects/{project.id}/risks/detect", headers=auth_headers)

    client.patch(f"/api/tasks/{task['id']}", json={"status": "IN_PROGRESS"}, headers=auth_headers)
    client.post(f"/api/projects/{project.id}/risks/detect", headers=auth_headers)

    resolved_resp = client.get(f"/api/projects/{project.id}/risks?status=RESOLVED", headers=auth_headers)
    assert resolved_resp.status_code == 200
    assert any(r["risk_type"] == "BLOCKED_TASK" for r in resolved_resp.json())


def test_risks_endpoint_requires_auth(client, project):
    resp = client.get(f"/api/projects/{project.id}/risks")
    assert resp.status_code == 401
