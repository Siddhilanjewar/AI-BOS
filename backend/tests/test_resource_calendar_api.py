import datetime as dt

from app.models.project import Project


def _next_monday(d: dt.date) -> dt.date:
    while d.weekday() != 0:
        d += dt.timedelta(days=1)
    return d


MONDAY = _next_monday(dt.date(2026, 1, 1))
FRIDAY = MONDAY + dt.timedelta(days=4)


def test_rebuild_and_get_resource_calendar_endpoints(client, auth_headers):
    rebuild_resp = client.post(
        f"/api/employees/E101/resource-calendar/rebuild?date_from={MONDAY.isoformat()}&date_to={FRIDAY.isoformat()}",
        headers=auth_headers,
    )
    assert rebuild_resp.status_code == 200, rebuild_resp.text
    assert rebuild_resp.json()["days_computed"] == 5

    get_resp = client.get(
        f"/api/employees/E101/resource-calendar?date_from={MONDAY.isoformat()}&date_to={FRIDAY.isoformat()}",
        headers=auth_headers,
    )
    assert get_resp.status_code == 200
    assert len(get_resp.json()) == 5


def test_rebuild_endpoint_unknown_employee_404(client, auth_headers):
    resp = client.post(
        f"/api/employees/E999/resource-calendar/rebuild?date_from={MONDAY.isoformat()}&date_to={FRIDAY.isoformat()}",
        headers=auth_headers,
    )
    assert resp.status_code == 404


def test_rebuild_endpoint_rejects_invalid_range(client, auth_headers):
    resp = client.post(
        f"/api/employees/E101/resource-calendar/rebuild?date_from={FRIDAY.isoformat()}&date_to={MONDAY.isoformat()}",
        headers=auth_headers,
    )
    assert resp.status_code == 400


def test_task_availability_endpoint(client, auth_headers, db_session):
    project = Project(name="Availability API Test", status="UPLOADED")
    db_session.add(project)
    db_session.commit()

    task_resp = client.post(
        f"/api/projects/{project.id}/tasks",
        json={"task_code": "T1", "name": "T1", "estimated_hours": 16},
        headers=auth_headers,
    )
    task_id = task_resp.json()["id"]
    patch_resp = client.patch(
        f"/api/tasks/{task_id}",
        json={"planned_start": MONDAY.isoformat(), "planned_end": (MONDAY + dt.timedelta(days=1)).isoformat()},
        headers=auth_headers,
    )
    assert patch_resp.status_code == 200

    resp = client.get(f"/api/tasks/{task_id}/availability/E101", headers=auth_headers)
    assert resp.status_code == 200, resp.text
    assert resp.json()["available"] is True


def test_task_availability_endpoint_unknown_ids_404(client, auth_headers):
    resp = client.get("/api/tasks/999999/availability/E101", headers=auth_headers)
    assert resp.status_code == 404
