import datetime as dt

import pytest

from app.db.seed import seed_employees
from app.models.employee import Employee, EmployeeSkill
from app.models.project import Project


def _next_monday(d: dt.date) -> dt.date:
    while d.weekday() != 0:
        d += dt.timedelta(days=1)
    return d


MONDAY = _next_monday(dt.date(2026, 1, 1))

# Distinct from every other test file's skill pool (see test_resource_optimizer.py).
_SKILL_POOL = [
    "Antique Clock Repair", "Ferret Husbandry", "Gongoozling", "Whittling",
    "Lighthouse Keeping", "Scrimshaw", "Dowsing", "Morris Dancing",
]
_skill_idx = {"i": 0}
_next_id = {"n": 0}


def _unique_skill() -> str:
    idx = _skill_idx["i"]
    _skill_idx["i"] += 1
    return _SKILL_POOL[idx]


def _employee(db_session) -> Employee:
    # Each test that needs a reallocation scenario gets its OWN throwaway
    # employees rather than reusing the real seeded roster (E101/E102):
    # every test in this file schedules against the same fixed MONDAY, so
    # reusing real employee IDs across tests would accumulate CONFIRMED
    # capacity on the same calendar dates and eventually make them
    # ineligible for a LATER test's task -- bit exactly this way the first
    # time this file was written (see test_resource_calendar.py's/
    # test_resource_optimizer.py's seed-guard gotcha for the analogous trap
    # with the seed guard itself).
    seed_employees(db_session)
    _next_id["n"] += 1
    e = Employee(
        id=f"ZMAPI{_next_id['n']}", name=f"Employee {_next_id['n']}", role="Developer", department="Engineering",
        join_date=dt.date(2020, 1, 1), available_hours_per_week=40.0,
    )
    db_session.add(e)
    db_session.commit()
    return e


@pytest.fixture()
def project(db_session) -> Project:
    p = Project(name="Manager Approval API Test", status="UPLOADED", start_date=MONDAY)
    db_session.add(p)
    db_session.commit()
    return p


def _reallocation_approval(client, auth_headers, db_session, project_id):
    """Builds a 2-task chain, confirms a fresh throwaway employee (lacking
    the required skill) as B's primary, gives a second fresh employee the
    skill, delays A, and replans -- exactly the flow test_replanning_api.py
    uses to produce a real REALLOCATION_APPROVAL row -- and returns
    (task_b, approval_dict, recommended_employee_id)."""
    skill = _unique_skill()
    current = _employee(db_session)
    recommended = _employee(db_session)

    a = client.post(
        f"/api/projects/{project_id}/tasks", json={"task_code": "A", "name": "A", "estimated_hours": 40},
        headers=auth_headers,
    ).json()
    b = client.post(
        f"/api/projects/{project_id}/tasks",
        json={"task_code": "B", "name": "B", "estimated_hours": 8, "required_skills_json": [skill]},
        headers=auth_headers,
    ).json()
    client.post(
        "/api/task-dependencies",
        json={"predecessor_task_id": a["id"], "successor_task_id": b["id"], "dependency_type": "FS"},
        headers=auth_headers,
    )
    client.post(f"/api/projects/{project_id}/schedule/generate", headers=auth_headers)
    client.post(f"/api/projects/{project_id}/critical-path/generate", headers=auth_headers)

    assignment = client.post(
        f"/api/tasks/{b['id']}/assignments", json={"employee_id": current.id, "is_primary": True}, headers=auth_headers,
    ).json()
    client.patch(f"/api/task-assignments/{assignment['id']}", json={"status": "CONFIRMED"}, headers=auth_headers)

    db_session.add(EmployeeSkill(
        employee_id=recommended.id, skill_name=skill, proficiency="EXPERT",
        years_experience=5.0, last_used_date=dt.date.today(), project_count=4,
    ))
    db_session.commit()

    a_full = client.get(f"/api/tasks/{a['id']}", headers=auth_headers).json()
    late_end = (dt.date.fromisoformat(a_full["planned_end"]) + dt.timedelta(days=10)).isoformat()
    client.patch(f"/api/tasks/{a['id']}/progress", json={"actual_end": late_end}, headers=auth_headers)

    replan = client.post(f"/api/projects/{project_id}/replan", headers=auth_headers).json()
    assert len(replan["reallocation_recommendations"]) == 1

    approvals = client.get(f"/api/projects/{project_id}/reallocation-recommendations", headers=auth_headers).json()
    return b, approvals[0], current.id, recommended.id


