import { useState } from "react";
import { apiClient } from "../api/client";
import { useProjectData } from "../hooks/useProjectData";
import { Loading, ErrorState, SectionCard, ProjectRequiredNotice, StatusBadge, SelectInput, TextInput, SecondaryButton } from "../components/ui";
import type { ManagerApprovalRow } from "../api/types";

const STATUSES = ["", "PROPOSED", "APPROVED", "REJECTED", "MODIFIED", "CONFIRMED"];

export default function ManagerApprovalsPage() {
  const [statusFilter, setStatusFilter] = useState("");
  const { data, loading, error, selectedProjectId, refetch } = useProjectData<ManagerApprovalRow[]>(
    (id) => `/api/projects/${id}/approvals${statusFilter ? `?status=${statusFilter}` : ""}`
  );
  const [modifyingId, setModifyingId] = useState<number | null>(null);
  const [overrideEmployeeId, setOverrideEmployeeId] = useState("");
  const [actionError, setActionError] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<number | null>(null);

  if (selectedProjectId === null) return <ProjectRequiredNotice />;
  if (loading) return <Loading label="Loading manager approvals..." />;
  if (error) return <ErrorState message={error} />;

  async function decide(id: number, decision: "APPROVED" | "REJECTED" | "MODIFIED", modifiedEmployeeId?: string) {
    setBusyId(id);
    setActionError(null);
    try {
      await apiClient.post(`/api/manager-approvals/${id}/decide`, {
        decision,
        decision_reason: decision === "MODIFIED" ? "Manager override via UI" : "",
        modified_changes: modifiedEmployeeId ? { employee_id: modifiedEmployeeId } : null,
      });
      setModifyingId(null);
      setOverrideEmployeeId("");
      await refetch();
    } catch (e: any) {
      setActionError(e?.response?.data?.detail ?? "Failed to record decision.");
    } finally {
      setBusyId(null);
    }
  }

  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="text-xl font-semibold">Manager Approvals</h1>
        <p className="text-sm text-[var(--color-text-muted)]">
          System-proposed changes awaiting a decision. Approving a reallocation swaps the CONFIRMED primary
          assignee; other approval types just record the decision (no producer yet besides reallocation).
        </p>
      </div>

      {actionError && <ErrorState message={actionError} />}

      <SectionCard
        title="Approvals"
        actions={
          <SelectInput value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
            {STATUSES.map((s) => <option key={s} value={s}>{s || "All statuses"}</option>)}
          </SelectInput>
        }
      >
        <table className="data-table">
          <thead><tr><th>Type</th><th>Summary</th><th>Status</th><th>Proposed By</th><th>Created</th><th></th></tr></thead>
          <tbody>
            {(data ?? []).map((a) => (
              <tr key={a.id}>
                <td>{a.approval_type}</td>
                <td className="max-w-sm text-xs">
                  {a.approval_type === "REALLOCATION_APPROVAL" && a.proposed_changes_json
                    ? `${a.proposed_changes_json.current_employee_id} → ${a.proposed_changes_json.recommended_employee_id} on ${a.proposed_changes_json.task_code} — ${a.proposed_changes_json.reason ?? ""}`
                    : JSON.stringify(a.proposed_changes_json)}
                </td>
                <td><StatusBadge status={a.status} /></td>
                <td className="text-xs text-[var(--color-text-muted)]">{a.proposed_by}</td>
                <td className="text-xs text-[var(--color-text-muted)]">{new Date(a.created_at).toLocaleString()}</td>
                <td className="whitespace-nowrap text-right">
                  {a.status === "PROPOSED" && modifyingId !== a.id && (
                    <>
                      <SecondaryButton disabled={busyId === a.id} onClick={() => decide(a.id, "APPROVED")}>Approve</SecondaryButton>{" "}
                      <SecondaryButton disabled={busyId === a.id} onClick={() => decide(a.id, "REJECTED")}>Reject</SecondaryButton>{" "}
                      <SecondaryButton disabled={busyId === a.id} onClick={() => setModifyingId(a.id)}>Modify</SecondaryButton>
                    </>
                  )}
                  {a.status === "PROPOSED" && modifyingId === a.id && (
                    <div className="flex items-center justify-end gap-1">
                      <TextInput
                        className="w-28 text-xs"
                        placeholder="employee id"
                        value={overrideEmployeeId}
                        onChange={(e) => setOverrideEmployeeId(e.target.value)}
                      />
                      <SecondaryButton disabled={!overrideEmployeeId.trim() || busyId === a.id} onClick={() => decide(a.id, "MODIFIED", overrideEmployeeId.trim())}>
                        Save
                      </SecondaryButton>
                      <SecondaryButton onClick={() => { setModifyingId(null); setOverrideEmployeeId(""); }}>Cancel</SecondaryButton>
                    </div>
                  )}
                  {a.status !== "PROPOSED" && a.decided_by && (
                    <span className="text-xs text-[var(--color-text-muted)]">by {a.decided_by}</span>
                  )}
                </td>
              </tr>
            ))}
            {(!data || data.length === 0) && (
              <tr><td colSpan={6} className="text-center text-[var(--color-text-muted)]">No approvals yet.</td></tr>
            )}
          </tbody>
        </table>
      </SectionCard>
    </div>
  );
}
