"""Deterministic performance scoring -- extracted from app/agents/performance.py
(Phase 6) so it can be reused by both the existing 11-agent pipeline (against
ProjectActivity) and the Phase 8 resource optimizer (against ProjectTask)
without duplicating the same arithmetic in two places. Pure Python, no LLM,
no DB writes."""
from app.models.employee import Employee


def compute_performance_score(employee: Employee) -> dict:
    reviews = employee.performance_reviews
    if not reviews:
        return {"performance_score": 50.0, "reviews_considered": []}

    weighted = [r.quality_score * 0.4 + r.delivery_score * 0.3 + r.manager_eval_score * 0.3 for r in reviews]
    score = round(sum(weighted) / len(weighted), 2)
    return {
        "performance_score": score,
        "reviews_considered": [
            {"review_period": r.review_period, "quality_score": r.quality_score, "delivery_score": r.delivery_score,
             "manager_eval_score": r.manager_eval_score, "notes": r.notes}
            for r in reviews
        ],
    }
