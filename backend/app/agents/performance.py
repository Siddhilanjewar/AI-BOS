"""6. Performance Agent -- aggregates weighted historical performance scores
(pure Python) and has the LLM summarize grounded evidence."""
from app.agents.llm import get_llm_client
from app.agents.schemas import PERFORMANCE_REASON_SCHEMA
from app.agents.state import PipelineState
from app.agents.tracing import trace_agent
from app.models.employee import Employee

SYSTEM_PROMPT = (
    "You are the Performance Agent. For each employee you are given their historical performance "
    "review scores and manager notes. Write a one-sentence evidence summary referencing ONLY the "
    "scores and notes given -- do not invent achievements or numbers not present."
)


def _compute_performance(employee: Employee) -> dict:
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


def run(state: PipelineState) -> PipelineState:
    db = state["db"]
    project_id = state["project_id"]
    employees = db.query(Employee).filter(Employee.id.in_(state["candidate_ids"])).all()

    with trace_agent(db, project_id, "Performance Agent", {}) as result:
        per_employee = {}
        for emp in employees:
            data = _compute_performance(emp)
            data["employee_id"] = emp.id
            per_employee[emp.id] = data

        client = get_llm_client()
        user_lines = ["Employees and their performance review facts:\n"]
        for eid, data in per_employee.items():
            user_lines.append(f"\nEmployee {eid}: performance_score={data['performance_score']}")
            for r in data["reviews_considered"]:
                user_lines.append(
                    f"  - {r['review_period']}: quality={r['quality_score']}, delivery={r['delivery_score']}, "
                    f"manager_eval={r['manager_eval_score']}. Notes: {r['notes']}"
                )
        reason_resp = client.structured(SYSTEM_PROMPT, "\n".join(user_lines), PERFORMANCE_REASON_SCHEMA)
        reasons = {e["employee_id"]: e.get("reason", "") for e in reason_resp.get("employees", [])}
        for eid in per_employee:
            per_employee[eid]["reason"] = reasons.get(eid, "")

        avg_score = round(sum(p["performance_score"] for p in per_employee.values()) / max(len(per_employee), 1), 2)
        result["output"] = per_employee
        result["decision"] = f"Aggregated performance for {len(per_employee)} candidates (avg {avg_score})."
        result["evidence"] = [{"employee_id": eid, "reviews": p["reviews_considered"]} for eid, p in per_employee.items()]
        result["confidence"] = 90.0

    state["performance_results"] = per_employee
    state.setdefault("agent_trace", []).append({"agent": "Performance Agent", "status": "COMPLETED"})
    return state
