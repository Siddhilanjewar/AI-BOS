"""3. Experience Agent -- looks past raw years to genuinely relevant project
history. Pure Python scoring; LLM only writes the qualitative reason."""
from app.agents.llm import get_llm_client
from app.agents.schemas import EXPERIENCE_REASON_SCHEMA
from app.agents.state import PipelineState
from app.agents.tracing import trace_agent
from app.models.employee import Employee
from app.scoring.experience_scoring import compute_experience_score

SYSTEM_PROMPT = (
    "You are the Experience Agent. For each employee you are given their relevant years of "
    "experience and a list of their genuinely relevant prior projects (with role, technologies "
    "and outcome rating). Write a one-to-two sentence reason explaining why their experience is "
    "(or is not) a strong fit, referencing ONLY the facts given -- do not invent project names, "
    "technologies, or years not listed."
)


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
            per_employee[emp.id] = compute_experience_score(emp, technologies, matched_skills)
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
