import pytest

from app.models.execution import ProjectTask, TaskDependency
from app.models.project import Project
from app.services.dependency_graph import (
    get_project_dependency_graph,
    validate_project_dependency_graph,
    would_create_cycle,
)


@pytest.fixture()
def project(db_session) -> Project:
    p = Project(name="Dependency Graph Test Project", status="UPLOADED")
    db_session.add(p)
    db_session.commit()
    return p


def _make_task(db_session, project_id, code) -> ProjectTask:
    t = ProjectTask(project_id=project_id, task_code=code, name=f"Task {code}")
    db_session.add(t)
    db_session.commit()
    return t


# --- service level ----------------------------------------------------------

def test_validate_project_dependency_graph_no_cycle(db_session, project):
    a = _make_task(db_session, project.id, "A")
    b = _make_task(db_session, project.id, "B")
    c = _make_task(db_session, project.id, "C")
    db_session.add_all([
        TaskDependency(predecessor_task_id=a.id, successor_task_id=b.id),
        TaskDependency(predecessor_task_id=b.id, successor_task_id=c.id),
    ])
    db_session.commit()

    assert validate_project_dependency_graph(db_session, project.id) == []


def test_validate_project_dependency_graph_detects_cycle(db_session, project):
    a = _make_task(db_session, project.id, "A")
    b = _make_task(db_session, project.id, "B")
    c = _make_task(db_session, project.id, "C")
    # inserted directly (bypassing the API's cycle guard) to test the validator itself
    db_session.add_all([
        TaskDependency(predecessor_task_id=a.id, successor_task_id=b.id),
        TaskDependency(predecessor_task_id=b.id, successor_task_id=c.id),
        TaskDependency(predecessor_task_id=c.id, successor_task_id=a.id),
    ])
    db_session.commit()

    errors = validate_project_dependency_graph(db_session, project.id)
    assert len(errors) == 1
    assert "cycle" in errors[0].lower()


def test_would_create_cycle_true_when_edge_closes_loop(db_session, project):
    a = _make_task(db_session, project.id, "A")
    b = _make_task(db_session, project.id, "B")
    c = _make_task(db_session, project.id, "C")
    db_session.add_all([
        TaskDependency(predecessor_task_id=a.id, successor_task_id=b.id),
        TaskDependency(predecessor_task_id=b.id, successor_task_id=c.id),
    ])
    db_session.commit()

    assert would_create_cycle(db_session, project.id, c.id, a.id) is True


def test_would_create_cycle_false_for_acyclic_addition(db_session, project):
    a = _make_task(db_session, project.id, "A")
    b = _make_task(db_session, project.id, "B")
    c = _make_task(db_session, project.id, "C")
    db_session.add(TaskDependency(predecessor_task_id=a.id, successor_task_id=b.id))
    db_session.commit()

    assert would_create_cycle(db_session, project.id, b.id, c.id) is False


def test_get_project_dependency_graph_returns_nodes_and_edges(db_session, project):
    a = _make_task(db_session, project.id, "A")
    b = _make_task(db_session, project.id, "B")
    db_session.add(TaskDependency(predecessor_task_id=a.id, successor_task_id=b.id, dependency_type="FS"))
    db_session.commit()

    graph = get_project_dependency_graph(db_session, project.id)
    assert {n["id"] for n in graph["nodes"]} == {a.id, b.id}
    assert len(graph["edges"]) == 1
    assert graph["edges"][0]["predecessor_task_id"] == a.id
    assert graph["edges"][0]["successor_task_id"] == b.id


# --- API level ---------------------------------------------------------------

def test_create_dependency_endpoint_rejects_cycle_against_existing_graph(client, auth_headers, project):
    a = client.post(f"/api/projects/{project.id}/tasks", json={"task_code": "A", "name": "A"}, headers=auth_headers).json()
    b = client.post(f"/api/projects/{project.id}/tasks", json={"task_code": "B", "name": "B"}, headers=auth_headers).json()
    c = client.post(f"/api/projects/{project.id}/tasks", json={"task_code": "C", "name": "C"}, headers=auth_headers).json()

    r1 = client.post("/api/task-dependencies", json={"predecessor_task_id": a["id"], "successor_task_id": b["id"]}, headers=auth_headers)
    assert r1.status_code == 200
    r2 = client.post("/api/task-dependencies", json={"predecessor_task_id": b["id"], "successor_task_id": c["id"]}, headers=auth_headers)
    assert r2.status_code == 200

    # C -> A would close the loop A -> B -> C -> A
    r3 = client.post("/api/task-dependencies", json={"predecessor_task_id": c["id"], "successor_task_id": a["id"]}, headers=auth_headers)
    assert r3.status_code == 400
    assert "cycle" in r3.json()["detail"].lower()


def test_dependency_graph_endpoint(client, auth_headers, project):
    a = client.post(f"/api/projects/{project.id}/tasks", json={"task_code": "A", "name": "A"}, headers=auth_headers).json()
    b = client.post(f"/api/projects/{project.id}/tasks", json={"task_code": "B", "name": "B"}, headers=auth_headers).json()
    client.post("/api/task-dependencies", json={"predecessor_task_id": a["id"], "successor_task_id": b["id"]}, headers=auth_headers)

    resp = client.get(f"/api/projects/{project.id}/dependency-graph", headers=auth_headers)
    assert resp.status_code == 200
    body = resp.json()
    assert len(body["nodes"]) == 2
    assert len(body["edges"]) == 1


def test_dependency_graph_validate_endpoint(client, auth_headers, db_session, project):
    a = client.post(f"/api/projects/{project.id}/tasks", json={"task_code": "A", "name": "A"}, headers=auth_headers).json()
    b = client.post(f"/api/projects/{project.id}/tasks", json={"task_code": "B", "name": "B"}, headers=auth_headers).json()
    client.post("/api/task-dependencies", json={"predecessor_task_id": a["id"], "successor_task_id": b["id"]}, headers=auth_headers)

    resp = client.get(f"/api/projects/{project.id}/dependency-graph/validate", headers=auth_headers)
    assert resp.status_code == 200
    assert resp.json() == {"valid": True, "errors": []}

    # force a cycle directly into the DB (the API would never allow this)
    db_session.add(TaskDependency(predecessor_task_id=b["id"], successor_task_id=a["id"]))
    db_session.commit()

    resp = client.get(f"/api/projects/{project.id}/dependency-graph/validate", headers=auth_headers)
    assert resp.status_code == 200
    body = resp.json()
    assert body["valid"] is False
    assert len(body["errors"]) == 1
