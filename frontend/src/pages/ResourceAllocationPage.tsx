import { useEffect, useState } from "react";
import { apiClient } from "../api/client";
import { useProjectData } from "../hooks/useProjectData";
import { Loading, ErrorState, SectionCard, ProjectRequiredNotice, ConfidenceBar, SelectInput, PrimaryButton, SecondaryButton } from "../components/ui";
import type { ProjectTaskRow, EmployeeSummary, TaskCandidatesResult, OptimizeAssignmentsResult, ResourceCalendarDay } from "../api/types";

export default function ResourceAllocationPage() {
  const { data: tasks, loading, error, selectedProjectId } = useProjectData<ProjectTaskRow[]>(
    (id) => `/api/projects/${id}/tasks`
  );
  const [employees, setEmployees] = useState<EmployeeSummary[]>([]);

  const [taskId, setTaskId] = useState<number | "">("");
  const [candidates, setCandidates] = useState<TaskCandidatesResult | null>(null);
  const [candidatesError, setCandidatesError] = useState<string | null>(null);
  const [candidatesLoading, setCandidatesLoading] = useState(false);

  const [dryRun, setDryRun] = useState(true);
  const [optimizeRunning, setOptimizeRunning] = useState(false);
  const [optimizeResult, setOptimizeResult] = useState<OptimizeAssignmentsResult | null>(null);
  const [optimizeError, setOptimizeError] = useState<string | null>(null);

  const [employeeId, setEmployeeId] = useState<string>("");
  const [calendar, setCalendar] = useState<ResourceCalendarDay[] | null>(null);
  const [calendarLoading, setCalendarLoading] = useState(false);

  useEffect(() => {
    apiClient.get<EmployeeSummary[]>("/api/employees").then((res) => setEmployees(res.data));
  }, []);

  if (selectedProjectId === null) return <ProjectRequiredNotice />;
  if (loading) return <Loading label="Loading tasks..." />;
  if (error) return <ErrorState message={error} />;

  const taskList = tasks ?? [];

  async function loadCandidates(id: number) {
    setTaskId(id);
    setCandidatesLoading(true);
    setCandidatesError(null);
    setCandidates(null);
    try {
      const res = await apiClient.get<TaskCandidatesResult>(`/api/tasks/${id}/candidates`);
      setCandidates(res.data);
    } catch (e: any) {
      setCandidatesError(e?.response?.data?.detail ?? "Failed to load candidates.");
    } finally {
      setCandidatesLoading(false);
    }
  }

  async function runOptimizer() {
    setOptimizeRunning(true);
    setOptimizeError(null);
    setOptimizeResult(null);
    try {
      const res = await apiClient.post<OptimizeAssignmentsResult>(
        `/api/projects/${selectedProjectId}/optimize-assignments`,
        undefined,
        { params: { persist: !dryRun } }
      );
      setOptimizeResult(res.data);
    } catch (e: any) {
      setOptimizeError(e?.response?.data?.detail ?? "Optimization failed.");
    } finally {
      setOptimizeRunning(false);
    }
  }

  async function loadCalendar(id: string) {
    setEmployeeId(id);
    setCalendarLoading(true);
    try {
      const res = await apiClient.get<ResourceCalendarDay[]>(`/api/employees/${id}/resource-calendar`);
      setCalendar(res.data);
    } finally {
      setCalendarLoading(false);
    }
  }

  async function rebuildCalendar() {
    if (!employeeId) return;
    setCalendarLoading(true);
    try {
      await apiClient.post(`/api/employees/${employeeId}/resource-calendar/rebuild`);
      const res = await apiClient.get<ResourceCalendarDay[]>(`/api/employees/${employeeId}/resource-calendar`);
      setCalendar(res.data);
    } finally {
      setCalendarLoading(false);
    }
  }

  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="text-xl font-semibold">Resource Allocation</h1>
        <p className="text-sm text-[var(--color-text-muted)]">
          Ranked candidates per task, the global assignment optimizer, and per-employee capacity.
        </p>
      </div>

      <SectionCard title="Run Optimizer" description="Global greedy optimizer across every not-yet-CONFIRMED task in the project (critical-path-first).">
        <div className="mb-3 flex items-center gap-3">
          <label className="flex items-center gap-2 text-xs">
            <input type="checkbox" checked={dryRun} onChange={(e) => setDryRun(e.target.checked)} />
            Dry run (don't persist)
          </label>
          <PrimaryButton disabled={optimizeRunning} onClick={runOptimizer}>
            {optimizeRunning ? "Running..." : "Run Optimizer"}
          </PrimaryButton>
        </div>
        {optimizeError && <ErrorState message={optimizeError} />}
        {optimizeResult && (
          <div className="text-sm">
            <p className="mb-2">
              Assigned <strong>{optimizeResult.assigned_count}</strong> / {optimizeResult.task_count} task(s),{" "}
              <strong>{optimizeResult.unassignable_count}</strong> unassignable
              {optimizeResult.persisted ? " (persisted)." : " (dry run — not saved)."}
            </p>
            {optimizeResult.no_eligible_resource.map((n) => (
              <div key={n.task_id} className="mb-1 rounded-lg bg-rose-50 p-2 text-xs">
                <strong>{n.task_code}</strong>: {n.recommended_actions.join(" ")}
              </div>
            ))}
          </div>
        )}
      </SectionCard>

      <SectionCard title="Task Candidates">
        <SelectInput value={taskId} onChange={(e) => e.target.value && loadCandidates(Number(e.target.value))} className="mb-4">
          <option value="">Select a task...</option>
          {taskList.map((t) => <option key={t.id} value={t.id}>{t.task_code} — {t.name}</option>)}
        </SelectInput>
        {candidatesLoading && <Loading label="Loading candidates..." />}
        {candidatesError && <ErrorState message={candidatesError} />}
        {candidates && (
          <div className="flex flex-col gap-4">
            <table className="data-table">
              <thead><tr><th>Rank</th><th>Employee</th><th>Score</th><th>Tie-break</th></tr></thead>
              <tbody>
                {candidates.ranked.map((r) => (
                  <tr key={r.employee_id}>
                    <td>#{r.rank}</td>
                    <td className="font-medium">{r.employee_name} <span className="text-[var(--color-text-muted)]">({r.employee_id})</span></td>
                    <td><ConfidenceBar value={r.final_score} /></td>
                    <td className="text-xs text-[var(--color-text-muted)]">{r.tie_break_reason ?? "—"}</td>
                  </tr>
                ))}
                {candidates.ranked.length === 0 && <tr><td colSpan={4} className="text-center text-[var(--color-text-muted)]">No eligible candidates.</td></tr>}
              </tbody>
            </table>
            {candidates.summary && (
              <div className="rounded-lg bg-amber-50 p-3 text-xs text-amber-800">
                {candidates.summary.recommended_actions.join(" ")}
              </div>
            )}
            {candidates.ineligible.length > 0 && (
              <div>
                <p className="mb-1 text-xs font-semibold text-[var(--color-text-muted)]">Ineligible ({candidates.ineligible.length})</p>
                {candidates.ineligible.map((c) => (
                  <p key={c.employee_id} className="text-xs">
                    <strong>{c.employee_name}</strong>: {c.failed_constraints.join("; ")}
                  </p>
                ))}
              </div>
            )}
          </div>
        )}
      </SectionCard>

      <SectionCard title="Employee Resource Calendar">
        <div className="mb-4 flex items-center gap-3">
          <SelectInput value={employeeId} onChange={(e) => e.target.value && loadCalendar(e.target.value)}>
            <option value="">Select an employee...</option>
            {employees.map((e) => <option key={e.id} value={e.id}>{e.name} ({e.id})</option>)}
          </SelectInput>
          <SecondaryButton disabled={!employeeId || calendarLoading} onClick={rebuildCalendar}>Rebuild</SecondaryButton>
        </div>
        {calendarLoading && <Loading label="Loading calendar..." />}
        {calendar && (
          <div className="flex flex-col gap-1">
            {calendar.slice(0, 30).map((d) => (
              <div key={d.id} className="flex items-center gap-3 text-xs">
                <span className="w-24">{d.date}</span>
                <div className="h-2 flex-1 overflow-hidden rounded-full bg-slate-100">
                  <div
                    className={`h-full ${d.remaining_hours < 0 ? "bg-rose-500" : "bg-emerald-500"}`}
                    style={{ width: `${Math.min(100, Math.max(0, (d.allocated_hours + d.leave_hours) / (d.available_hours || 1) * 100))}%` }}
                  />
                </div>
                <span className="w-32 text-right text-[var(--color-text-muted)]">
                  {d.remaining_hours.toFixed(1)}h remaining / {d.available_hours.toFixed(1)}h
                </span>
              </div>
            ))}
            {calendar.length === 0 && <p className="text-xs text-[var(--color-text-muted)]">No calendar data — click Rebuild.</p>}
          </div>
        )}
      </SectionCard>
    </div>
  );
}
