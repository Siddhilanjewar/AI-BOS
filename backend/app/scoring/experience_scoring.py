"""Deterministic experience scoring -- extracted from app/agents/experience.py
(Phase 3) so it can be reused by both the existing 11-agent pipeline (against
ProjectActivity) and the Phase 8 resource optimizer (against ProjectTask)
without duplicating the same arithmetic in two places. Pure Python, no LLM,
no DB writes -- the LLM only ever writes the qualitative "reason" text on top
of this, and does so in the caller (app/agents/experience.py)."""
from app.agents.matching_utils import match_skills
from app.models.employee import Employee


def compute_experience_score(employee: Employee, technologies: list[str], matched_skills: list[str]) -> dict:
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