def test_decide_endpoint_requires_auth(client, project):
    resp = client.post("/api/manager-approvals/1/decide", json={"decision": "APPROVED"})
    assert resp.status_code == 401


def test_decide_endpoint_not_found(client, auth_headers):
    resp = client.post(
        "/api/manager-approvals/999999/decide", json={"decision": "APPROVED"}, headers=auth_headers,
    )
    assert resp.status_code == 404


def test_get_approval_endpoint_not_found(client, auth_headers):
    resp = client.get("/api/manager-approvals/999999", headers=auth_headers)
    assert resp.status_code == 404


def test_list_project_approvals_endpoint(client, auth_headers, db_session, project):
    b, approval, current_id, recommended_id = _reallocation_approval(client, auth_headers, db_session, project.id)

    resp = client.get(f"/api/projects/{project.id}/approvals", headers=auth_headers)
    assert resp.status_code == 200
    assert any(a["id"] == approval["id"] for a in resp.json())

    filtered = client.get(
        f"/api/projects/{project.id}/approvals?approval_type=REALLOCATION_APPROVAL&status=PROPOSED",
        headers=auth_headers,
    ).json()
    assert len(filtered) == 1

    none_left = client.get(
        f"/api/projects/{project.id}/approvals?status=CONFIRMED", headers=auth_headers,
    ).json()
    assert none_left == []


def test_approve_reallocation_via_api_updates_assignment(client, auth_headers, db_session, project):
    b, approval, current_id, recommended_id = _reallocation_approval(client, auth_headers, db_session, project.id)

    resp = client.post(
        f"/api/manager-approvals/{approval['id']}/decide",
        json={"decision": "APPROVED", "decision_reason": "Confirmed via API test"},
        headers=auth_headers,
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "CONFIRMED"
    assert body["decided_by"]
    assert body["decision_reason"] == "Confirmed via API test"

    assignments = client.get(f"/api/tasks/{b['id']}/assignments", headers=auth_headers).json()
    primary = next(a for a in assignments if a["is_primary"])
    assert primary["employee_id"] == recommended_id
    assert primary["status"] == "CONFIRMED"

    old = next(a for a in assignments if a["employee_id"] == current_id)
    assert old["is_primary"] is False
    assert old["status"] == "REJECTED"


def test_reject_reallocation_via_api_leaves_assignment_untouched(client, auth_headers, db_session, project):
    b, approval, current_id, recommended_id = _reallocation_approval(client, auth_headers, db_session, project.id)

    resp = client.post(
        f"/api/manager-approvals/{approval['id']}/decide", json={"decision": "REJECTED"}, headers=auth_headers,
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "REJECTED"

    assignments = client.get(f"/api/tasks/{b['id']}/assignments", headers=auth_headers).json()
    primary = next(a for a in assignments if a["is_primary"])
    assert primary["employee_id"] == current_id
    assert primary["status"] == "CONFIRMED"


def test_decide_endpoint_rejects_invalid_decision(client, auth_headers, db_session, project):
    b, approval, current_id, recommended_id = _reallocation_approval(client, auth_headers, db_session, project.id)

    resp = client.post(
        f"/api/manager-approvals/{approval['id']}/decide", json={"decision": "MAYBE"}, headers=auth_headers,
    )
    assert resp.status_code == 400


def test_decide_endpoint_rejects_double_decision(client, auth_headers, db_session, project):
    b, approval, current_id, recommended_id = _reallocation_approval(client, auth_headers, db_session, project.id)

    client.post(f"/api/manager-approvals/{approval['id']}/decide", json={"decision": "REJECTED"}, headers=auth_headers)
    resp = client.post(
        f"/api/manager-approvals/{approval['id']}/decide", json={"decision": "APPROVED"}, headers=auth_headers,
    )
    assert resp.status_code == 400
