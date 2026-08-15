import datetime as dt


def test_create_project_requires_auth(client):
    resp = client.post("/api/projects", json={"name": "Bare Project"})
    assert resp.status_code == 401


def test_create_project_minimal(client, auth_headers):
    resp = client.post("/api/projects", json={"name": "Bare Project"}, headers=auth_headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["name"] == "Bare Project"
    assert body["status"] == "UPLOADED"
    assert body["start_date"] is None
    assert body["proposal_pdf_path"] == ""


def test_create_project_with_dates(client, auth_headers):
    resp = client.post(
        "/api/projects",
        json={
            "name": "Dated Project", "description": "A project with real dates",
            "start_date": "2026-03-01", "end_date": "2026-06-01",
        },
        headers=auth_headers,
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["start_date"] == "2026-03-01"
    assert body["end_date"] == "2026-06-01"
    assert body["description"] == "A project with real dates"

    list_resp = client.get("/api/projects", headers=auth_headers)
    assert any(p["id"] == body["id"] for p in list_resp.json())
