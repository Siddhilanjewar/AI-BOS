import { useMemo, useState } from "react";
import { apiClient } from "../api/client";
import { useProjectData } from "../hooks/useProjectData";
import { Loading, ErrorState, SectionCard, ProjectRequiredNotice, StatusBadge, PrimaryButton } from "../components/ui";
import type { ProjectTaskRow, ProjectScheduleRow } from "../api/types";

const PX_PER_DAY = 22;

function daysBetween(a: string, b: string): number {
  return Math.round((new Date(b).getTime() - new Date(a).getTime()) / 86400000);
}

export default function SchedulePage() {
  const { data: tasks, loading, error, selectedProjectId, refetch: refetchTasks } = useProjectData<ProjectTaskRow[]>(
    (id) => `/api/projects/${id}/tasks`
  );
  const { data: history, refetch: refetchHistory } = useProjectData<ProjectScheduleRow[]>(
    (id) => `/api/projects/${id}/schedule/history`
  );

  const [scheduleRunning, setScheduleRunning] = useState(false);
  const [cpRunning, setCpRunning] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);

  const scheduled = useMemo(
    () => (tasks ?? []).filter((t) => t.planned_start && t.planned_end).sort((a, b) => (a.planned_start! < b.planned_start! ? -1 : 1)),
    [tasks]
  );
  const { minStart, totalWidth } = useMemo(() => {
    if (scheduled.length === 0) return { minStart: null as string | null, totalWidth: 0 };
    const min = scheduled.reduce((m, t) => (t.planned_start! < m ? t.planned_start! : m), scheduled[0].planned_start!);
    const max = scheduled.reduce((m, t) => (t.planned_end! > m ? t.planned_end! : m), scheduled[0].planned_end!);
    return { minStart: min, totalWidth: (daysBetween(min, max) + 1) * PX_PER_DAY + 40 };
  }, [scheduled]);

  if (selectedProjectId === null) return <ProjectRequiredNotice />;
  if (loading) return <Loading label="Loading schedule..." />;
  if (error) return <ErrorState message={error} />;

  async function generateSchedule() {
    setScheduleRunning(true);
    setActionError(null);
    try {
      await apiClient.post(`/api/projects/${selectedProjectId}/schedule/generate`);
      await Promise.all([refetchTasks(), refetchHistory()]);
    } catch (e: any) {
      const detail = e?.response?.data?.detail;
      setActionError(typeof detail === "string" ? detail : detail?.message ?? "Scheduling failed.");
    } finally {
      setScheduleRunning(false);
    }
  }

  async function generateCriticalPath() {
    setCpRunning(true);
    setActionError(null);
    try {
      await apiClient.post(`/api/projects/${selectedProjectId}/critical-path/generate`);
      await Promise.all([refetchTasks(), refetchHistory()]);
    } catch (e: any) {
      const detail = e?.response?.data?.detail;
      setActionError(typeof detail === "string" ? detail : detail?.message ?? "Critical path analysis failed.");
    } finally {
      setCpRunning(false);
    }
  }

  return (
    <div className="flex flex-col gap-6">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-xl font-semibold">Schedule & Critical Path</h1>
          <p className="text-sm text-[var(--color-text-muted)]">
            Forward-pass schedule from task durations and dependencies, with the critical (zero-slack) chain highlighted.
          </p>
        </div>
        <div className="flex gap-2">
          <PrimaryButton disabled={scheduleRunning} onClick={generateSchedule}>
            {scheduleRunning ? "Generating..." : "Generate Schedule"}
          </PrimaryButton>
          <PrimaryButton disabled={cpRunning} onClick={generateCriticalPath}>
            {cpRunning ? "Analyzing..." : "Generate Critical Path"}
          </PrimaryButton>
        </div>
      </div>

      {actionError && <ErrorState message={actionError} />}

      <SectionCard title="Gantt" description="Rose bars are on the critical path (zero slack).">
        {scheduled.length === 0 ? (
          <p className="text-sm text-[var(--color-text-muted)]">No scheduled tasks yet — generate a schedule first.</p>
        ) : (
          <div className="overflow-x-auto">
            <div style={{ minWidth: totalWidth }}>
              {scheduled.map((t) => {
                const left = daysBetween(minStart!, t.planned_start!) * PX_PER_DAY;
                const width = Math.max((daysBetween(t.planned_start!, t.planned_end!) + 1) * PX_PER_DAY, 6);
                return (
                  <div key={t.id} className="mb-1.5 flex items-center gap-2 text-xs">
                    <div className="w-40 shrink-0 truncate font-medium" title={t.name}>{t.task_code} — {t.name}</div>
                    <div className="relative h-5 flex-1" style={{ minWidth: totalWidth - 176 }}>
                      <div
                        className={`absolute top-0 h-5 rounded ${t.is_critical ? "bg-rose-500" : "bg-indigo-400"} ${t.status === "COMPLETED" ? "opacity-50" : ""}`}
                        style={{ left, width }}
                        title={`${t.planned_start} → ${t.planned_end}${t.slack_hours != null ? ` (slack ${t.slack_hours}h)` : ""}`}
                      />
                    </div>
                    <div className="w-24 shrink-0"><StatusBadge status={t.status} /></div>
                  </div>
                );
              })}
            </div>
          </div>
        )}
      </SectionCard>

      <SectionCard title="Schedule Versions">
        <table className="data-table">
          <thead>
            <tr><th>Version</th><th>Generated</th><th>Planned End</th><th>Current</th><th>Created By</th></tr>
          </thead>
          <tbody>
            {(history ?? []).map((s) => (
              <tr key={s.id}>
                <td>#{s.version}</td>
                <td>{new Date(s.generated_at).toLocaleString()}</td>
                <td>{s.planned_end_date ?? "—"}</td>
                <td>{s.is_current ? <StatusBadge status="CONFIRMED" /> : "—"}</td>
                <td className="text-xs text-[var(--color-text-muted)]">{s.created_by}</td>
              </tr>
            ))}
            {(!history || history.length === 0) && (
              <tr><td colSpan={5} className="text-center text-[var(--color-text-muted)]">No schedule generated yet.</td></tr>
            )}
          </tbody>
        </table>
      </SectionCard>
    </div>
  );
}
