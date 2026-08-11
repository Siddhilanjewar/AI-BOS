"""3. Experience Agent -- looks past raw years to genuinely relevant project
history. Pure Python scoring; LLM only writes the qualitative reason."""
from app.agents.llm import get_llm_client
from app.agents.matching_utils import match_skills
from app.agents.schemas import EXPERIENCE_REASON_SCHEMA
from app.agents.state import PipelineState
from app.agents.tracing import trace_agent
from app.models.employee import Employee

SYSTEM_PROMPT = (
    "You are the Experience Agent. For each employee you are given their relevant years of "
    "experience and a list of their genuinely relevant prior projects (with role, technologies "
    "and outcome rating). Write a one-to-two sentence reason explaining why their experience is "
    "(or is not) a strong fit, referencing ONLY the facts given -- do not invent project names, "
    "technologies, or years not listed."
)


def _compute_experience(employee: Employee, technologies: list[str], matched_skills: list[str]) -> dict:
    tech_set = {t.strip().lower() for t in technologies if t.strip()}
    matched_set = {s.lower() for s in matched_skills}

    relevant_skill_years = [s.years_experience for s in employee.skills if s.skill_name.lower() in matched_set]
    all_years = [s.years_experience for s in employee.skills]
    years_experience = max(relevant_skill_years) if relevant_skill_years else (max(all_years) if all_years else 0.0)

    relevant_projects = []
    for h in employee.project_history:
        proj_techs = {t.strip().lower() for t in h.technologies.split(",") if t.strip()}
        overlap = proj_techs & tech_set
        overlap_count = len(overlap)
        if overlap_count == 0 and tech_set and proj_techs:
            m = match_skills(list(tech_set), list(proj_techs))
            overlap_count = len(m["exact_matches"]) + len(m["semantic_matches"])
        if overlap_count > 0:
            relevant_projects.append({
                "project_name": h.project_name, "role": h.role,
                "technologies": h.technologies, "outcome_rating": h.outcome_rating,
                "overlap_count": overlap_count,
            })

    relevant_project_count = len(relevant_projects)
    avg_outcome = (sum(p["outcome_rating"] for p in relevant_projects) / relevant_project_count) if relevant_project_count else 0.0

    years_component = min(years_experience / 5.0, 1.0) * 100
    relevant_component = min(min(relevant_project_count / 4.0, 1.0) * 70 + (avg_outcome / 100) * 30, 100)
    experience_score = round(0.35 * years_component + 0.65 * relevant_component, 2)

    return {
        "years_experience": years_experience,
        "relevant_projects": relevant_projects,
        "relevant_project_count": relevant_project_count,
        "experience_score": experience_score,
    }


def run(state: PipelineState) -> PipelineState:
    db = state["db"]
    project_id = state["project_id"]
    technologies = state["requirements"].get("technologies", [])
    skill_results = state["skill_results"]

    employees = db.query(Employee).filter(Employee.id.in_(state["candidate_ids"])).all()

    with trace_agent(db, project_id, "Experience Agent", {"technologies": technologies}) as result:
        per_employee = {}
        for emp in employees:
            matched_skills = skill_results.get(emp.id, {}).get("matched_skills", [])
            per_employee[emp.id] = _compute_experience(emp, technologies, matched_skills)
            per_employee[emp.id]["employee_id"] = emp.id

        client = get_llm_client()
        user_lines = ["Employees and their relevant experience facts:\n"]
        for eid, data in per_employee.items():
            user_lines.append(
                f"\nEmployee {eid}: years_experience={data['years_experience']}, "
                f"relevant_project_count={data['relevant_project_count']}"
            )
            for p in data["relevant_projects"]:
                user_lines.append(f"  - '{p['project_name']}' as {p['role']} (outcome {p['outcome_rating']}/100)")
        reason_resp = client.structured(SYSTEM_PROMPT, "\n".join(user_lines), EXPERIENCE_REASON_SCHEMA)
        reasons = {e["employee_id"]: e.get("reason", "") for e in reason_resp.get("employees", [])}
        for eid in per_employee:
            per_employee[eid]["reason"] = reasons.get(eid, "")

        avg_score = round(sum(p["experience_score"] for p in per_employee.values()) / max(len(per_employee), 1), 2)
        result["output"] = per_employee
        result["decision"] = f"Evaluated experience for {len(per_employee)} candidates (avg score {avg_score})."
        result["evidence"] = [{"employee_id": eid, "relevant_projects": p["relevant_projects"]} for eid, p in per_employee.items() if p["relevant_projects"]]
        result["confidence"] = 85.0

    state["experience_results"] = per_employee
    state.setdefault("agent_trace", []).append({"agent": "Experience Agent", "status": "COMPLETED"})
    return state
