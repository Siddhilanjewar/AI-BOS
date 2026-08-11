"""4. Availability Agent -- pure date-overlap arithmetic against project
timeline, holidays and leave. No LLM call: there is nothing to reason about,
only arithmetic, and the result must be exact."""
from app.agents.state import PipelineState
from app.agents.tracing import trace_agent
from app.models.employee import Employee
from app.models.project import Project


def _overlap_days(a_start, a_end, b_start, b_end) -> int:
    start = max(a_start, b_start)
    end = min(a_end, b_end)
    return max((end - start).days + 1, 0)


def _compute_availability(employee: Employee, project_start, project_end) -> dict:
    if not project_start or not project_end:
        return {"availability_status": "AVAILABLE", "availability_percentage": 100.0, "conflicts": [],
                "joined_before_project_start": True}

    project_days = (project_end - project_start).days + 1
    total_overlap = 0
    conflicts = []
    for rec in employee.availability_records:
        if rec.date_to < project_start or rec.date_from > project_end:
            continue
        days = _overlap_days(rec.date_from, rec.date_to, project_start, project_end)
        if days > 0:
            total_overlap += days
            conflicts.append({
                "type": rec.type, "reason": rec.reason,
                "date_from": rec.date_from.isoformat(), "date_to": rec.date_to.isoformat(),
                "overlap_days": days,
            })

    total_overlap = min(total_overlap, project_days)
    if total_overlap >= project_days:
        status = "UNAVAILABLE"
    elif total_overlap > 0:
        status = "PARTIALLY_AVAILABLE"
    else:
        status = "AVAILABLE"

    availability_percentage = round(100.0 * (1 - total_overlap / project_days), 2)
    joined_before_start = employee.join_date <= project_start

    return {
        "availability_status": status,
        "availability_percentage": availability_percentage,
        "conflicts": conflicts,
        "joined_before_project_start": joined_before_start,
    }


def run(state: PipelineState) -> PipelineState:
    db = state["db"]
    project_id = state["project_id"]
    project = db.get(Project, project_id)

    employees = db.query(Employee).filter(Employee.id.in_(state["candidate_ids"])).all()

    input_payload = {"project_start": str(project.start_date), "project_end": str(project.end_date)}
    with trace_agent(db, project_id, "Availability Agent", input_payload) as result:
        per_employee = {}
        unavailable_count = 0
        for emp in employees:
            data = _compute_availability(emp, project.start_date, project.end_date)
            data["employee_id"] = emp.id
            per_employee[emp.id] = data
            if data["availability_status"] == "UNAVAILABLE":
                unavailable_count += 1

        result["output"] = per_employee
        result["decision"] = f"{unavailable_count} of {len(per_employee)} candidates fully unavailable during the project window."
        result["evidence"] = [{"employee_id": eid, "conflicts": d["conflicts"]} for eid, d in per_employee.items() if d["conflicts"]]
        result["confidence"] = 100.0  # deterministic date arithmetic

    state["availability_results"] = per_employee
    state.setdefault("agent_trace", []).append({"agent": "Availability Agent", "status": "COMPLETED"})
    return state
