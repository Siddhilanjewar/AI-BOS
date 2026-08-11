import { useProjectData } from "../hooks/useProjectData";
import { Loading, ErrorState, SectionCard, ProjectRequiredNotice, StatusBadge } from "../components/ui";
import type { AgentRun } from "../api/types";

interface WorkloadEntry {
  employee_id: string;
  current_project_count: number;
  allocated_hours_per_week: number;
  available_hours_per_week: number;
  utilization_percentage: number;
  workload_status: string;
}

export default function WorkloadPage() {
  const { data, loading, error, selectedProjectId } = useProjectData<AgentRun>(
    (id) => `/api/projects/${id}/agent-output/${encodeURIComponent("Workload Agent")}`
  );

  if (selectedProjectId === null) return <ProjectRequiredNotice />;
  if (loading) return <Loading label="Loading workload..." />;
  if (error) return <ErrorState message={error} />;
  if (!data) return <ErrorState message="Workload Agent has not run for this project yet." />;

  const results = (data.output_json ?? {}) as Record<string, WorkloadEntry>;
  const rows = Object.values(results).sort((a, b) => b.utilization_percentage - a.utilization_percentage);

  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="text-xl font-semibold">Workload</h1>
        <p className="text-sm text-[var(--color-text-muted)]">{data.decision}</p>
      </div>

      <SectionCard title="Live Utilization" description="Computed from currently CONFIRMED assignment hours across all projects, not a static snapshot.">
        <div className="flex flex-col gap-2">
          {rows.map((r) => {
            const barColor = r.workload_status === "OVERLOADED" ? "bg-rose-500" : r.workload_status === "HIGH" ? "bg-amber-500" : "bg-emerald-500";
            return (
              <div key={r.employee_id} className="flex items-center gap-3 text-sm">
                <span className="w-16 font-medium">{r.employee_id}</span>
                <div className="h-2.5 flex-1 overflow-hidden rounded-full bg-slate-100">
                  <div className={`h-full ${barColor}`} style={{ width: `${Math.min(r.utilization_percentage, 100)}%` }} />
                </div>
                <span className="w-14 text-right">{r.utilization_percentage}%</span>
                <span className="w-32 text-xs text-[var(--color-text-muted)]">
                  {r.allocated_hours_per_week}/{r.available_hours_per_week}h · {r.current_project_count} projects
                </span>
                <StatusBadge status={r.workload_status} />
              </div>
            );
          })}
        </div>
      </SectionCard>
    </div>
  );
}
