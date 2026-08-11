"""9. RACI Agent -- deterministic rule engine assigning Responsible,
Accountable, Consulted and Informed for every project activity, drawing only
on the eligible/ranked pool produced upstream. No LLM: RACI assignment must
be a reproducible business rule, not a model guess."""
from app.agents.matching_utils import match_skills
from app.agents.state import PipelineState
from app.agents.tracing import trace_agent
from app.core.config import get_settings
from app.models.employee import Employee

settings = get_settings()


def run(state: PipelineState) -> PipelineState:
    db = state["db"]
    project_id = state["project_id"]
    activities = state["activities"]
    scored = state["scored"]
    eligibility = state["eligibility"]

    employees = {e.id: e for e in db.query(Employee).filter(Employee.id.in_(state["candidate_ids"])).all()}
    eligible_ids = [eid for eid, sc in scored.items() if sc["eligible"]]
    eligible_sorted = sorted(eligible_ids, key=lambda eid: scored[eid]["final_score"], reverse=True)

    pm_ids = [eid for eid in eligible_sorted if employees[eid].role == "Project Manager"]
    accountable_default = pm_ids[0] if pm_ids else None

    with trace_agent(db, project_id, "RACI Agent", {"activity_count": len(activities), "eligible_count": len(eligible_ids)}) as result:
        raci_matrix = []
        activity_recommendations = []
        responsible_count: dict[str, int] = {}
        assigned_on_activity: dict[int, set[str]] = {}

        for act in activities:
            act_id = act["id"]
            act_skills = act.get("required_skills") or []
            relevance = []
            for eid in eligible_sorted:
                emp_skills = [s.skill_name for s in employees[eid].skills]
                m = match_skills(act_skills, emp_skills) if act_skills else {"match_pct": 0.0}
                relevance.append((eid, m["match_pct"], scored[eid]["final_score"]))

            relevant = [r for r in relevance if r[1] > 0]
            relevant.sort(key=lambda r: (r[1], r[2]), reverse=True)
            fallback = sorted(relevance, key=lambda r: r[2], reverse=True)
            pool = relevant if relevant else fallback

            responsible = None
            for eid, _, _ in pool:
                if eligibility[eid]["primary_eligible"] and responsible_count.get(eid, 0) < settings.MAX_RESPONSIBLE_ACTIVITIES_PER_EMPLOYEE:
                    responsible = eid
                    break
            if responsible is None:
                primary_eligible_pool = [eid for eid, _, _ in pool if eligibility[eid]["primary_eligible"]]
                responsible = primary_eligible_pool[0] if primary_eligible_pool else (pool[0][0] if pool else None)

            accountable = accountable_default or responsible
            if accountable == responsible and len(pool) > 1 and accountable_default is None:
                # No PM eligible: fall back to the 2nd-best relevant candidate as Accountable
                # so R and A are not always forced onto the same single person.
                for eid, _, _ in pool:
                    if eid != responsible:
                        accountable = eid
                        break

            consulted = []
            for eid, pct, _ in pool:
                if eid in (responsible, accountable):
                    continue
                if pct >= settings.CONSULTED_SKILL_THRESHOLD:
                    consulted.append(eid)
                if len(consulted) >= 2:
                    break

            already_assigned = {responsible, accountable, *consulted}
            informed = []
            for other_act_id, ids in assigned_on_activity.items():
                for eid in ids:
                    if eid not in already_assigned and eid not in informed and len(informed) < 3:
                        informed.append(eid)

            if responsible:
                responsible_count[responsible] = responsible_count.get(responsible, 0) + 1

            act_assignments = {responsible} if responsible else set()
            if accountable:
                act_assignments.add(accountable)
            act_assignments.update(consulted)
            assigned_on_activity[act_id] = act_assignments

            for eid in act_assignments:
                role = "R" if eid == responsible else ("A" if eid == accountable else "C")
                raci_matrix.append({
                    "activity_id": act_id, "activity_name": act["name"], "employee_id": eid,
                    "raci_role": role, "score": scored[eid]["final_score"],
                })
            for eid in informed:
                raci_matrix.append({
                    "activity_id": act_id, "activity_name": act["name"], "employee_id": eid,
                    "raci_role": "I", "score": scored[eid]["final_score"],
                })

            # Per-activity Primary/Backup/Alternative, independent of R/A/C/I labels,
            # for the Recommendation Explanation page and the spec's Final
            # Recommendation output shape.
            pool_ids_in_order = [eid for eid, _, _ in pool]
            backup = next((eid for eid in pool_ids_in_order if eid != responsible), None)
            alternative = next((eid for eid in pool_ids_in_order if eid not in {responsible, backup}), None)
            activity_recommendations.append({
                "activity_id": act_id, "activity_name": act["name"],
                "primary": responsible, "backup": backup, "alternative": alternative,
                "primary_score": scored[responsible]["final_score"] if responsible else None,
                "backup_score": scored[backup]["final_score"] if backup else None,
                "alternative_score": scored[alternative]["final_score"] if alternative else None,
            })

        result["output"] = raci_matrix
        result["decision"] = f"Assigned RACI roles across {len(activities)} activities for {len(eligible_ids)} eligible candidates."
        result["evidence"] = [{"activity": a["name"], "required_skills": a.get("required_skills")} for a in activities]
        result["confidence"] = 92.0

    state["raci_matrix"] = raci_matrix
    state["activity_recommendations"] = activity_recommendations
    state.setdefault("agent_trace", []).append({"agent": "RACI Agent", "status": "COMPLETED"})
    return state
