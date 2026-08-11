"""5. Workload Agent -- computes live utilization from currently CONFIRMED
ProjectAssignment rows across all projects (not a static snapshot). No LLM:
deterministic arithmetic that directly feeds the hard workload constraint."""
from sqlalchemy import func

from app.agents.state import PipelineState
from app.agents.tracing import trace_agent
from app.core.config import get_settings
from app.models.employee import Employee
from app.models.project import ProjectAssignment

settings = get_settings()


def run(state: PipelineState) -> PipelineState:
    db = state["db"]
    project_id = state["project_id"]

    employees = db.query(Employee).filter(Employee.id.in_(state["candidate_ids"])).all()

    with trace_agent(db, project_id, "Workload Agent", {"max_utilization": settings.WORKLOAD_MAX_UTILIZATION}) as result:
        per_employee = {}
        overloaded_count = 0
        for emp in employees:
            rows = (
                db.query(ProjectAssignment)
                .filter(ProjectAssignment.employee_id == emp.id, ProjectAssignment.status == "CONFIRMED")
                .all()
            )
            allocated_hours = sum(r.allocated_hours_per_week for r in rows)
            current_project_count = len({r.project_id for r in rows})
            utilization = round(100.0 * allocated_hours / emp.available_hours_per_week, 2) if emp.available_hours_per_week else 100.0

            if utilization > settings.WORKLOAD_MAX_UTILIZATION:
                status = "OVERLOADED"
                overloaded_count += 1
            elif utilization >= 75.0:
                status = "HIGH"
            else:
                status = "NORMAL"

            per_employee[emp.id] = {
                "employee_id": emp.id,
                "current_project_count": current_project_count,
                "allocated_hours_per_week": allocated_hours,
                "available_hours_per_week": emp.available_hours_per_week,
                "utilization_percentage": utilization,
                "workload_status": status,
            }

        result["output"] = per_employee
        result["decision"] = f"{overloaded_count} of {len(per_employee)} candidates exceed the {settings.WORKLOAD_MAX_UTILIZATION}% workload threshold."
        result["evidence"] = [{"employee_id": eid, "utilization_percentage": d["utilization_percentage"]}
                               for eid, d in per_employee.items() if d["workload_status"] == "OVERLOADED"]
        result["confidence"] = 100.0

    state["workload_results"] = per_employee
    state.setdefault("agent_trace", []).append({"agent": "Workload Agent", "status": "COMPLETED"})
    return state
