import pytest

from app.models.project import Project


@pytest.fixture()
def project(db_session) -> Project:
    p = Project(name="Execution API Test Project", status="UPLOADED")
    db_session.add(p)
    db_session.commit()
    return p


def test_milestone_lifecycle(client, auth_headers, project):
    resp = client.post(
        f"/api/projects/{project.id}/milestones",
        json={"name": "Design", "sequence": 1},
        headers=auth_headers,
    )
    assert resp.status_code == 200, resp.text
    milestone = resp.json()
    assert milestone["status"] == "PLANNED"
    assert milestone["project_id"] == project.id

    resp = client.get(f"/api/projects/{project.id}/milestones", headers=auth_headers)
    assert resp.status_code == 200
    assert any(m["id"] == milestone["id"] for m in resp.json())

    resp = client.patch(
        f"/api/milestones/{milestone['id']}",
        json={"status": "IN_PROGRESS", "progress_percentage": 25.0},
        headers=auth_headers,
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "IN_PROGRESS"
    assert resp.json()["progress_percentage"] == 25.0

    resp = client.delete(f"/api/milestones/{milestone['id']}", headers=auth_headers)
    assert resp.status_code == 204

    resp = client.get(f"/api/milestones/{milestone['id']}", headers=auth_headers)
    assert resp.status_code == 404


def test_milestone_requires_auth(client, project):
    resp = client.get(f"/api/projects/{project.id}/milestones")
    assert resp.status_code == 401


def test_task_creation_with_milestone_and_subtask(client, auth_headers, project):
    milestone_resp = client.post(
        f"/api/projects/{project.id}/milestones", json={"name": "Backend"}, headers=auth_headers
    )
    milestone_id = milestone_resp.json()["id"]

    parent_resp = client.post(
        f"/api/projects/{project.id}/tasks",
        json={"milestone_id": milestone_id, "task_code": "T1", "name": "Build API", "estimated_hours": 40},
        headers=auth_headers,
    )
    assert parent_resp.status_code == 200, parent_resp.text
    parent = parent_resp.json()
    assert parent["status"] == "NOT_STARTED"
    assert parent["milestone_id"] == milestone_id

    child_resp = client.post(
        f"/api/projects/{project.id}/tasks",
        json={"parent_task_id": parent["id"], "task_code": "T1-1", "name": "Build auth endpoint"},
        headers=auth_headers,
    )
    assert child_resp.status_code == 200, child_resp.text
    assert child_resp.json()["parent_task_id"] == parent["id"]

    list_resp = client.get(f"/api/projects/{project.id}/tasks?milestone_id={milestone_id}", headers=auth_headers)
    assert list_resp.status_code == 200
    assert [t["id"] for t in list_resp.json()] == [parent["id"]]


def test_task_rejects_milestone_from_other_project(client, auth_headers, db_session, project):
    other_project = Project(name="Other Project", status="UPLOADED")
    db_session.add(other_project)
    db_session.commit()

    other_milestone_resp = client.post(
        f"/api/projects/{other_project.id}/milestones", json={"name": "Other Milestone"}, headers=auth_headers
    )
    other_milestone_id = other_milestone_resp.json()["id"]

    resp = client.post(
        f"/api/projects/{project.id}/tasks",
        json={"milestone_id": other_milestone_id, "task_code": "X1", "name": "Cross-project task"},
        headers=auth_headers,
    )
    assert resp.status_code == 400


def test_task_code_uniqueness_conflict_returns_409(client, auth_headers, project):
    body = {"task_code": "DUP", "name": "First"}
    resp1 = client.post(f"/api/projects/{project.id}/tasks", json=body, headers=auth_headers)
    assert resp1.status_code == 200

    resp2 = client.post(f"/api/projects/{project.id}/tasks", json={**body, "name": "Second"}, headers=auth_headers)
    assert resp2.status_code == 409


def test_dependency_lifecycle_and_validation(client, auth_headers, project):
    task_a = client.post(
        f"/api/projects/{project.id}/tasks", json={"task_code": "A", "name": "A"}, headers=auth_headers
    ).json()
    task_b = client.post(
        f"/api/projects/{project.id}/tasks", json={"task_code": "B", "name": "B"}, headers=auth_headers
    ).json()

    resp = client.post(
        "/api/task-dependencies",
        json={"predecessor_task_id": task_a["id"], "successor_task_id": task_b["id"], "dependency_type": "FS"},
        headers=auth_headers,
    )
    assert resp.status_code == 200, resp.text

    dep_resp = client.get(f"/api/tasks/{task_a['id']}/dependencies", headers=auth_headers)
    assert dep_resp.status_code == 200
    assert len(dep_resp.json()["successors"]) == 1

    succ_dep_resp = client.get(f"/api/tasks/{task_b['id']}/dependencies", headers=auth_headers)
    assert len(succ_dep_resp.json()["predecessors"]) == 1

    # self-dependency rejected
    resp = client.post(
        "/api/task-dependencies",
        json={"predecessor_task_id": task_a["id"], "successor_task_id": task_a["id"]},
        headers=auth_headers,
    )
    assert resp.status_code == 400

    # duplicate pair rejected
    resp = client.post(
        "/api/task-dependencies",
        json={"predecessor_task_id": task_a["id"], "successor_task_id": task_b["id"]},
        headers=auth_headers,
    )
    assert resp.status_code == 409

    # invalid dependency type rejected
    resp = client.post(
        "/api/task-dependencies",
        json={"predecessor_task_id": task_a["id"], "successor_task_id": task_b["id"], "dependency_type": "ZZ"},
        headers=auth_headers,
    )
    assert resp.status_code == 400


def test_assignment_lifecycle_and_unknown_employee(client, auth_headers, project):
    task = client.post(
        f"/api/projects/{project.id}/tasks", json={"task_code": "AS1", "name": "Assignable task"}, headers=auth_headers
    ).json()

    resp = client.post(
        f"/api/tasks/{task['id']}/assignments",
        json={"employee_id": "E999", "raci_role": "R"},
        headers=auth_headers,
    )
    assert resp.status_code == 404

    resp = client.post(
        f"/api/tasks/{task['id']}/assignments",
        json={"employee_id": "E101", "raci_role": "R", "is_primary": True},
        headers=auth_headers,
    )
    assert resp.status_code == 200, resp.text
    assignment = resp.json()
    assert assignment["status"] == "PROPOSED"

    resp = client.patch(
        f"/api/task-assignments/{assignment['id']}", json={"status": "CONFIRMED"}, headers=auth_headers
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "CONFIRMED"

    list_resp = client.get(f"/api/tasks/{task['id']}/assignments", headers=auth_headers)
    assert len(list_resp.json()) == 1

    resp = client.delete(f"/api/task-assignments/{assignment['id']}", headers=auth_headers)
    assert resp.status_code == 204


def test_comment_lifecycle(client, auth_headers, project):
    task = client.post(
        f"/api/projects/{project.id}/tasks", json={"task_code": "CM1", "name": "Commentable task"}, headers=auth_headers
    ).json()

    resp = client.post(
        f"/api/tasks/{task['id']}/comments", json={"author": "pm@example.com", "comment": "Looks good"}, headers=auth_headers
    )
    assert resp.status_code == 200, resp.text

    list_resp = client.get(f"/api/tasks/{task['id']}/comments", headers=auth_headers)
    assert len(list_resp.json()) == 1
    assert list_resp.json()[0]["comment"] == "Looks good"


def test_task_status_update_records_history(client, auth_headers, project):
    task = client.post(
        f"/api/projects/{project.id}/tasks", json={"task_code": "ST1", "name": "Status task"}, headers=auth_headers
    ).json()
    assert task["status"] == "NOT_STARTED"

    resp = client.patch(f"/api/tasks/{task['id']}", json={"status": "IN_PROGRESS"}, headers=auth_headers)
    assert resp.status_code == 200
    assert resp.json()["status"] == "IN_PROGRESS"

    history_resp = client.get(f"/api/tasks/{task['id']}/status-history", headers=auth_headers)
    assert history_resp.status_code == 200
    history = history_resp.json()
    assert len(history) == 1
    assert history[0]["old_status"] == "NOT_STARTED"
    assert history[0]["new_status"] == "IN_PROGRESS"
    assert history[0]["changed_by"]

    # setting the same status again should NOT record a duplicate history entry
    resp = client.patch(f"/api/tasks/{task['id']}", json={"status": "IN_PROGRESS"}, headers=auth_headers)
    assert resp.status_code == 200
    history_resp = client.get(f"/api/tasks/{task['id']}/status-history", headers=auth_headers)
    assert len(history_resp.json()) == 1
