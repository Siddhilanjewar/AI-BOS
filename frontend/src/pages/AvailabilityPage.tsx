import { useProjectData } from "../hooks/useProjectData";
import { Loading, ErrorState, SectionCard, ProjectRequiredNotice, StatusBadge } from "../components/ui";
import type { AgentRun } from "../api/types";

interface AvailabilityEntry {
  employee_id: string;
  availability_status: string;
  availability_percentage: number;
  conflicts: { type: string; reason: string; date_from: string; date_to: string; overlap_days: number }[];
  joined_before_project_start: boolean;
}

export default function AvailabilityPage() {
  const { data, loading, error, selectedProjectId } = useProjectData<AgentRun>(
    (id) => `/api/projects/${id}/agent-output/${encodeURIComponent("Availability Agent")}`
  );

  if (selectedProjectId === null) return <ProjectRequiredNotice />;
  if (loading) return <Loading label="Loading availability..." />;
  if (error) return <ErrorState message={error} />;
  if (!data) return <ErrorState message="Availability Agent has not run for this project yet." />;

  const results = (data.output_json ?? {}) as Record<string, AvailabilityEntry>;
  const rows = Object.values(results).sort((a, b) => a.employee_id.localeCompare(b.employee_id));

  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="text-xl font-semibold">Availability</h1>
        <p className="text-sm text-[var(--color-text-muted)]">{data.decision}</p>
      </div>

      <SectionCard title="Availability by Employee" description="Computed from date-overlap arithmetic against the project timeline and each employee's holidays/leave.">
        <table className="data-table">
          <thead>
            <tr>
              <th>Employee</th>
              <th>Status</th>
              <th>Availability %</th>
              <th>Joined before start?</th>
              <th>Conflicts</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.employee_id}>
                <td className="font-medium">{r.employee_id}</td>
                <td><StatusBadge status={r.availability_status} /></td>
                <td>{r.availability_percentage}%</td>
                <td>{r.joined_before_project_start ? "Yes" : "No"}</td>
                <td className="text-xs">
                  {r.conflicts.length === 0
                    ? "—"
                    : r.conflicts.map((c, i) => (
                        <div key={i}>{c.type}: {c.date_from} → {c.date_to} ({c.overlap_days}d overlap) — {c.reason}</div>
                      ))}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </SectionCard>
    </div>
  );
}
