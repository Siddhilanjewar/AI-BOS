"""Manager approval (Phase 13): wires up the `ManagerApproval` table -- modeled
since Phase 1 but only actually written to starting Phase 12 (reallocation
recommendations) -- as the real gate between PROPOSED and CONFIRMED, so a
manager's decision on a system-proposed change is a recorded, auditable
event rather than an ad-hoc direct field edit.

`decide_manager_approval()` is deliberately generic across every
`approval_type` (WBS_APPROVAL | ASSIGNMENT_APPROVAL | REALLOCATION_APPROVAL |
SCHEDULE_APPROVAL | DEADLINE_CHANGE | PRIORITY_CHANGE): the decision
recording (who decided, when, why) is identical regardless of type. Only
REALLOCATION_APPROVAL has an "apply the change" step wired up right now,
because it's the only approval_type any phase actually produces (Phase 12's
recommend_reallocations). The other types are recorded/decided correctly but
have no system effect to apply yet -- there's nothing to reuse or extract
until a phase actually produces one.

Applying an approved reallocation reuses REALLOCATION_APPROVAL's own
previous_value_json/new_value_json (already shaped as {"employee_id": ...}
by Phase 12) rather than re-deriving what changed. This is the first place
in the whole system allowed to mutate a CONFIRMED TaskAssignment -- every
earlier phase deliberately treats CONFIRMED assignments as untouchable
except through this explicit, audited decision path.

No LLM anywhere in this file.
"""
import datetime as dt

from sqlalchemy.orm import Session

from app.models.agent_run import AuditLog
from app.models.execution import ManagerApproval, ProjectTask, TaskAssignment

DECISION_VALUES = {"APPROVED", "REJECTED", "MODIFIED"}


def _apply_reallocation(db: Session, approval: ManagerApproval, target_employee_id: str) -> dict:
    if not approval.task_assignment_id:
        raise ValueError(f"ManagerApproval {approval.id} has no task_assignment_id to reallocate")
    assignment = db.get(TaskAssignment, approval.task_assignment_id)
    if not assignment:
        raise ValueError(f"TaskAssignment {approval.task_assignment_id} not found")

    old_employee_id = assignment.employee_id
    if old_employee_id == target_employee_id:
        return {"applied": False, "reason": "target employee is already the current assignee"}

    task = db.get(ProjectTask, assignment.task_id)

    # Retire the old primary -- never deleted, just superseded, so the
    # decision trail stays intact.
    assignment.is_primary = False
    assignment.status = "REJECTED"
    db.add(assignment)

    # Reuse an existing backup/alternative row for the target employee if
    # one is already on this task (promote it) rather than creating a
    # duplicate TaskAssignment for the same (task, employee) pair.
    new_assignment = (
        db.query(TaskAssignment)
        .filter(TaskAssignment.task_id == assignment.task_id, TaskAssignment.employee_id == target_employee_id)
        .first()
    )
    if new_assignment:
        new_assignment.is_primary = True
        new_assignment.is_backup = False
        new_assignment.is_alternative = False
        new_assignment.status = "CONFIRMED"
    else:
        new_assignment = TaskAssignment(
            task_id=assignment.task_id, employee_id=target_employee_id,
            is_primary=True, status="CONFIRMED",
            reason=f"Reallocated from {old_employee_id} via manager approval #{approval.id}.",
        )
    db.add(new_assignment)
    db.flush()

    db.add(AuditLog(
        project_id=approval.project_id, agent_name="ManagerApproval",
        decision=f"Reallocated task '{task.task_code if task else assignment.task_id}' primary "
                 f"from {old_employee_id} to {target_employee_id}.",
        evidence_json=[{
            "approval_id": approval.id, "old_employee_id": old_employee_id, "new_employee_id": target_employee_id,
        }],
        validation="PASS",
        reason=approval.decision_reason or "Manager-approved reallocation.",
    ))

    return {
        "applied": True, "old_employee_id": old_employee_id, "new_employee_id": target_employee_id,
        "new_assignment_id": new_assignment.id,
    }


def decide_manager_approval(
    db: Session, approval_id: int, *,
    decision: str, decided_by: str, decision_reason: str = "", modified_changes: dict | None = None,
) -> dict:
    """Records a manager's decision on a PROPOSED ManagerApproval row and --
    for REJECTED -- stops there (terminal, nothing applied); for APPROVED or
    MODIFIED, applies the change (currently only implemented for
    REALLOCATION_APPROVAL) and moves the row to CONFIRMED, mirroring the
    PROPOSED -> CONFIRMED lifecycle TaskAssignment itself already uses.
    A MODIFIED decision may override the proposed target via
    `modified_changes={"employee_id": ...}`; the approval's own
    new_value_json is updated to reflect what was actually applied, so a
    manager's override is visible without losing the original
    proposed_changes_json as history."""
    if decision not in DECISION_VALUES:
        raise ValueError(f"decision must be one of {sorted(DECISION_VALUES)}")

    approval = db.get(ManagerApproval, approval_id)
    if not approval:
        raise ValueError(f"ManagerApproval {approval_id} not found")
    if approval.status != "PROPOSED":
        raise ValueError(f"ManagerApproval {approval_id} has already been decided (status={approval.status})")

    approval.decided_by = decided_by
    approval.decision_reason = decision_reason
    approval.decided_at = dt.datetime.now(dt.timezone.utc)

    applied = None
    if decision == "REJECTED":
        approval.status = "REJECTED"
    else:
        if approval.approval_type == "REALLOCATION_APPROVAL":
            target_employee_id = (
                (modified_changes or {}).get("employee_id") if decision == "MODIFIED" and modified_changes
                else (approval.new_value_json or {}).get("employee_id")
            )
            if not target_employee_id:
                raise ValueError("REALLOCATION_APPROVAL requires an employee_id to apply (proposed or modified)")
            applied = _apply_reallocation(db, approval, target_employee_id)
            if decision == "MODIFIED":
                approval.new_value_json = {"employee_id": target_employee_id}
        approval.status = "CONFIRMED"

    db.add(approval)
    db.commit()
    db.refresh(approval)

    return {
        "approval_id": approval.id,
        "status": approval.status,
        "approval_type": approval.approval_type,
        "applied": applied,
    }
