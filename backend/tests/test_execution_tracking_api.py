import datetime as dt

import pytest

from app.models.project import Project


def _next_monday(d: dt.date) -> dt.date:
    while d.weekday() != 0:
        d += dt.timedelta(days=1)
    return d


# Unlike the service-level tests (test_execution_tracking.py), these go
# through the real HTTP API, which always uses the real date.today()
# internally (no as_of override -- correctly so, a real API shouldn't let
# callers fake "today" for progress tracking). So the window must be safely
# in the future relative to whenever the suite actually runs, not pinned to
# a fixed historical date.
MONDAY = _next_monday(dt.date.today() + dt.timedelta(days=30))
FRIDAY = MONDAY + dt.timedelta(days=4)


@pytest.fixture()
def project(db_session) -> Project:
    p = Project(name="Execution Tracking API Test", status="UPLOADED", start_date=MONDAY)
    db_session.add(p)
    db_session.commit()
    return p


def test_update_progress_endpoint(client, auth_headers, project):
    task = client.post(
        f"/api/projects/{project.id}/tasks",
        json={"task_code": "T1", "name": "T1", "estimated_hours": 40},
        headers=auth_headers,
    ).json()
    client.patch(
        f"/api/tasks/{task['id']}",
        json={"planned_start": MONDAY.isoformat(), "planned_end": FRIDAY.isoformat()},
        headers=auth_headers,
    )

    resp = client.patch(
        f"/api/tasks/{task['id']}/progress",
        json={"progress_percentage": 40.0, "comment": "on track"},
        headers=auth_headers,
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "IN_PROGRESS"
    assert "TASK_STARTED" in body["events"]
    assert "prediction" in body


def test_progress_history_endpoint(client, auth_headers, project):
    task = client.post(
        f"/api/projects/{project.id}/tasks",
        json={"task_code": "T1", "name": "T1", "estimated_hours": 8},
        headers=auth_headers,
    ).json()

    client.patch(f"/api/tasks/{task['id']}/progress", json={"progress_percentage": 30.0}, headers=auth_headers)
    client.patch(f"/api/tasks/{task['id']}/progress", json={"progress_percentage": 70.0}, headers=auth_headers)

    resp = client.get(f"/api/tasks/{task['id']}/progress-history", headers=auth_headers)
    assert resp.status_code == 200
    rows = resp.json()
    assert len(rows) == 2
    assert rows[0]["progress_percentage"] == 30.0
    assert rows[1]["progress_percentage"] == 70.0


def test_predicted_completion_endpoint(client, auth_headers, project):
    task = client.post(
        f"/api/projects/{project.id}/tasks",
        json={"task_code": "T1", "name": "T1", "estimated_hours": 16},
        headers=auth_headers,
    ).json()
    client.patch(
        f"/api/tasks/{task['id']}",
        json={"planned_start": MONDAY.isoformat(), "planned_end": FRIDAY.isoformat(), "remaining_hours": 16.0},
        headers=auth_headers,
    )

    resp = client.get(f"/api/tasks/{task['id']}/predicted-completion", headers=auth_headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert "predicted_completion_date" in body
    assert "at_risk" in body


def test_update_progress_endpoint_unknown_task_404(client, auth_headers):
    resp = client.patch("/api/tasks/999999/progress", json={"progress_percentage": 50.0}, headers=auth_headers)
    assert resp.status_code == 404
