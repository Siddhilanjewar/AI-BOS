import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { apiClient } from "../api/client";
import type { DashboardSummary } from "../api/types";
import { Loading, ErrorState, StatCard, StatusBadge, SectionCard } from "../components/ui";

export default function DashboardPage() {
  const [data, setData] = useState<DashboardSummary | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    apiClient
      .get<DashboardSummary>("/api/dashboard/summary")
      .then((res) => setData(res.data))
      .catch(() => setError("Failed to load dashboard summary."));
  }, []);

  if (error) return <ErrorState message={error} />;
  if (!data) return <Loading label="Loading dashboard..." />;

  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="text-xl font-semibold">Dashboard</h1>
        <p className="text-sm text-[var(--color-text-muted)]">
          Live overview of the multi-agent RACI assignment pipeline.
        </p>
      </div>

      <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
        <StatCard label="Total Projects" value={data.total_projects} />
        <StatCard label="Active Employees" value={`${data.active_employees} / ${data.total_employees}`} />
        <StatCard label="Agent Runs Today" value={data.agent_runs_today} sub={`${data.total_agent_runs} all-time`} />
        <StatCard
          label="Validation Pass Rate"
          value={`${data.validation_pass_rate}%`}
          tone={data.validation_pass_rate >= 70 ? "success" : "danger"}
          sub={`Avg confidence ${data.avg_validation_confidence}%`}
        />
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <SectionCard title="Projects by Status">
          <div className="flex flex-col gap-2">
            {Object.entries(data.projects_by_status).length === 0 && (
              <p className="text-sm text-[var(--color-text-muted)]">No projects yet.</p>
            )}
            {Object.entries(data.projects_by_status).map(([status, count]) => (
              <div key={status} className="flex items-center justify-between text-sm">
                <StatusBadge status={status} />
                <span className="font-medium">{count}</span>
              </div>
            ))}
          </div>
        </SectionCard>

        <SectionCard title="Overloaded Employees" description="Utilization above the configured workload threshold.">
          <div className="flex flex-col gap-2">
            {data.overloaded_employees.length === 0 && (
              <p className="text-sm text-[var(--color-text-muted)]">No employees currently overloaded.</p>
            )}
            {data.overloaded_employees.map((e) => (
              <div key={e.employee_id} className="flex items-center justify-between text-sm">
                <span>
                  {e.name} <span className="text-[var(--color-text-muted)]">({e.employee_id})</span>
                </span>
                <span className="font-medium text-rose-600">{e.utilization_percentage}%</span>
              </div>
            ))}
          </div>
        </SectionCard>
      </div>

      <SectionCard title="Recent Projects">
        <table className="data-table">
          <thead>
            <tr>
              <th>Name</th>
              <th>Status</th>
              <th>Created</th>
            </tr>
          </thead>
          <tbody>
            {data.recent_projects.map((p) => (
              <tr key={p.id}>
                <td className="font-medium">
                  <Link to="/agent-activity" className="hover:text-indigo-600">
                    {p.name}
                  </Link>
                </td>
                <td>
                  <StatusBadge status={p.status} />
                </td>
                <td>{new Date(p.created_at).toLocaleString()}</td>
              </tr>
            ))}
            {data.recent_projects.length === 0 && (
              <tr>
                <td colSpan={3} className="text-center text-[var(--color-text-muted)]">
                  No projects uploaded yet. <Link to="/upload" className="text-indigo-600">Upload one</Link>.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </SectionCard>
    </div>
  );
}
