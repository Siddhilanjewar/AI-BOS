def test_evaluate_skills_endpoint_requires_auth(client):
    resp = client.post("/api/rag/evaluate/skills")
    assert resp.status_code == 401


def test_evaluate_skills_endpoint_default_k(client, auth_headers):
    resp = client.post("/api/rag/evaluate/skills", headers=auth_headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["collection"] == "employee_skills"
    assert body["k_values"] == [1, 3, 5]
    assert body["query_count"] > 0
    assert len(body["per_query"]) == body["query_count"]
    assert "mean_reciprocal_rank" in body["aggregate"]


def test_evaluate_skills_endpoint_custom_k(client, auth_headers):
    resp = client.post("/api/rag/evaluate/skills?k=1,2", headers=auth_headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["k_values"] == [1, 2]
    assert set(body["aggregate"].keys()) == {
        "mean_reciprocal_rank", "mean_precision_at_1", "mean_recall_at_1",
        "mean_precision_at_2", "mean_recall_at_2",
    }


def test_evaluate_skills_endpoint_rejects_malformed_k(client, auth_headers):
    resp = client.post("/api/rag/evaluate/skills?k=not-a-number", headers=auth_headers)
    assert resp.status_code == 400


def test_evaluate_skills_endpoint_rejects_non_positive_k(client, auth_headers):
    resp = client.post("/api/rag/evaluate/skills?k=0,3", headers=auth_headers)
    assert resp.status_code == 400

    resp = client.post("/api/rag/evaluate/skills?k=-1", headers=auth_headers)
    assert resp.status_code == 400
