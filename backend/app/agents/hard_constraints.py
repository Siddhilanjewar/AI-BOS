"""7. Hard Constraint Filter -- combines all upstream agent outputs into the
CandidateSubScores used by the deterministic scoring engine, computes the two
scoring dimensions with no dedicated agent (Role Fit, Certification -- both
simple deterministic derivations, not LLM judgments), and applies the hard
eligibility gate. Nothing downstream can override a NOT_ELIGIBLE verdict."""
from dataclasses import asdict

from app.agents.state import PipelineState
from app.agents.tracing import trace_agent
from app.models.employee import Employee
from app.scoring.constraints import check_hard_constraints
from app.scoring.role_fit_scoring import compute_certification_score, compute_role_fit_score
from app.scoring.schemas import CandidateSubScores


def run(state: PipelineState) -> PipelineState:
    db = state["db"]
    project_id = state["project_id"]
    requirements = state["requirements"]
    required_skills = requirements.get("skills", [])
    required_roles = requirements.get("roles", [])
    technologies = requirements.get("technologies", [])

    employees = {e.id: e for e in db.query(Employee).filter(Employee.id.in_(state["candidate_ids"])).all()}

    with trace_agent(db, project_id, "Hard Constraint Filter", {"required_skills": required_skills, "required_roles": required_roles}) as result:
        sub_scores = {}
        eligibility = {}
        not_eligible_count = 0

        for eid, emp in employees.items():
            skill = state["skill_results"][eid]
            exp = state["experience_results"][eid]
            avail = state["availability_results"][eid]
            workload = state["workload_results"][eid]
            perf = state["performance_results"][eid]

            role_fit = compute_role_fit_score(emp.role, required_roles)
            cert_score = compute_certification_score(emp, required_skills, technologies)

            mandatory_ok = (
                skill["skill_match_score"] >= 15.0  # settings.MANDATORY_SKILL_MIN_PCT, inlined to avoid extra import cycle
                or role_fit >= 70.0
            )

            sub = CandidateSubScores(
                employee_id=eid,
                skill_match_score=skill["skill_match_score"],
                experience_score=exp["experience_score"],
                role_fit_score=role_fit,
                relevant_project_score=min(exp["relevant_project_count"] * 25.0, 100.0),
                certification_score=cert_score,
                performance_score=perf["performance_score"],
                availability_percentage=avail["availability_percentage"],
                mandatory_skills_satisfied=mandatory_ok,
                mandatory_skill_match_pct=skill["skill_match_score"],
                availability_status=avail["availability_status"],
                workload_status=workload["workload_status"],
                utilization_percentage=workload["utilization_percentage"],
                current_project_count=workload["current_project_count"],
                relevant_project_count=exp["relevant_project_count"],
                employment_status=emp.employment_status,
                joined_before_project_start=avail["joined_before_project_start"],
            )
            sub_scores[eid] = asdict(sub)

            elig = check_hard_constraints(sub)
            eligibility[eid] = asdict(elig)
            if not elig.eligible:
                not_eligible_count += 1

        result["output"] = {"eligibility": eligibility}
        result["decision"] = f"{len(employees) - not_eligible_count} of {len(employees)} candidates are ELIGIBLE after hard constraints."
        result["evidence"] = [{"employee_id": eid, "failed_constraints": e["failed_constraints"]}
                               for eid, e in eligibility.items() if e["failed_constraints"]]
        result["confidence"] = 100.0

    state["sub_scores"] = sub_scores
    state["eligibility"] = eligibility
    state.setdefault("agent_trace", []).append({"agent": "Hard Constraint Filter", "status": "COMPLETED"})
    return state
