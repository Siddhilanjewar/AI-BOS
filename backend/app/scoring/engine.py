"""Deterministic scoring engine.

Per the spec: the LLM must never calculate the final numerical score. This
module is pure Python/arithmetic and is fully unit-testable without any
network or LLM calls.
"""
from app.scoring.schemas import CandidateSubScores

WEIGHTS = {
    "skill_match_score": 0.40,
    "experience_score": 0.20,
    "role_fit_score": 0.15,
    "relevant_project_score": 0.10,
    "certification_score": 0.05,
    "performance_score": 0.05,
    "availability_percentage": 0.05,
}

assert round(sum(WEIGHTS.values()), 4) == 1.0


def compute_score(sub: CandidateSubScores) -> tuple[float, dict]:
    """Returns (final_score rounded to 2dp, breakdown dict of weighted contributions)."""
    breakdown = {}
    total = 0.0
    for field_name, weight in WEIGHTS.items():
        raw = max(0.0, min(100.0, getattr(sub, field_name)))
        contribution = round(raw * weight, 4)
        breakdown[field_name] = {
            "raw_score": raw,
            "weight": weight,
            "weighted_contribution": contribution,
        }
        total += contribution
    return round(total, 2), breakdown
