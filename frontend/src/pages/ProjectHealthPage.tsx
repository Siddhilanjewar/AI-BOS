import { useState } from "react";
import { apiClient } from "../api/client";
import { useProjectData } from "../hooks/useProjectData";
import { Loading, ErrorState, SectionCard, ProjectRequiredNotice, StatCard, StatusBadge, SelectInput, PrimaryButton } from "../components/ui";
import type { ProjectHealth, ProjectRiskRow } from "../api/types";

const RISK_STATUSES = ["", "OPEN", "ACKNOWLEDGED", "MITIGATED", "RESOLVED"];

export default function ProjectHealthPage() {
  const { data: health, loading: hLoading, error: hError, selectedProjectId, refetch: refetchHealth } =
    useProjectData<ProjectHealth>((id) => `/api/projects/${id}/health`);

  const [statusFilter, setStatusFilter] = useState("");
  const { data: risks, loading: rLoading, error: rError, refetch: refetchRisks } = useProjectData<ProjectRiskRow[]>(
    (id) => `/api/projects/${id}/risks${statusFilter ? `?status=${statusFilter}` : ""}`
  );

  const [detecting, setDetecting] = useState(false);
  const [detectError, setDetectError] = useState<string | null>(null);

  if (selectedProjectId === null) return <ProjectRequiredNotice />;
  if (hLoading) return <Loading label="Loading project health..." />;
  if (hError) return <ErrorState message={hError} />;

  async function detectRisks() {
    setDetecting(true);
    setDetectError(null);
    try {
      await apiClient.post(`/api/projects/${selectedProjectId}/risks/detect`);
      await Promise.all([refetchHealth(), refetchRisks()]);
    } catch (e: any) {
      setDetectError(e?.response?.data?.detail ?? "Risk detection failed.");
    } finally {
      setDetecting(false);
    }
  }

  return (
    <div className="flex flex-col gap-6">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-xl font-semibold">Project Health & Risks</h1>
          <p className="text-sm text-[var(--color-text-muted)]">
            Deterministic health rollup and the 8 risk-detection rules (deadline, dependency, resource, skill gap,
            workload, critical path, blocked task).
          </p>
        </div>
        <PrimaryButton disabled={detecting} onClick={detectRisks}>{detecting ? "Detecting..." : "Detect Risks"}</PrimaryButton>
      </div>

      {detectError && <ErrorState message={detectError} />}

      {health && (
        <>
          <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
            <StatCard label="Health" value={<StatusBadge status={health.status} />} />
            <StatCard label="Total Tasks" value={health.task_counts.total_tasks} />
            <StatCard label="Completed" value={health.task_counts.completed} tone="success" />
            <StatCard
              label="Critical / Blocked"
              value={`${health.task_counts.critical} / ${health.task_counts.blocked}`}
              tone={health.task_counts.blocked > 0 ? "danger" : "default"}
            />
          </div>

          <SectionCard title="Open Risk Counts by Severity">
            <div className="flex gap-4">
              {Object.entries(health.open_risk_counts).map(([sev, count]) => (
                <div key={sev} className="flex items-center gap-2 text-sm">
                  <StatusBadge status={sev} /> <span className="font-medium">{count}</span>
                </div>
              ))}
            </div>
          </SectionCard>
        </>
      )}

      <SectionCard
        title="Risks"
        actions={
          <SelectInput value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
            {RISK_STATUSES.map((s) => <option key={s} value={s}>{s || "All statuses"}</option>)}
          </SelectInput>
        }
      >
        {rLoading && <Loading label="Loading risks..." />}
        {rError && <ErrorState message={rError} />}
        <table className="data-table">
          <thead><tr><th>Type</th><th>Severity</th><th>Reason</th><th>Recommended Action</th><th>Status</th></tr></thead>
          <tbody>
            {(risks ?? []).map((r) => (
              <tr key={r.id}>
                <td>{r.risk_type}</td>
                <td><StatusBadge status={r.severity} /></td>
                <td className="max-w-xs">{r.reason}</td>
                <td className="max-w-xs text-xs text-[var(--color-text-muted)]">{r.recommended_action}</td>
                <td><StatusBadge status={r.status} /></td>
              </tr>
            ))}
            {(!risks || risks.length === 0) && (
              <tr><td colSpan={5} className="text-center text-[var(--color-text-muted)]">No risks found — run Detect Risks.</td></tr>
            )}
          </tbody>
        </table>
      </SectionCard>
    </div>
  );
}
