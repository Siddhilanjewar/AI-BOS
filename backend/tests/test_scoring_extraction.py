"""Direct unit tests for the scoring helpers extracted out of the agent
files in Phase 8 (app/scoring/experience_scoring.py, performance_scoring.py,
role_fit_scoring.py). These used to only be exercised indirectly through
test_pipeline_integration.py; now that app/services/resource_optimizer.py
also depends on them directly, they get direct coverage too."""
import datetime as dt

from app.models.employee import Employee, EmployeeCertification, EmployeePerformance, EmployeeProjectHistory, EmployeeSkill
from app.scoring.experience_scoring import compute_experience_score
from app.scoring.performance_scoring import compute_performance_score
from app.scoring.role_fit_scoring import compute_certification_score, compute_role_fit_score


def _employee(**overrides) -> Employee:
    defaults = dict(id="ZX1", name="Test", role="Backend Developer", department="Engineering", join_date=dt.date(2020, 1, 1))
    defaults.update(overrides)
    return Employee(**defaults)


def test_compute_experience_score_no_history_scores_zero():
    emp = _employee()
    emp.skills = []
    emp.project_history = []
    result = compute_experience_score(emp, ["Python"], [])
    assert result["relevant_project_count"] == 0
    assert result["experience_score"] == 0.0


def test_compute_experience_score_rewards_relevant_history():
    emp = _employee()
    emp.skills = [EmployeeSkill(skill_name="Python", years_experience=6.0, proficiency="EXPERT")]
    emp.project_history = [
        EmployeeProjectHistory(project_name="P1", role="Dev", technologies="Python,AWS", start_date=dt.date(2022, 1, 1), outcome_rating=90.0),
    ]
    result = compute_experience_score(emp, ["Python"], ["Python"])
    assert result["relevant_project_count"] == 1
    assert result["experience_score"] > 0


def test_compute_performance_score_defaults_to_50_with_no_reviews():
    emp = _employee()
    emp.performance_reviews = []
    assert compute_performance_score(emp)["performance_score"] == 50.0


def test_compute_performance_score_weighted_average():
    emp = _employee()
    emp.performance_reviews = [
        EmployeePerformance(review_period="2025-H1", quality_score=80, delivery_score=80, manager_eval_score=80, notes=""),
    ]
    assert compute_performance_score(emp)["performance_score"] == 80.0


def test_compute_role_fit_score_no_required_roles_is_neutral():
    assert compute_role_fit_score("Backend Developer", []) == 50.0


def test_compute_role_fit_score_exact_match_is_full():
    assert compute_role_fit_score("Backend Developer", ["Backend Developer"]) == 100.0


def test_compute_certification_score_no_certs_scores_zero():
    emp = _employee()
    emp.certifications = []
    assert compute_certification_score(emp, ["Python"], []) == 0.0


def test_compute_certification_score_relevant_cert():
    emp = _employee()
    emp.certifications = [EmployeeCertification(name="Python", issued_date=dt.date(2022, 1, 1))]
    assert compute_certification_score(emp, ["Python"], []) == 40.0
