"""2. Skill Matching Agent -- exact + semantic skill matching against the
project's required skills, with LLM-authored evidence for every semantic
match (grounded strictly in the matched skill-name pairs, nothing else)."""
from app.agents.llm import get_llm_client
from app.agents.matching_utils import match_skills
from app.agents.schemas import SKILL_EVIDENCE_SCHEMA
from app.agents.state import PipelineState
from app.agents.tracing import trace_agent
from app.models.employee import Employee

SYSTEM_PROMPT = (
    "You are the Skill Matching Agent. For each employee you are given pairs of "
    "(required_skill, employee_skill) that a semantic-similarity search already matched. "
    "Write ONE short evidence sentence per pair explaining why the employee's skill is "
    "relevant to the required skill. Only reference the two skill names given -- do not "
    "invent technologies, projects, or claims not present in the pair."
)


def run(state: PipelineState) -> PipelineState:
    db = state["db"]
    project_id = state["project_id"]
    required_skills = state["requirements"].get("skills", [])

    employees = db.query(Employee).filter(Employee.employment_status == "ACTIVE").all()
    candidate_ids = [e.id for e in employees]

    input_payload = {"required_skills": required_skills, "candidate_count": len(candidate_ids)}

    with trace_agent(db, project_id, "Skill Matching Agent", input_payload) as result:
        per_employee = {}
        needs_evidence = []

        for emp in employees:
            emp_skill_names = [s.skill_name for s in emp.skills]
            m = match_skills(required_skills, emp_skill_names)
            per_employee[emp.id] = {
                "employee_id": emp.id,
                "matched_skills": m["exact_matches"] + [sm["employee_skill"] for sm in m["semantic_matches"]],
                "exact_matches": m["exact_matches"],
                "missing_skills": m["missing_skills"],
                "semantic_matches": m["semantic_matches"],
                "skill_match_score": m["match_pct"],
            }
            if m["semantic_matches"]:
                needs_evidence.append(emp.id)

        if needs_evidence:
            client = get_llm_client()
            user_lines = ["Employees and their semantic skill match pairs:\n"]
            for eid in needs_evidence:
                user_lines.append(f"\nEmployee {eid}:")
                for sm in per_employee[eid]["semantic_matches"]:
                    user_lines.append(f"  - required_skill='{sm['required_skill']}', employee_skill='{sm['employee_skill']}'")
            evidence_resp = client.structured(SYSTEM_PROMPT, "\n".join(user_lines), SKILL_EVIDENCE_SCHEMA)

            evidence_by_emp = {e["employee_id"]: e["semantic_matches"] for e in evidence_resp.get("employees", [])}
            for eid in needs_evidence:
                evidence_pairs = {(sm["required_skill"], sm["employee_skill"]): sm.get("evidence", "")
                                   for sm in evidence_by_emp.get(eid, [])}
                for sm in per_employee[eid]["semantic_matches"]:
                    sm["evidence"] = evidence_pairs.get((sm["required_skill"], sm["employee_skill"]), "")

        avg_score = round(sum(p["skill_match_score"] for p in per_employee.values()) / max(len(per_employee), 1), 2)
        result["output"] = per_employee
        result["decision"] = f"Scored {len(per_employee)} active employees against {len(required_skills)} required skills (avg {avg_score}%)."
        result["evidence"] = [{"employee_id": eid, "semantic_matches": per_employee[eid]["semantic_matches"]} for eid in needs_evidence]
        result["confidence"] = 85.0

    state["candidate_ids"] = candidate_ids
    state["skill_results"] = per_employee
    state.setdefault("agent_trace", []).append({"agent": "Skill Matching Agent", "status": "COMPLETED"})
    return state
