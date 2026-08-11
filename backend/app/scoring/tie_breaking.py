"""Ordered tie-breaking rules, applied only when two or more eligible
candidates have an equal (within epsilon) final deterministic score.

Order per spec:
1. Mandatory skill match
2. Availability
3. Workload
4. Relevant experience
5. Relevant project history
6. Performance
7. Current project count
"""
from dataclasses import dataclass

from app.scoring.schemas import ScoredCandidate

SCORE_EPSILON = 0.01

_AVAILABILITY_RANK = {"AVAILABLE": 2, "PARTIALLY_AVAILABLE": 1, "UNAVAILABLE": 0}


@dataclass
class RankedCandidate:
    employee_id: str
    final_score: float
    rank: int
    tie_break_reason: str | None = None


def _criteria_key(candidate: ScoredCandidate, subs_by_id: dict):
    sub = subs_by_id[candidate.employee_id]
    return (
        sub.mandatory_skill_match_pct,               # 1. mandatory skill match (higher better)
        _AVAILABILITY_RANK.get(sub.availability_status, 0),  # 2. availability (higher better)
        -sub.utilization_percentage,                  # 3. workload (lower utilization better)
        sub.experience_score,                          # 4. relevant experience (higher better)
        sub.relevant_project_count,                    # 5. relevant project history (higher better)
        sub.performance_score,                          # 6. performance (higher better)
        -sub.current_project_count,                     # 7. current project count (lower better)
    )


_CRITERIA_NAMES = [
    "mandatory skill match",
    "availability",
    "workload",
    "relevant experience",
    "relevant project history",
    "performance",
    "current project count",
]


def rank_candidates(candidates: list[ScoredCandidate], subs_by_id: dict) -> list[RankedCandidate]:
    """Ranks eligible candidates by final_score desc, breaking ties with the
    ordered criteria above. Returns candidates annotated with a human-readable
    tie_break_reason whenever a tie was actually broken."""
    if not candidates:
        return []

    sorted_candidates = sorted(
        candidates,
        key=lambda c: (round(c.final_score, 2), _criteria_key(c, subs_by_id)),
        reverse=True,
    )

    ranked: list[RankedCandidate] = []
    for i, cand in enumerate(sorted_candidates):
        reason = None
        if i > 0:
            prev = sorted_candidates[i - 1]
            if abs(prev.final_score - cand.final_score) < SCORE_EPSILON:
                prev_key = _criteria_key(prev, subs_by_id)
                cur_key = _criteria_key(cand, subs_by_id)
                for idx, name in enumerate(_CRITERIA_NAMES):
                    if prev_key[idx] != cur_key[idx]:
                        reason = (
                            f"Tied with {prev.employee_id} on final score "
                            f"({cand.final_score}); resolved by '{name}' "
                            f"({prev.employee_id} ranked higher)"
                        )
                        break
                if reason is None:
                    reason = (
                        f"Fully tied with {prev.employee_id} on all tie-break criteria; "
                        f"order retained from stable sort"
                    )
        ranked.append(RankedCandidate(employee_id=cand.employee_id, final_score=cand.final_score, rank=i + 1, tie_break_reason=reason))
    return ranked
