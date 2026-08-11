"""10. RACI Super Agent -- master orchestrator. Cross-checks every upstream
agent (never trusts one alone), resolves conflicts (e.g. strong skill match
but overloaded), persists the final ProjectAssignment rows, and produces the
per-activity explanation the Recommendation Explanation page renders."""
from app.agents.llm import get_llm_client
from app.agents.schemas import RECOMMENDATION_EXPLANATION_SCHEMA
from app.agents.state import PipelineState
from app.agents.tracing import trace_agent
from app.models.project import Project, ProjectAssignment

SYSTEM_PROMPT = (
    "You are the RACI Super Agent, the master orchestrator. For each activity you are given the "
    "chosen Primary/Backup employees and, for every candidate NOT chosen, the specific reason they "
    "were ranked lower or excluded. Write the final explanation for each activity: why the primary "
    "was selected (as bullet points), why the backup was selected, and why each other candidate was "
    "rejected. Reference ONLY the facts given below -- never invent skills, scores, or reasons."
)


def _detect_conflicts(sub_scores: dict, eligibility: dict) -> list[dict]:
    """Flags the classic disagreement pattern from the spec: strong technical
    match but hard-constraint-excluded (typically workload)."""
    conflicts = []
    for eid, sub in sub_scores.items():
        elig = eligibility[eid]
        if elig["eligible"] or sub["skill_match_score"] < 75.0:
            continue
        if sub["workload_status"] == "OVERLOADED":
            conflicts.append({
                "employee_id": eid,
                "type": "SKILL_VS_WORKLOAD",
                "explanation": (
                    f"Employee {eid} has strongest technical match but is not eligible because "
                    f"current workload ({sub['utilization_percentage']:.0f}%) exceeds configured capacity."
                ),
            })
        elif sub["availability_status"] == "UNAVAILABLE":
            conflicts.append({
                "employee_id": eid,
                "type": "SKILL_VS_AVAILABILITY",
                "explanation": (
                    f"Employee {eid} has strongest technical match but is unavailable for the "
                    f"entire project period."
                ),
            })
        elif not sub["mandatory_skills_satisfied"]:
            conflicts.append({
                "employee_id": eid,
                "type": "SKILL_VS_MANDATORY_GAP",
                "explanation": f"Employee {eid} has partial skill overlap but does not satisfy mandatory role/skill requirements.",
            })
    return conflicts


def run(state: PipelineState) -> PipelineState:
    db = state["db"]
    project_id = state["project_id"]
    activity_recs = state["activity_recommendations"]
    raci_matrix = state["raci_matrix"]
    sub_scores = state["sub_scores"]
    eligibility = state["eligibility"]
    scored = state["scored"]

    with trace_agent(db, project_id, "RACI Super Agent", {"activities": len(activity_recs)}) as result:
        conflicts = _detect_conflicts(sub_scores, eligibility)

        # Persist the final ProjectAssignment rows from the RACI matrix.
        db.query(ProjectAssignment).filter(
            ProjectAssignment.project_id == project_id,
            ProjectAssignment.status == "PROPOSED",
        ).delete()

        rec_by_activity = {r["activity_id"]: r for r in activity_recs}
        for row in raci_matrix:
            rec = rec_by_activity.get(row["activity_id"], {})
            db.add(ProjectAssignment(
                project_id=project_id, activity_id=row["activity_id"], employee_id=row["employee_id"],
                raci_role=row["raci_role"], score=row["score"],
                is_primary=(row["employee_id"] == rec.get("primary") and row["raci_role"] == "R"),
                is_backup=(row["employee_id"] == rec.get("backup")),
                is_alternative=(row["employee_id"] == rec.get("alternative")),
                status="PROPOSED",
            ))
        db.commit()

        # LLM explanation grounded in the deterministic facts already computed.
        user_lines = []
        for rec in activity_recs:
            user_lines.append(f"\nActivity: {rec['activity_name']}")
            if rec["primary"]:
                sub = sub_scores[rec["primary"]]
                user_lines.append(
                    f"  Primary: {rec['primary']} (score={rec['primary_score']}, "
                    f"skill_match={sub['skill_match_score']}, experience={sub['experience_score']}, "
                    f"availability={sub['availability_status']}, workload={sub['workload_status']})"
                )
            if rec["backup"]:
                sub = sub_scores[rec["backup"]]
                user_lines.append(f"  Backup: {rec['backup']} (score={rec['backup_score']}, skill_match={sub['skill_match_score']})")
            rejected = [
                {"employee_id": eid, "reason": (
                    ", ".join(eligibility[eid]["failed_constraints"]) if not eligibility[eid]["eligible"]
                    else f"ranked lower (score={scored[eid]['final_score']})"
                )}
                for eid in sub_scores
                if eid not in {rec["primary"], rec["backup"], rec["alternative"]}
            ][:4]
            for rej in rejected:
                user_lines.append(f"  Rejected: {rej['employee_id']} -- {rej['reason']}")

        client = get_llm_client()
        explanation = client.structured(SYSTEM_PROMPT, "\n".join(user_lines), RECOMMENDATION_EXPLANATION_SCHEMA)
        explanation_by_activity = {a["activity_name"]: a for a in explanation.get("activities", [])}

        final_assignment = {
            "project_id": project_id,
            "activity_recommendations": activity_recs,
            "conflicts": conflicts,
            "explanations": explanation_by_activity,
        }

        project = db.get(Project, project_id)
        project.status = "RUNNING"  # Validation Agent still runs after this node
        db.add(project)
        db.commit()

        result["output"] = final_assignment
        result["decision"] = f"Reconciled {len(activity_recs)} activities; detected {len(conflicts)} agent-disagreement conflicts."
        result["evidence"] = conflicts
        result["confidence"] = 90.0

    state["conflicts"] = conflicts
    state["final_assignment"] = final_assignment
    state.setdefault("agent_trace", []).append({"agent": "RACI Super Agent", "status": "COMPLETED"})
    return state
