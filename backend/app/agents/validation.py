"""11. Validation Agent -- independently re-verifies every Primary/Backup
assignment against DB-derived facts and retrieved RAG evidence (never the
upstream agents' bare claims). The PASS/FAIL/INSUFFICIENT_EVIDENCE/CONFLICT
verdict is always the Python-derived checklist result; the LLM only phrases
the natural-language reason so it can never invent a verdict the facts don't
support."""
from app.agents.llm import get_llm_client
from app.agents.schemas import VALIDATION_SCHEMA
from app.agents.state import PipelineState
from app.agents.tracing import trace_agent
from app.models.agent_run import AuditLog, ValidationResult
from app.models.project import Project
from app.rag.retriever import retrieve_employee_history_evidence, retrieve_skill_evidence

SYSTEM_PROMPT = (
    "You are the Validation Agent. You are given a checklist of facts that have ALREADY been "
    "independently verified against the database and retrieved evidence, plus the final verdict "
    "that was computed from them. Write a one-to-two sentence reason consistent with the verdict "
    "and the checklist facts given. Do not contradict the verdict and do not invent facts."
)


def _checklist(sub: dict, elig: dict, evidence_count: int, require_full_availability: bool) -> dict:
    return {
        "required_skills_satisfied": sub["mandatory_skills_satisfied"],
        "experience_satisfied": sub["experience_score"] >= 40,
        "relevant_project_experience": sub["relevant_project_count"] > 0,
        "available": (sub["availability_status"] == "AVAILABLE") if require_full_availability else (sub["availability_status"] != "UNAVAILABLE"),
        "workload_acceptable": sub["workload_status"] != "OVERLOADED",
        "role_appropriate": sub["role_fit_score"] >= 50,
        "raci_assignment_appropriate": elig["eligible"],
        "evidence_sufficient": evidence_count > 0,
    }


def _verdict(checks: dict) -> str:
    hard_fail = not (
        checks["required_skills_satisfied"] and checks["available"]
        and checks["workload_acceptable"] and checks["raci_assignment_appropriate"]
    )
    if hard_fail:
        return "FAIL"
    if not checks["evidence_sufficient"]:
        return "INSUFFICIENT_EVIDENCE"
    if not checks["experience_satisfied"] and not checks["relevant_project_experience"]:
        return "CONFLICT"
    return "PASS"


def run(state: PipelineState) -> PipelineState:
    db = state["db"]
    project_id = state["project_id"]
    activity_recs = state["activity_recommendations"]
    sub_scores = state["sub_scores"]
    eligibility = state["eligibility"]

    with trace_agent(db, project_id, "Validation Agent", {"activities": len(activity_recs)}) as result:
        targets = []  # (activity_id, activity_name, employee_id, role_label, is_primary_row)
        for rec in activity_recs:
            if rec["primary"]:
                targets.append((rec["activity_id"], rec["activity_name"], rec["primary"], "PRIMARY", True))
            if rec["backup"]:
                targets.append((rec["activity_id"], rec["activity_name"], rec["backup"], "BACKUP", False))

        prepared = []
        for act_id, act_name, eid, role_label, is_primary_row in targets:
            sub = sub_scores[eid]
            elig = eligibility[eid]
            skill_hits = retrieve_skill_evidence(eid, k=1)
            hist_hits = retrieve_employee_history_evidence(eid, act_name, k=2)
            evidence_count = len(skill_hits) + len(hist_hits)
            checks = _checklist(sub, elig, evidence_count, require_full_availability=is_primary_row)
            verdict = _verdict(checks)
            missing = [k for k, v in checks.items() if not v]
            confidence = round(100.0 * sum(checks.values()) / len(checks), 1)
            prepared.append({
                "activity_id": act_id, "activity_name": act_name, "employee_id": eid, "role_label": role_label,
                "checks": checks, "verdict": verdict, "missing": missing, "confidence": confidence,
                "evidence_count": evidence_count,
            })

        client = get_llm_client()
        user_lines = []
        for p in prepared:
            user_lines.append(
                f"\nActivity '{p['activity_name']}', {p['role_label']} candidate {p['employee_id']}: "
                f"verdict={p['verdict']}, checklist={p['checks']}, evidence_items_found={p['evidence_count']}"
            )
        llm_resp = client.structured(SYSTEM_PROMPT, "\n".join(user_lines), VALIDATION_SCHEMA) if prepared else {"results": []}
        reasons = {(r["employee_id"], r["activity_name"]): r.get("reason", "") for r in llm_resp.get("results", [])}

        validation_results = []
        for p in prepared:
            reason = reasons.get((p["employee_id"], p["activity_name"]), "") or (
                f"Verdict {p['verdict']} based on {sum(p['checks'].values())}/{len(p['checks'])} checklist items passing."
            )
            vr = ValidationResult(
                project_id=project_id, employee_id=p["employee_id"], activity_id=p["activity_id"],
                validation=p["verdict"], confidence=p["confidence"],
                evidence_json=[{"check": k, "passed": v} for k, v in p["checks"].items()],
                missing_requirements_json=p["missing"], reason=reason,
            )
            db.add(vr)
            db.add(AuditLog(
                project_id=project_id, employee_id=p["employee_id"], agent_name="Validation Agent",
                decision=f"{p['role_label']} candidate for '{p['activity_name']}'",
                score=sub_scores[p["employee_id"]]["skill_match_score"],
                evidence_json=[{"check": k, "passed": v} for k, v in p["checks"].items()],
                validation=p["verdict"], confidence=p["confidence"], reason=reason,
            ))
            validation_results.append({
                "activity_id": p["activity_id"], "activity_name": p["activity_name"], "employee_id": p["employee_id"],
                "role_label": p["role_label"], "validation": p["verdict"], "confidence": p["confidence"],
                "missing_requirements": p["missing"], "reason": reason,
            })

        project = db.get(Project, project_id)
        project.status = "COMPLETED"
        db.add(project)
        db.commit()

        pass_count = sum(1 for v in validation_results if v["validation"] == "PASS")
        result["output"] = validation_results
        result["decision"] = f"{pass_count} of {len(validation_results)} primary/backup assignments PASSED validation."
        result["evidence"] = [{"employee_id": v["employee_id"], "activity": v["activity_name"], "validation": v["validation"]} for v in validation_results]
        result["confidence"] = round(sum(v["confidence"] for v in validation_results) / max(len(validation_results), 1), 1)

    state["validation_results"] = validation_results
    state.setdefault("agent_trace", []).append({"agent": "Validation Agent", "status": "COMPLETED"})
    return state
