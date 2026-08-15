import { Fragment, useState } from "react";
import { apiClient } from "../api/client";
import { useProjectData } from "../hooks/useProjectData";
import { Loading, ErrorState, SectionCard, ProjectRequiredNotice, StatusBadge, TextInput, TextArea, Field, PrimaryButton } from "../components/ui";
import type { ProjectTaskRow, PredictedCompletion, ReplanResult } from "../api/types";

function emptyProgressForm() {
  return { progress_percentage: "", actual_start: "", actual_end: "", remaining_hours: "", status: "", comment: "" };
}

export default function ExecutionMonitoringPage() {
  const { data: tasks, loading, error, selectedProjectId, refetch } = useProjectData<ProjectTaskRow[]>(
    (id) => `/api/projects/${id}/tasks`
  );

  const [expandedId, setExpandedId] = useState<number | null>(null);
  const [progressForm, setProgressForm] = useState(emptyProgressForm());
  const [prediction, setPrediction] = useState<PredictedCompletion | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const [replanRunning, setReplanRunning] = useState(false);
  const [replanResult, setReplanResult] = useState<ReplanResult | null>(null);
  const [replanError, setReplanError] = useState<string | null>(null);

  if (selectedProjectId === null) return <ProjectRequiredNotice />;
  if (loading) return <Loading label="Loading execution data..." />;
  if (error) return <ErrorState message={error} />;

  const taskList = tasks ?? [];

  async function toggleExpand(id: number) {
    if (expandedId === id) {
      setExpandedId(null);
      return;
    }
    setExpandedId(id);
    setProgressForm(emptyProgressForm());
    setPrediction(null);
    setFormError(null);
    const res = await apiClient.get<PredictedCompletion>(`/api/tasks/${id}/predicted-completion`);
    setPrediction(res.data);
  }

  async function submitProgress(id: number) {
    setSaving(true);
    setFormError(null);
    try {
      await apiClient.patch(`/api/tasks/${id}/progress`, {
        progress_percentage: progressForm.progress_percentage ? Number(progressForm.progress_percentage) : null,
        actual_start: progressForm.actual_start || null,
        actual_end: progressForm.actual_end || null,
        remaining_hours: progressForm.remaining_hours ? Number(progressForm.remaining_hours) : null,
        status: progressForm.status || null,
        comment: progressForm.comment,
      });
      await refetch();
      const res = await apiClient.get<PredictedCompletion>(`/api/tasks/${id}/predicted-completion`);
      setPrediction(res.data);
      setProgressForm(emptyProgressForm());
    } catch (e: any) {
      setFormError(e?.response?.data?.detail ?? "Failed to record progress.");
    } finally {
      setSaving(false);
    }
  }

  async function replan() {
    setReplanRunning(true);
    setReplanError(null);
    setReplanResult(null);
    try {
      const res = await apiClient.post<ReplanResult>(`/api/projects/${selectedProjectId}/replan`);
      setReplanResult(res.data);
      await refetch();
    } catch (e: any) {
      const detail = e?.response?.data?.detail;
      setReplanError(typeof detail === "string" ? detail : detail?.message ?? "Replanning failed.");
    } finally {
      setReplanRunning(false);
    }
  }

  return (
    <div className="flex flex-col gap-6">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-xl font-semibold">Execution Monitoring</h1>
          <p className="text-sm text-[var(--color-text-muted)]">
            Record real progress, check predicted completion, and replan when actuals shift the schedule.
          </p>
        </div>
        <PrimaryButton disabled={replanRunning} onClick={replan}>{replanRunning ? "Replanning..." : "Replan"}</PrimaryButton>
      </div>

      {replanError && <ErrorState message={replanError} />}
      {replanResult && (
        <SectionCard title="Replan Result">
          <p className="mb-2 text-sm">
            Schedule changed: <strong>{String(replanResult.schedule_changed)}</strong> · Threatens schedule:{" "}
            <strong className={replanResult.threatens_schedule ? "text-rose-600" : "text-emerald-600"}>
              {String(replanResult.threatens_schedule)}
            </strong>{" "}
            · New planned end: <strong>{replanResult.new_planned_end_date}</strong>
          </p>
          {replanResult.impacts.length > 0 && (
            <table className="data-table mb-3">
              <thead><tr><th>Task</th><th>Old End</th><th>New End</th><th>Direction</th><th>Critical</th></tr></thead>
              <tbody>
                {replanResult.impacts.map((i) => (
                  <tr key={i.task_id}>
                    <td>{i.task_code}</td>
                    <td>{i.old_planned_end ?? "—"}</td>
                    <td>{i.new_planned_end ?? "—"}</td>
                    <td><StatusBadge status={i.direction} /></td>
                    <td>{i.is_critical ? "Yes" : "No"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          {replanResult.reallocation_recommendations.length > 0 && (
            <p className="text-xs text-amber-700">
              {replanResult.reallocation_recommendations.length} reallocation recommendation(s) created — see Manager Approvals.
            </p>
          )}
        </SectionCard>
      )}

      <SectionCard title="Tasks">
        <table className="data-table">
          <thead><tr><th>Code</th><th>Name</th><th>Status</th><th>Progress</th><th>Actual</th><th></th></tr></thead>
          <tbody>
            {taskList.map((t) => (
              <Fragment key={t.id}>
                <tr
                  className="cursor-pointer"
                  role="button" tabIndex={0}
                  aria-label={`Toggle ${t.task_code} details`}
                  onClick={() => toggleExpand(t.id)}
                  onKeyDown={(e) => e.key === "Enter" && toggleExpand(t.id)}
                >
                  <td className="font-mono text-xs">{t.task_code}</td>
                  <td className="font-medium">{t.name}</td>
                  <td><StatusBadge status={t.status} /></td>
                  <td>{t.progress_percentage.toFixed(0)}%</td>
                  <td className="text-xs text-[var(--color-text-muted)]">{t.actual_start ?? "—"} → {t.actual_end ?? "—"}</td>
                  <td className="text-right text-xs text-indigo-600">{expandedId === t.id ? "Hide" : "Details"}</td>
                </tr>
                {expandedId === t.id && (
                  <tr>
                    <td colSpan={6} className="bg-slate-50">
                      <div className="flex flex-col gap-4 p-3">
                        {prediction && (
                          <div className="text-xs">
                            Predicted completion: <strong>{prediction.predicted_completion_date ?? "n/a"}</strong>{" "}
                            {prediction.at_risk && <StatusBadge status="AT_RISK" />}{" "}
                            ({prediction.remaining_hours}h remaining, {prediction.remaining_working_days ?? "?"} working day(s))
                          </div>
                        )}
                        {formError && <ErrorState message={formError} />}
                        <div className="grid grid-cols-2 gap-3 md:grid-cols-6">
                          <Field label="Progress %">
                            <TextInput type="number" min="0" max="100" value={progressForm.progress_percentage} onChange={(e) => setProgressForm({ ...progressForm, progress_percentage: e.target.value })} />
                          </Field>
                          <Field label="Actual start">
                            <TextInput type="date" value={progressForm.actual_start} onChange={(e) => setProgressForm({ ...progressForm, actual_start: e.target.value })} />
                          </Field>
                          <Field label="Actual end">
                            <TextInput type="date" value={progressForm.actual_end} onChange={(e) => setProgressForm({ ...progressForm, actual_end: e.target.value })} />
                          </Field>
                          <Field label="Remaining hours">
                            <TextInput type="number" min="0" value={progressForm.remaining_hours} onChange={(e) => setProgressForm({ ...progressForm, remaining_hours: e.target.value })} />
                          </Field>
                          <Field label="Status override">
                            <TextInput value={progressForm.status} onChange={(e) => setProgressForm({ ...progressForm, status: e.target.value })} placeholder="leave blank to auto-derive" />
                          </Field>
                          <div className="flex items-end">
                            <PrimaryButton disabled={saving} onClick={() => submitProgress(t.id)}>{saving ? "Saving..." : "Record Progress"}</PrimaryButton>
                          </div>
                        </div>
                        <Field label="Comment">
                          <TextArea rows={2} value={progressForm.comment} onChange={(e) => setProgressForm({ ...progressForm, comment: e.target.value })} />
                        </Field>
                      </div>
                    </td>
                  </tr>
                )}
              </Fragment>
            ))}
            {taskList.length === 0 && <tr><td colSpan={6} className="text-center text-[var(--color-text-muted)]">No tasks yet.</td></tr>}
          </tbody>
        </table>
      </SectionCard>
    </div>
  );
}
