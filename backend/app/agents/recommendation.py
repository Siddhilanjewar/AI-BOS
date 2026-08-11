"""8. Recommendation Agent -- deterministic project-wide ranking (Python
scoring engine + tie-breaking) with an LLM-authored explanation grounded in
the computed scores and eligibility facts. The LLM never computes scores."""
from app.agents.llm import get_llm_client
from app.agents.schemas import PROJECT_RANKING_EXPLANATION_SCHEMA
from app.agents.state import PipelineState
from app.agents.tracing import trace_agent
from app.scoring.engine import compute_score
from app.scoring.schemas import CandidateSubScores, ScoredCandidate
from app.scoring.tie_breaking import rank_candidates

SYSTEM_PROMPT = (
    "You are the Recommendation Agent. You are given the deterministically-computed final scores "
    "and eligibility facts for candidate employees (already ranked). Explain, in plain language, why "
    "the primary/backup/alternative candidates were selected and why the others were not, referencing "
    "ONLY the scores, ranks and failed-constraint facts given -- never invent skills or facts."
)


def run(state: PipelineState) -> PipelineState:
    db = state["db"]
    project_id = state["project_id"]
    sub_scores = state["sub_scores"]
    eligibility = state["eligibility"]

    with trace_agent(db, project_id, "Recommendation Agent", {"candidate_count": len(sub_scores)}) as result:
        scored = {}
        subs_by_id = {}
        eligible_candidates = []
        for eid, sub_dict in sub_scores.items():
            sub = CandidateSubScores(**sub_dict)
            subs_by_id[eid] = sub
            elig = eligibility[eid]
            final_score, breakdown = compute_score(sub)
            sc = ScoredCandidate(
                employee_id=eid, final_score=final_score, breakdown=breakdown,
                eligible=elig["eligible"], primary_eligible=elig["primary_eligible"],
                failed_constraints=elig["failed_constraints"],
            )
            scored[eid] = sc
            if elig["eligible"]:
                eligible_candidates.append(sc)

        ranked = rank_candidates(eligible_candidates, subs_by_id)
        ranking_out = [
            {"employee_id": r.employee_id, "final_score": r.final_score, "rank": r.rank, "tie_break_reason": r.tie_break_reason}
            for r in ranked
        ]

        primary = next((r for r in ranked if eligibility[r.employee_id]["primary_eligible"]), None)
        backup = next((r for r in ranked if r.employee_id != (primary.employee_id if primary else None)), None)
        alternative = next((r for r in ranked if r.employee_id not in {
            primary.employee_id if primary else None, backup.employee_id if backup else None}), None)

        recommendation = {
            "primary": primary.employee_id if primary else None,
            "backup": backup.employee_id if backup else None,
            "alternative": alternative.employee_id if alternative else None,
            "ranking": ranking_out,
        }

        # LLM explanation, grounded in the top handful of candidates only.
        top_n = ranked[:6]
        rejected_summaries = [
            {"employee_id": eid, "failed_constraints": eligibility[eid]["failed_constraints"]}
            for eid in sub_scores if not eligibility[eid]["eligible"]
        ][:6]

        user_lines = ["Ranked eligible candidates (best first):"]
        for r in top_n:
            sub = subs_by_id[r.employee_id]
            user_lines.append(
                f"- {r.employee_id}: final_score={r.final_score}, rank={r.rank}, "
                f"skill_match={sub.skill_match_score}, experience={sub.experience_score}, "
                f"availability={sub.availability_status}, workload={sub.workload_status}, "
                f"tie_break_reason={r.tie_break_reason}"
            )
        if rejected_summaries:
            user_lines.append("\nCandidates excluded by hard constraints:")
            for rej in rejected_summaries:
                user_lines.append(f"- {rej['employee_id']}: {', '.join(rej['failed_constraints'])}")
        user_lines.append(
            f"\nPrimary candidate: {recommendation['primary']}. Backup: {recommendation['backup']}. "
            f"Alternative: {recommendation['alternative']}."
        )

        client = get_llm_client()
        explanation = client.structured(SYSTEM_PROMPT, "\n".join(user_lines), PROJECT_RANKING_EXPLANATION_SCHEMA)
        recommendation["explanation"] = explanation

        result["output"] = recommendation
        result["decision"] = f"Primary={recommendation['primary']}, Backup={recommendation['backup']}, Alternative={recommendation['alternative']}"
        result["evidence"] = ranking_out
        result["confidence"] = 88.0

    state["scored"] = {eid: {
        "employee_id": sc.employee_id, "final_score": sc.final_score, "breakdown": sc.breakdown,
        "eligible": sc.eligible, "primary_eligible": sc.primary_eligible, "failed_constraints": sc.failed_constraints,
    } for eid, sc in scored.items()}
    state["ranking"] = ranking_out
    state["recommendation"] = recommendation
    state.setdefault("agent_trace", []).append({"agent": "Recommendation Agent", "status": "COMPLETED"})
    return state
