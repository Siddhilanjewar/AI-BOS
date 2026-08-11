"""Hard-constraint eligibility gate.

Failing any hard constraint means NOT_ELIGIBLE. No AI agent is allowed to
override this -- the RACI Super Agent and Recommendation Agent must only ever
rank employees that pass this gate.
"""
from app.core.config import get_settings
from app.scoring.schemas import CandidateSubScores, EligibilityResult

settings = get_settings()


def check_hard_constraints(sub: CandidateSubScores, max_utilization: float | None = None) -> EligibilityResult:
    max_util = max_utilization if max_utilization is not None else settings.WORKLOAD_MAX_UTILIZATION
    failed: list[str] = []

    if sub.employment_status != "ACTIVE":
        failed.append(f"Employment status is {sub.employment_status}, not ACTIVE")

    if not sub.mandatory_skills_satisfied:
        failed.append("One or more mandatory project skills are not satisfied")

    if sub.availability_status == "UNAVAILABLE":
        failed.append("Employee is unavailable for the entire project period")

    if sub.workload_status == "OVERLOADED" or sub.utilization_percentage > max_util:
        failed.append(
            f"Workload utilization {sub.utilization_percentage:.0f}% exceeds configured maximum {max_util:.0f}%"
        )

    if not sub.joined_before_project_start:
        failed.append("Employee join date is after the project start date")

    eligible = len(failed) == 0

    # Primary assignment additionally requires FULL availability during the
    # project window -- partially available employees may still be eligible
    # for backup/consulted/informed roles.
    primary_eligible = eligible and sub.availability_status == "AVAILABLE"
    primary_ineligible_reason = None
    if eligible and sub.availability_status == "PARTIALLY_AVAILABLE":
        primary_ineligible_reason = "Employee is only partially available during the project period"

    return EligibilityResult(
        employee_id=sub.employee_id,
        eligible=eligible,
        primary_eligible=primary_eligible,
        failed_constraints=failed,
        primary_ineligible_reason=primary_ineligible_reason,
    )
