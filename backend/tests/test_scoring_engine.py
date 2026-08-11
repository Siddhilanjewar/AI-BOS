from app.scoring.engine import compute_score, WEIGHTS
from app.scoring.schemas import CandidateSubScores


def test_weights_sum_to_one():
    assert round(sum(WEIGHTS.values()), 4) == 1.0


def test_perfect_candidate_scores_100():
    sub = CandidateSubScores(
        employee_id="E101",
        skill_match_score=100,
        experience_score=100,
        role_fit_score=100,
        relevant_project_score=100,
        certification_score=100,
        performance_score=100,
        availability_percentage=100,
    )
    score, breakdown = compute_score(sub)
    assert score == 100.0
    assert breakdown["skill_match_score"]["weighted_contribution"] == 40.0


def test_zero_candidate_scores_0():
    sub = CandidateSubScores(employee_id="E102", availability_percentage=0)
    score, _ = compute_score(sub)
    assert score == 0.0


def test_deterministic_weighted_breakdown():
    sub = CandidateSubScores(
        employee_id="E103",
        skill_match_score=90,
        experience_score=80,
        role_fit_score=70,
        relevant_project_score=60,
        certification_score=50,
        performance_score=40,
        availability_percentage=100,
    )
    score, breakdown = compute_score(sub)
    expected = (90 * 0.40) + (80 * 0.20) + (70 * 0.15) + (60 * 0.10) + (50 * 0.05) + (40 * 0.05) + (100 * 0.05)
    assert score == round(expected, 2)
    assert breakdown["experience_score"]["weighted_contribution"] == round(80 * 0.20, 4)


def test_scores_are_clamped_to_0_100():
    sub = CandidateSubScores(employee_id="E104", skill_match_score=150, experience_score=-20)
    score, breakdown = compute_score(sub)
    assert breakdown["skill_match_score"]["raw_score"] == 100.0
    assert breakdown["experience_score"]["raw_score"] == 0.0
