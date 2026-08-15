"""Deterministic role-fit and certification scoring -- extracted from
app/agents/hard_constraints.py (Phase 7, "Hard Constraint Filter") so it can
be reused by both the existing 11-agent pipeline (against ProjectActivity)
and the Phase 8 resource optimizer (against ProjectTask) without duplicating
the same arithmetic in two places. Pure Python, no LLM, no DB writes."""
from app.agents.matching_utils import match_skills
from app.models.employee import Employee


def compute_role_fit_score(employee_role: str, required_roles: list[str]) -> float:
    if not required_roles:
        return 50.0
    m = match_skills([employee_role], required_roles)
    # match_skills is directional (required -> employee); run the reverse direction here
    # since we want "does any required role match this employee's role".
    m2 = match_skills(required_roles, [employee_role])
    return max(m["match_pct"], m2["match_pct"])


def compute_certification_score(employee: Employee, required_skills: list[str], technologies: list[str]) -> float:
    cert_names = [c.name for c in employee.certifications]
    if not cert_names:
        return 0.0
    target = list(dict.fromkeys(required_skills + technologies))
    if not target:
        return 0.0
    m = match_skills(target, cert_names)
    relevant_count = len(m["exact_matches"]) + len(m["semantic_matches"])
    return float(min(100, relevant_count * 40))
