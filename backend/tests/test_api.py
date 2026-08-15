from app.db import seed_data


def test_health_check_requires_no_auth(client):
    resp = client.get("/api/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"


def test_employees_endpoint_requires_auth(client):
    resp = client.get("/api/employees")
    assert resp.status_code == 401


def test_login_and_list_employees(client, auth_headers):
    resp = client.get("/api/employees", headers=auth_headers)
    assert resp.status_code == 200
    employees = resp.json()
    assert len(employees) == 18
    assert any(e["id"] == "E101" for e in employees)


def test_get_employee_detail(client, auth_headers):
    resp = client.get("/api/employees/E101", headers=auth_headers)
    assert resp.status_code == 200
    data = resp.json()
    assert data["name"] == "Priya Sharma"
    assert len(data["skills"]) > 0


def test_get_employee_404(client, auth_headers):
    resp = client.get("/api/employees/E999", headers=auth_headers)
    assert resp.status_code == 404


def test_dashboard_summary(client, auth_headers):
    resp = client.get("/api/dashboard/summary", headers=auth_headers)
    assert resp.status_code == 200
    data = resp.json()
    assert data["total_employees"] == 18
    assert "projects_by_status" in data


def test_login_wrong_password_rejected(client):
    resp = client.post("/api/auth/login", json={"email": seed_data.DEFAULT_ADMIN_USER["email"], "password": "wrong"})
    assert resp.status_code == 401
