from app.scoring.schemas import CandidateSubScores, ScoredCandidate
from app.scoring.tie_breaking import rank_candidates


def _sub(employee_id, **overrides) -> CandidateSubScores:
    defaults = dict(
        employee_id=employee_id,
        mandatory_skill_match_pct=100.0,
        availability_status="AVAILABLE",
        utilization_percentage=50.0,
        experience_score=80.0,
        relevant_project_count=3,
        performance_score=80.0,
        current_project_count=2,
    )
    defaults.update(overrides)
    return CandidateSubScores(**defaults)


def test_no_tie_orders_strictly_by_score():
    candidates = [
        ScoredCandidate(employee_id="E101", final_score=90.0),
        ScoredCandidate(employee_id="E102", final_score=80.0),
    ]
    subs = {"E101": _sub("E101"), "E102": _sub("E102")}
    ranked = rank_candidates(candidates, subs)
    assert [r.employee_id for r in ranked] == ["E101", "E102"]
    assert ranked[1].tie_break_reason is None


def test_tie_broken_by_mandatory_skill_match():
    candidates = [
        ScoredCandidate(employee_id="E101", final_score=85.0),
        ScoredCandidate(employee_id="E102", final_score=85.0),
    ]
    subs = {
        "E101": _sub("E101", mandatory_skill_match_pct=100.0),
        "E102": _sub("E102", mandatory_skill_match_pct=80.0),
    }
    ranked = rank_candidates(candidates, subs)
    assert ranked[0].employee_id == "E101"
    assert "mandatory skill match" in ranked[1].tie_break_reason


def test_tie_broken_by_availability_when_skills_equal():
    candidates = [
        ScoredCandidate(employee_id="E101", final_score=85.0),
        ScoredCandidate(employee_id="E102", final_score=85.0),
    ]
    subs = {
        "E101": _sub("E101", availability_status="AVAILABLE"),
        "E102": _sub("E102", availability_status="PARTIALLY_AVAILABLE"),
    }
    ranked = rank_candidates(candidates, subs)
    assert ranked[0].employee_id == "E101"
    assert "availability" in ranked[1].tie_break_reason


def test_fully_tied_candidates_report_reason():
    candidates = [
        ScoredCandidate(employee_id="E101", final_score=85.0),
        ScoredCandidate(employee_id="E102", final_score=85.0),
    ]
    subs = {"E101": _sub("E101"), "E102": _sub("E102")}
    ranked = rank_candidates(candidates, subs)
    assert ranked[1].tie_break_reason is not None
