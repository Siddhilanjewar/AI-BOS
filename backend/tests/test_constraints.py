from app.scoring.constraints import check_hard_constraints
from app.scoring.schemas import CandidateSubScores


def _base(**overrides) -> CandidateSubScores:
    defaults = dict(
        employee_id="E101",
        mandatory_skills_satisfied=True,
        availability_status="AVAILABLE",
        workload_status="NORMAL",
        utilization_percentage=50.0,
        employment_status="ACTIVE",
        joined_before_project_start=True,
    )
    defaults.update(overrides)
    return CandidateSubScores(**defaults)


def test_fully_eligible_candidate():
    result = check_hard_constraints(_base())
    assert result.eligible is True
    assert result.primary_eligible is True
    assert result.failed_constraints == []


def test_overloaded_employee_is_not_eligible():
    sub = _base(workload_status="OVERLOADED", utilization_percentage=95.0)
    result = check_hard_constraints(sub)
    assert result.eligible is False
    assert any("Workload" in f for f in result.failed_constraints)


def test_missing_mandatory_skill_is_not_eligible():
    sub = _base(mandatory_skills_satisfied=False)
    result = check_hard_constraints(sub)
    assert result.eligible is False


def test_fully_unavailable_is_not_eligible():
    sub = _base(availability_status="UNAVAILABLE")
    result = check_hard_constraints(sub)
    assert result.eligible is False


def test_partially_available_is_eligible_but_not_primary():
    sub = _base(availability_status="PARTIALLY_AVAILABLE")
    result = check_hard_constraints(sub)
    assert result.eligible is True
    assert result.primary_eligible is False
    assert result.primary_ineligible_reason is not None


def test_inactive_employment_status_is_not_eligible():
    sub = _base(employment_status="INACTIVE")
    result = check_hard_constraints(sub)
    assert result.eligible is False


def test_joined_after_project_start_is_not_eligible():
    sub = _base(joined_before_project_start=False)
    result = check_hard_constraints(sub)
    assert result.eligible is False


def test_workload_at_configured_threshold_boundary():
    sub = _base(utilization_percentage=90.0, workload_status="HIGH")
    result = check_hard_constraints(sub, max_utilization=90.0)
    assert result.eligible is True

    sub2 = _base(utilization_percentage=91.0, workload_status="HIGH")
    result2 = check_hard_constraints(sub2, max_utilization=90.0)
    assert result2.eligible is False
