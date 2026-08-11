import { useEffect, useState } from "react";
import { apiClient } from "../api/client";
import { useProjects } from "../store/project";
import { Loading, ErrorState, SectionCard, StatusBadge } from "../components/ui";
import type { AuditLogRow } from "../api/types";
import { AGENT_PIPELINE_ORDER } from "../api/types";

export default function AuditHistoryPage() {
  const { projects, selectedProjectId } = useProjects();
  const [scopeToProject, setScopeToProject] = useState(true);
  const [agentName, setAgentName] = useState("");
  const [rows, setRows] = useState<AuditLogRow[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const params: Record<string, string | number> = {};
    if (scopeToProject && selectedProjectId !== null) params.project_id = selectedProjectId;
    if (agentName) params.agent_name = agentName;
    apiClient
      .get<AuditLogRow[]>("/api/audit", { params })
      .then((res) => setRows(res.data))
      .catch(() => setError("Failed to load audit history."));
  }, [scopeToProject, selectedProjectId, agentName]);

  if (error) return <ErrorState message={error} />;

  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="text-xl font-semibold">Audit History</h1>
        <p className="text-sm text-[var(--color-text-muted)]">
          Complete recommendation history: every agent decision, score, evidence, validation and confidence, timestamped.
        </p>
      </div>

      <SectionCard title="Filters">
        <div className="flex flex-wrap items-center gap-4 text-sm">
          <label className="flex items-center gap-2">
            <input type="checkbox" checked={scopeToProject} onChange={(e) => setScopeToProject(e.target.checked)} />
            Scope to selected project ({projects.find((p) => p.id === selectedProjectId)?.name ?? "none"})
          </label>
          <select
            className="rounded-lg border border-[var(--color-border)] px-2 py-1.5"
            value={agentName}
            onChange={(e) => setAgentName(e.target.value)}
          >
            <option value="">All agents</option>
            {AGENT_PIPELINE_ORDER.map((a) => (
              <option key={a} value={a}>{a}</option>
            ))}
          </select>
        </div>
      </SectionCard>

      {!rows && <Loading label="Loading audit history..." />}

      {rows && (
        <SectionCard title={`${rows.length} records`}>
          <table className="data-table">
            <thead>
              <tr>
                <th>Timestamp</th>
                <th>Project</th>
                <th>Employee</th>
                <th>Agent</th>
                <th>Decision</th>
                <th>Score</th>
                <th>Validation</th>
                <th>Confidence</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.id}>
                  <td className="whitespace-nowrap text-xs">{new Date(r.timestamp).toLocaleString()}</td>
                  <td>{r.project_name}</td>
                  <td>{r.employee_id ? `${r.employee_name} (${r.employee_id})` : "—"}</td>
                  <td className="text-xs">{r.agent_name}</td>
                  <td className="text-xs">{r.decision}</td>
                  <td>{r.score ?? "—"}</td>
                  <td>{r.validation ? <StatusBadge status={r.validation} /> : "—"}</td>
                  <td>{r.confidence ?? "—"}</td>
                </tr>
              ))}
              {rows.length === 0 && (
                <tr><td colSpan={8} className="text-center text-[var(--color-text-muted)]">No audit records yet.</td></tr>
              )}
            </tbody>
          </table>
        </SectionCard>
      )}
    </div>
  );
}
