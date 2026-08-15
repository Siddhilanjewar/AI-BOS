import datetime as dt

from app.models.employee import Employee, EmployeeSkill
from app.scoring.skill_scoring import compute_skill_match_score


def _employee_with_skills(skills: list[EmployeeSkill]) -> Employee:
    e = Employee(id="ZSK1", name="Test", role="Dev", department="Eng", join_date=dt.date(2020, 1, 1))
    e.skills = skills
    return e


def test_no_required_skills_scores_100():
    score, _ = compute_skill_match_score([], _employee_with_skills([]))
    assert score == 100.0


def test_missing_skill_scores_zero():
    score, breakdown = compute_skill_match_score(["Python"], _employee_with_skills([]))
    assert score == 0.0
    assert breakdown["missing_skills"] == ["Python"]


def test_recent_expert_beats_stale_beginner():
    today = dt.date.today()
    strong = EmployeeSkill(skill_name="Python", proficiency="EXPERT", years_experience=6.0,
                            last_used_date=today - dt.timedelta(days=30), project_count=5)
    weak = EmployeeSkill(skill_name="Python", proficiency="BEGINNER", years_experience=0.5,
                          last_used_date=today - dt.timedelta(days=1500), project_count=0)

    strong_score, _ = compute_skill_match_score(["Python"], _employee_with_skills([strong]))
    weak_score, _ = compute_skill_match_score(["Python"], _employee_with_skills([weak]))

    assert strong_score == 100.0  # every sub-component maxed out
    assert weak_score < 40.0
    assert strong_score > weak_score


def test_unknown_recency_is_neutral_not_penalized_to_zero():
    no_date = EmployeeSkill(skill_name="Python", proficiency="EXPERT", years_experience=6.0, last_used_date=None, project_count=5)
    recent = EmployeeSkill(skill_name="Python", proficiency="EXPERT", years_experience=6.0,
                            last_used_date=dt.date.today(), project_count=5)

    unknown_score, _ = compute_skill_match_score(["Python"], _employee_with_skills([no_date]))
    recent_score, _ = compute_skill_match_score(["Python"], _employee_with_skills([recent]))

    assert 0 < unknown_score < recent_score


def test_does_not_treat_skill_existence_alone_as_full_credit():
    # has the skill at all, but low proficiency/experience/recency/projects
    barely = EmployeeSkill(skill_name="Python", proficiency="BEGINNER", years_experience=0.1,
                            last_used_date=dt.date.today() - dt.timedelta(days=2000), project_count=0)
    score, _ = compute_skill_match_score(["Python"], _employee_with_skills([barely]))
    assert score < 30.0
