"""Plain dataclasses shared by the scoring, constraints and tie-breaking engines.

These are pure-Python data containers (not Pydantic/ORM) so the deterministic
scoring engine has zero framework dependencies and is trivially unit-testable.
"""
from dataclasses import dataclass, field


@dataclass
class CandidateSubScores:
    """0-100 sub-scores produced by the upstream AI agents for one employee
    against one project activity. These are the *inputs* to the deterministic
    scoring engine -- the engine itself never talks to an LLM."""

    employee_id: str
    skill_match_score: float = 0.0          # Skill Matching Agent
    experience_score: float = 0.0           # Experience Agent
    role_fit_score: float = 0.0             # derived: employee.role vs activity required role
    relevant_project_score: float = 0.0     # Experience Agent (relevant project history component)
    certification_score: float = 0.0        # derived from EmployeeCertification vs required skills/tech
    performance_score: float = 0.0          # Performance Agent
    availability_percentage: float = 100.0  # Availability Agent

    # Hard-constraint / tie-break supporting facts
    mandatory_skills_satisfied: bool = False
    mandatory_skill_match_pct: float = 0.0
    availability_status: str = "AVAILABLE"   # AVAILABLE | PARTIALLY_AVAILABLE | UNAVAILABLE
    workload_status: str = "NORMAL"          # NORMAL | HIGH | OVERLOADED
    utilization_percentage: float = 0.0
    current_project_count: int = 0
    relevant_project_count: int = 0
    employment_status: str = "ACTIVE"
    joined_before_project_start: bool = True


@dataclass
class EligibilityResult:
    employee_id: str
    eligible: bool
    primary_eligible: bool
    failed_constraints: list[str] = field(default_factory=list)
    primary_ineligible_reason: str | None = None


@dataclass
class ScoredCandidate:
    employee_id: str
    final_score: float
    breakdown: dict = field(default_factory=dict)
    eligible: bool = True
    primary_eligible: bool = True
    failed_constraints: list[str] = field(default_factory=list)
