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
    p = Project(name="CPM API Test", status="UPLOADED", start_date=MONDAY)
    db_session.add(p)
    db_session.commit()
    return p


def test_generate_critical_path_endpoint_requires_schedule(client, auth_headers, project):
    client.post(
        f"/api/projects/{project.id}/tasks",
        json={"task_code": "A", "name": "A", "estimated_hours": 8},
        headers=auth_headers,
    )
    resp = client.post(f"/api/projects/{project.id}/critical-path/generate", headers=auth_headers)
    assert resp.status_code == 400


def test_generate_and_get_critical_path_endpoints(client, auth_headers, project):
    a = client.post(f"/api/projects/{project.id}/tasks", json={"task_code": "A", "name": "A", "estimated_hours": 40}, headers=auth_headers).json()
    b = client.post(f"/api/projects/{project.id}/tasks", json={"task_code": "B", "name": "B", "estimated_hours": 24}, headers=auth_headers).json()
    c = client.post(f"/api/projects/{project.id}/tasks", json={"task_code": "C", "name": "C", "estimated_hours": 8}, headers=auth_headers).json()
    d = client.post(f"/api/projects/{project.id}/tasks", json={"task_code": "D", "name": "D", "estimated_hours": 8}, headers=auth_headers).json()

    client.post("/api/task-dependencies", json={"predecessor_task_id": a["id"], "successor_task_id": b["id"]}, headers=auth_headers)
    client.post("/api/task-dependencies", json={"predecessor_task_id": b["id"], "successor_task_id": d["id"]}, headers=auth_headers)
    client.post("/api/task-dependencies", json={"predecessor_task_id": a["id"], "successor_task_id": c["id"]}, headers=auth_headers)

    client.post(f"/api/projects/{project.id}/schedule/generate", headers=auth_headers)

    gen_resp = client.post(f"/api/projects/{project.id}/critical-path/generate", headers=auth_headers)
    assert gen_resp.status_code == 200, gen_resp.text
    assert set(gen_resp.json()["critical_path"]) == {"A", "B", "D"}

    get_resp = client.get(f"/api/projects/{project.id}/critical-path", headers=auth_headers)
    assert get_resp.status_code == 200
    body = get_resp.json()
    assert set(body["critical_path"]) == {"A", "B", "D"}
    task_by_code = {t["task_code"]: t for t in body["tasks"]}
    assert task_by_code["C"]["is_critical"] is False
    assert task_by_code["A"]["is_critical"] is True


def test_get_critical_path_endpoint_404_before_generation(client, auth_headers, project):
    resp = client.get(f"/api/projects/{project.id}/critical-path", headers=auth_headers)
    assert resp.status_code == 404
