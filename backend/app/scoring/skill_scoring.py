"""Recency- and proficiency-aware skill match scoring (Phase 8). Extends the
existing exact+semantic skill matcher (app/agents/matching_utils.py) --
which only answers "was this required skill matched at all" -- with a
per-matched-skill quality score combining proficiency, years of experience,
recency (last_used_date), and relevant project count. "Do not treat skill
existence as enough" (spec).

Unmatched required skills contribute 0; the final score is the average
quality across all required skills, so both missing skills AND
low-quality/stale matches pull the score down -- not just presence/absence
like the plain match_pct the old employee-recommendation flow used.
"""
import datetime as dt

from app.agents.matching_utils import match_skills
from app.core.config import get_settings
from app.models.employee import Employee, EmployeeSkill

settings = get_settings()

_PROFICIENCY_SCORE = {
    "BEGINNER": 25.0,
    "INTERMEDIATE": 50.0,
    "ADVANCED": 75.0,
    "EXPERT": 100.0,
}

# Combination weights for a single matched skill's quality score (module-level
# constant, same convention as app/scoring/engine.py::WEIGHTS -- an internal
# scoring-formula detail, not a business-policy value like the recency
# thresholds themselves, which ARE in Settings per "make values configurable").
_SKILL_QUALITY_WEIGHTS = {
    "proficiency": 0.40,
    "recency": 0.30,
    "years": 0.15,
    "project_count": 0.15,
}
assert round(sum(_SKILL_QUALITY_WEIGHTS.values()), 4) == 1.0


def _recency_score(last_used_date: dt.date | None, today: dt.date | None = None) -> float:
    if last_used_date is None:
        return settings.SKILL_RECENCY_UNKNOWN_SCORE
    today = today or dt.date.today()
    age_days = max((today - last_used_date).days, 0)
    if age_days <= 365:
        return settings.SKILL_RECENCY_SCORE_WITHIN_1_YEAR
    if age_days <= 730:
        return settings.SKILL_RECENCY_SCORE_1_TO_2_YEARS
    if age_days <= 1095:
        return settings.SKILL_RECENCY_SCORE_2_TO_3_YEARS
    return settings.SKILL_RECENCY_SCORE_BEYOND_3_YEARS


def _years_score(years_experience: float) -> float:
    return min(max(years_experience, 0.0) / 5.0, 1.0) * 100


def _project_count_score(project_count: int) -> float:
    threshold = max(settings.SKILL_PROJECT_COUNT_FULL_SCORE_THRESHOLD, 1)
    return min(max(project_count, 0) / threshold, 1.0) * 100


def _skill_quality_score(skill: EmployeeSkill) -> float:
    proficiency = _PROFICIENCY_SCORE.get(skill.proficiency, _PROFICIENCY_SCORE["INTERMEDIATE"])
    recency = _recency_score(skill.last_used_date)
    years = _years_score(skill.years_experience)
    project_count = _project_count_score(skill.project_count)
    return round(
        proficiency * _SKILL_QUALITY_WEIGHTS["proficiency"]
        + recency * _SKILL_QUALITY_WEIGHTS["recency"]
        + years * _SKILL_QUALITY_WEIGHTS["years"]
        + project_count * _SKILL_QUALITY_WEIGHTS["project_count"],
        2,
    )


def compute_skill_match_score(required_skills: list[str], employee: Employee) -> tuple[float, dict]:
    """Returns (score 0-100, breakdown) for how well `employee`'s skills
    satisfy `required_skills`. Unlike match_skills()'s plain match_pct, a
    matched-but-low-quality skill (stale, low proficiency, little experience)
    does not score as well as a strong, recent, well-proven one."""
    required_skills = [s for s in required_skills if s and s.strip()]
    if not required_skills:
        return 100.0, {"per_skill": [], "missing_skills": []}

    employee_skills_by_name = {s.skill_name.strip().lower(): s for s in employee.skills}
    employee_skill_names = [s.skill_name for s in employee.skills]

    m = match_skills(required_skills, employee_skill_names)

    matched_quality: dict[str, EmployeeSkill] = {}
    for req in m["exact_matches"]:
        skill_row = employee_skills_by_name.get(req.strip().lower())
        if skill_row:
            matched_quality[req] = skill_row
    for sm in m["semantic_matches"]:
        skill_row = employee_skills_by_name.get(sm["employee_skill"].strip().lower())
        if skill_row:
            matched_quality[sm["required_skill"]] = skill_row

    per_skill = []
    total = 0.0
    for req in required_skills:
        skill_row = matched_quality.get(req)
        if skill_row is None:
            per_skill.append({"required_skill": req, "matched": False, "quality_score": 0.0})
            continue
        quality = _skill_quality_score(skill_row)
        total += quality
        per_skill.append({
            "required_skill": req, "matched": True, "employee_skill": skill_row.skill_name,
            "proficiency": skill_row.proficiency, "years_experience": skill_row.years_experience,
            "last_used_date": skill_row.last_used_date.isoformat() if skill_row.last_used_date else None,
            "project_count": skill_row.project_count, "quality_score": quality,
        })

    score = round(total / len(required_skills), 2)
    return score, {"per_skill": per_skill, "missing_skills": m["missing_skills"]}
