import { useMemo } from "react";
import { useProjectData } from "../hooks/useProjectData";
import { Loading, ErrorState, SectionCard, ProjectRequiredNotice, RaciPill } from "../components/ui";
import type { RaciMatrixRow } from "../api/types";

export default function RaciMatrixPage() {
  const { data, loading, error, selectedProjectId } = useProjectData<RaciMatrixRow[]>(
    (id) => `/api/projects/${id}/raci-matrix`
  );

  const { activities, employees, cellMap } = useMemo(() => {
    const rows = data ?? [];
    const activityMap = new Map<number, string>();
    const employeeMap = new Map<string, string>();
    const cells = new Map<string, RaciMatrixRow>();
    for (const r of rows) {
      activityMap.set(r.activity_id, r.activity_name);
      employeeMap.set(r.employee_id, r.employee_name);
      cells.set(`${r.activity_id}:${r.employee_id}`, r);
    }
    return {
      activities: Array.from(activityMap.entries()),
      employees: Array.from(employeeMap.entries()).sort((a, b) => a[1].localeCompare(b[1])),
      cellMap: cells,
    };
  }, [data]);

  if (selectedProjectId === null) return <ProjectRequiredNotice />;
  if (loading) return <Loading label="Loading RACI matrix..." />;
  if (error) return <ErrorState message={error} />;
  if (!data || data.length === 0) {
    return <ErrorState message="No RACI assignments yet. Run the pipeline from Upload Proposal." />;
  }

  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="text-xl font-semibold">RACI Matrix</h1>
        <p className="text-sm text-[var(--color-text-muted)]">
          Responsible / Accountable / Consulted / Informed assignments produced by the RACI Agent and reconciled
          by the RACI Super Agent.
        </p>
      </div>

      <SectionCard title="Matrix">
        <div className="overflow-x-auto">
          <table className="data-table">
            <thead>
              <tr>
                <th className="sticky left-0 bg-[var(--color-surface)]">Activity \ Employee</th>
                {employees.map(([id, name]) => (
                  <th key={id} className="text-center">
                    {name}
                    <br />
                    <span className="font-mono text-[10px] font-normal text-[var(--color-text-muted)]">{id}</span>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {activities.map(([actId, actName]) => (
                <tr key={actId}>
                  <td className="sticky left-0 bg-[var(--color-surface)] font-medium">{actName}</td>
                  {employees.map(([empId]) => {
                    const cell = cellMap.get(`${actId}:${empId}`);
                    return (
                      <td key={empId} className="text-center">
                        {cell ? <RaciPill role={cell.raci_role} /> : <span className="text-slate-200">—</span>}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="mt-4 flex gap-4 text-xs text-[var(--color-text-muted)]">
          <span><RaciPill role="R" /> Responsible</span>
          <span><RaciPill role="A" /> Accountable</span>
          <span><RaciPill role="C" /> Consulted</span>
          <span><RaciPill role="I" /> Informed</span>
        </div>
      </SectionCard>
    </div>
  );
}
