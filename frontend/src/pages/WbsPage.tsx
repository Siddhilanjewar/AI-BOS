import { useState } from "react";
import { apiClient } from "../api/client";
import { useProjectData } from "../hooks/useProjectData";
import {
  Loading, ErrorState, SectionCard, ProjectRequiredNotice, StatusBadge,
  Field, TextInput, SelectInput, PrimaryButton, SecondaryButton,
} from "../components/ui";
import type { ProjectMilestone, ProjectTaskRow, TaskCommentRow, TaskStatusHistoryRow } from "../api/types";

const PRIORITIES = ["LOW", "MEDIUM", "HIGH", "CRITICAL"];

function emptyMilestoneForm() {
  return { name: "", planned_start: "", planned_end: "", priority: "MEDIUM" };
}

function emptyTaskForm(milestoneId: number | null) {
  return {
    milestone_id: milestoneId, task_code: "", name: "", required_role: "", estimated_hours: "8",
    priority: "MEDIUM", planned_start: "", planned_end: "",
  };
}

export default function WbsPage() {
  const { data: milestones, loading: mLoading, error: mError, selectedProjectId, refetch: refetchMilestones } =
    useProjectData<ProjectMilestone[]>((id) => `/api/projects/${id}/milestones`);
  const { data: tasks, loading: tLoading, error: tError, refetch: refetchTasks } =
    useProjectData<ProjectTaskRow[]>((id) => `/api/projects/${id}/tasks`);

  const [milestoneFilter, setMilestoneFilter] = useState<number | "all">("all");
  const [milestoneForm, setMilestoneForm] = useState(emptyMilestoneForm());
  const [milestoneEditingId, setMilestoneEditingId] = useState<number | null>(null);
  const [milestoneError, setMilestoneError] = useState<string | null>(null);

  const [taskForm, setTaskForm] = useState(emptyTaskForm(null));
  const [taskEditingId, setTaskEditingId] = useState<number | null>(null);
  const [taskError, setTaskError] = useState<string | null>(null);
  const [selectedTaskId, setSelectedTaskId] = useState<number | null>(null);
  const [comments, setComments] = useState<TaskCommentRow[] | null>(null);
  const [statusHistory, setStatusHistory] = useState<TaskStatusHistoryRow[] | null>(null);
  const [newComment, setNewComment] = useState("");

  if (selectedProjectId === null) return <ProjectRequiredNotice />;
  if (mLoading || tLoading) return <Loading label="Loading WBS..." />;
  if (mError) return <ErrorState message={mError} />;
  if (tError) return <ErrorState message={tError} />;

  const milestoneList = milestones ?? [];
  const taskList = tasks ?? [];
  const filteredTasks = milestoneFilter === "all" ? taskList : taskList.filter((t) => t.milestone_id === milestoneFilter);
  const milestoneName = (id: number | null) => milestoneList.find((m) => m.id === id)?.name ?? "—";

  async function submitMilestone() {
    setMilestoneError(null);
    const payload = {
      name: milestoneForm.name,
      planned_start: milestoneForm.planned_start || null,
      planned_end: milestoneForm.planned_end || null,
      priority: milestoneForm.priority,
    };
    try {
      if (milestoneEditingId) {
        await apiClient.patch(`/api/milestones/${milestoneEditingId}`, payload);
      } else {
        await apiClient.post(`/api/projects/${selectedProjectId}/milestones`, payload);
      }
      setMilestoneForm(emptyMilestoneForm());
      setMilestoneEditingId(null);
      await refetchMilestones();
    } catch (e: any) {
      setMilestoneError(e?.response?.data?.detail ?? "Failed to save milestone.");
    }
  }

  function startEditMilestone(m: ProjectMilestone) {
    setMilestoneEditingId(m.id);
    setMilestoneForm({
      name: m.name, planned_start: m.planned_start ?? "", planned_end: m.planned_end ?? "", priority: m.priority,
    });
  }

  async function deleteMilestone(id: number) {
    await apiClient.delete(`/api/milestones/${id}`);
    if (milestoneFilter === id) setMilestoneFilter("all");
    await refetchMilestones();
    await refetchTasks();
  }

  async function submitTask() {
    setTaskError(null);
    const payload = {
      milestone_id: taskForm.milestone_id,
      task_code: taskForm.task_code,
      name: taskForm.name,
      required_role: taskForm.required_role,
      estimated_hours: Number(taskForm.estimated_hours) || 0,
      priority: taskForm.priority,
      planned_start: taskForm.planned_start || null,
      planned_end: taskForm.planned_end || null,
    };
    try {
      if (taskEditingId) {
        await apiClient.patch(`/api/tasks/${taskEditingId}`, payload);
      } else {
        await apiClient.post(`/api/projects/${selectedProjectId}/tasks`, payload);
      }
      setTaskForm(emptyTaskForm(milestoneFilter === "all" ? null : milestoneFilter));
      setTaskEditingId(null);
      await refetchTasks();
    } catch (e: any) {
      setTaskError(e?.response?.data?.detail ?? "Failed to save task.");
    }
  }

  function startEditTask(t: ProjectTaskRow) {
    setTaskEditingId(t.id);
    setTaskForm({
      milestone_id: t.milestone_id, task_code: t.task_code, name: t.name, required_role: t.required_role,
      estimated_hours: String(t.estimated_hours), priority: t.priority,
      planned_start: t.planned_start ?? "", planned_end: t.planned_end ?? "",
    });
  }

  async function deleteTask(id: number) {
    await apiClient.delete(`/api/tasks/${id}`);
    if (selectedTaskId === id) setSelectedTaskId(null);
    await refetchTasks();
  }

  async function openTaskDetail(id: number) {
    setSelectedTaskId(id);
    const [commentsRes, historyRes] = await Promise.all([
      apiClient.get<TaskCommentRow[]>(`/api/tasks/${id}/comments`),
      apiClient.get<TaskStatusHistoryRow[]>(`/api/tasks/${id}/status-history`),
    ]);
    setComments(commentsRes.data);
    setStatusHistory(historyRes.data);
  }

  async function submitComment() {
    if (!selectedTaskId || !newComment.trim()) return;
    await apiClient.post(`/api/tasks/${selectedTaskId}/comments`, { comment: newComment.trim() });
    setNewComment("");
    const res = await apiClient.get<TaskCommentRow[]>(`/api/tasks/${selectedTaskId}/comments`);
    setComments(res.data);
  }

  const selectedTask = taskList.find((t) => t.id === selectedTaskId) ?? null;

  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="text-xl font-semibold">WBS & Tasks</h1>
        <p className="text-sm text-[var(--color-text-muted)]">
          Build the Work Breakdown Structure manually: milestones, then tasks within each milestone.
        </p>
      </div>

      <SectionCard title="Milestones">
        <table className="data-table mb-4">
          <thead>
            <tr>
              <th>Name</th><th>Status</th><th>Priority</th><th>Planned</th><th>Progress</th><th></th>
            </tr>
          </thead>
          <tbody>
            <tr
              className={`cursor-pointer ${milestoneFilter === "all" ? "bg-indigo-50" : ""}`}
              role="button" tabIndex={0}
              onClick={() => setMilestoneFilter("all")}
              onKeyDown={(e) => e.key === "Enter" && setMilestoneFilter("all")}
            >
              <td colSpan={6} className="font-medium">All tasks (no milestone filter)</td>
            </tr>
            {milestoneList.map((m) => (
              <tr
                key={m.id}
                className={`cursor-pointer ${milestoneFilter === m.id ? "bg-indigo-50" : ""}`}
                role="button" tabIndex={0}
                onClick={() => setMilestoneFilter(m.id)}
                onKeyDown={(e) => e.key === "Enter" && setMilestoneFilter(m.id)}
              >
                <td className="font-medium">{m.name}</td>
                <td><StatusBadge status={m.status} /></td>
                <td><StatusBadge status={m.priority} /></td>
                <td className="text-xs text-[var(--color-text-muted)]">{m.planned_start ?? "—"} → {m.planned_end ?? "—"}</td>
                <td>{m.progress_percentage.toFixed(0)}%</td>
                <td className="whitespace-nowrap text-right">
                  <SecondaryButton onClick={(e) => { e.stopPropagation(); startEditMilestone(m); }}>Edit</SecondaryButton>{" "}
                  <SecondaryButton onClick={(e) => { e.stopPropagation(); deleteMilestone(m.id); }}>Delete</SecondaryButton>
                </td>
              </tr>
            ))}
            {milestoneList.length === 0 && (
              <tr><td colSpan={6} className="text-center text-[var(--color-text-muted)]">No milestones yet.</td></tr>
            )}
          </tbody>
        </table>

        {milestoneError && <div className="mb-3"><ErrorState message={milestoneError} /></div>}
        <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
          <Field label="Name">
            <TextInput value={milestoneForm.name} onChange={(e) => setMilestoneForm({ ...milestoneForm, name: e.target.value })} />
          </Field>
          <Field label="Priority">
            <SelectInput value={milestoneForm.priority} onChange={(e) => setMilestoneForm({ ...milestoneForm, priority: e.target.value })}>
              {PRIORITIES.map((p) => <option key={p} value={p}>{p}</option>)}
            </SelectInput>
          </Field>
          <Field label="Planned start">
            <TextInput type="date" value={milestoneForm.planned_start} onChange={(e) => setMilestoneForm({ ...milestoneForm, planned_start: e.target.value })} />
          </Field>
          <Field label="Planned end">
            <TextInput type="date" value={milestoneForm.planned_end} onChange={(e) => setMilestoneForm({ ...milestoneForm, planned_end: e.target.value })} />
          </Field>
          <div className="flex items-end gap-2">
            <PrimaryButton disabled={!milestoneForm.name.trim()} onClick={submitMilestone}>
              {milestoneEditingId ? "Save" : "Add Milestone"}
            </PrimaryButton>
            {milestoneEditingId && (
              <SecondaryButton onClick={() => { setMilestoneEditingId(null); setMilestoneForm(emptyMilestoneForm()); }}>Cancel</SecondaryButton>
            )}
          </div>
        </div>
      </SectionCard>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <div className="lg:col-span-2">
          <SectionCard title={`Tasks${milestoneFilter === "all" ? "" : ` — ${milestoneName(milestoneFilter as number)}`}`}>
            <table className="data-table mb-4">
              <thead>
                <tr>
                  <th>Code</th><th>Name</th><th>Status</th><th>Priority</th><th>Hours</th><th>Progress</th><th>Critical</th><th></th>
                </tr>
              </thead>
              <tbody>
                {filteredTasks.map((t) => (
                  <tr
                    key={t.id}
                    className="cursor-pointer"
                    role="button" tabIndex={0}
                    aria-label={`Open ${t.task_code} details`}
                    onClick={() => openTaskDetail(t.id)}
                    onKeyDown={(e) => e.key === "Enter" && openTaskDetail(t.id)}
                  >
                    <td className="font-mono text-xs">{t.task_code}</td>
                    <td className="font-medium">{t.name}</td>
                    <td><StatusBadge status={t.status} /></td>
                    <td><StatusBadge status={t.priority} /></td>
                    <td>{t.estimated_hours}h</td>
                    <td>{t.progress_percentage.toFixed(0)}%</td>
                    <td>{t.is_critical ? <StatusBadge status="CRITICAL" /> : "—"}</td>
                    <td className="whitespace-nowrap text-right">
                      <SecondaryButton onClick={(e) => { e.stopPropagation(); startEditTask(t); }}>Edit</SecondaryButton>{" "}
                      <SecondaryButton onClick={(e) => { e.stopPropagation(); deleteTask(t.id); }}>Delete</SecondaryButton>
                    </td>
                  </tr>
                ))}
                {filteredTasks.length === 0 && (
                  <tr><td colSpan={8} className="text-center text-[var(--color-text-muted)]">No tasks yet.</td></tr>
                )}
              </tbody>
            </table>

            {taskError && <div className="mb-3"><ErrorState message={taskError} /></div>}
            <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
              <Field label="Task code">
                <TextInput value={taskForm.task_code} onChange={(e) => setTaskForm({ ...taskForm, task_code: e.target.value })} placeholder="e.g. T1" />
              </Field>
              <Field label="Name">
                <TextInput value={taskForm.name} onChange={(e) => setTaskForm({ ...taskForm, name: e.target.value })} />
              </Field>
              <Field label="Milestone">
                <SelectInput
                  value={taskForm.milestone_id ?? ""}
                  onChange={(e) => setTaskForm({ ...taskForm, milestone_id: e.target.value ? Number(e.target.value) : null })}
                >
                  <option value="">None</option>
                  {milestoneList.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
                </SelectInput>
              </Field>
              <Field label="Estimated hours">
                <TextInput type="number" min="0" value={taskForm.estimated_hours} onChange={(e) => setTaskForm({ ...taskForm, estimated_hours: e.target.value })} />
              </Field>
              <Field label="Required role">
                <TextInput value={taskForm.required_role} onChange={(e) => setTaskForm({ ...taskForm, required_role: e.target.value })} placeholder="e.g. Backend Developer" />
              </Field>
              <Field label="Priority">
                <SelectInput value={taskForm.priority} onChange={(e) => setTaskForm({ ...taskForm, priority: e.target.value })}>
                  {PRIORITIES.map((p) => <option key={p} value={p}>{p}</option>)}
                </SelectInput>
              </Field>
              <div className="flex items-end gap-2">
                <PrimaryButton disabled={!taskForm.task_code.trim() || !taskForm.name.trim()} onClick={submitTask}>
                  {taskEditingId ? "Save" : "Add Task"}
                </PrimaryButton>
                {taskEditingId && (
                  <SecondaryButton onClick={() => { setTaskEditingId(null); setTaskForm(emptyTaskForm(null)); }}>Cancel</SecondaryButton>
                )}
              </div>
            </div>
          </SectionCard>
        </div>

        <div>
          {!selectedTask && (
            <SectionCard title="Task Detail" description="Click a task to see comments and status history.">
              <p className="text-sm text-[var(--color-text-muted)]">No task selected.</p>
            </SectionCard>
          )}
          {selectedTask && (
            <SectionCard title={`${selectedTask.task_code} — ${selectedTask.name}`}>
              <div className="flex flex-col gap-4 text-sm">
                <div>
                  <p className="mb-1 text-xs font-semibold text-[var(--color-text-muted)]">Status History</p>
                  {statusHistory === null && <p className="text-[var(--color-text-muted)]">Loading...</p>}
                  {statusHistory?.map((h) => (
                    <p key={h.id} className="text-xs">
                      {h.old_status ?? "—"} → <strong>{h.new_status}</strong> by {h.changed_by || "system"}
                      <span className="text-[var(--color-text-muted)]"> ({new Date(h.created_at).toLocaleString()})</span>
                    </p>
                  ))}
                  {statusHistory?.length === 0 && <p className="text-xs text-[var(--color-text-muted)]">No transitions yet.</p>}
                </div>

                <div>
                  <p className="mb-1 text-xs font-semibold text-[var(--color-text-muted)]">Comments</p>
                  {comments === null && <p className="text-[var(--color-text-muted)]">Loading...</p>}
                  {comments?.map((c) => (
                    <div key={c.id} className="mb-2 rounded-lg bg-slate-50 p-2">
                      <p className="text-xs font-medium">{c.author || "Anonymous"}</p>
                      <p>{c.comment}</p>
                    </div>
                  ))}
                  <div className="mt-2 flex gap-2">
                    <TextInput
                      className="flex-1"
                      value={newComment}
                      onChange={(e) => setNewComment(e.target.value)}
                      placeholder="Add a comment..."
                    />
                    <SecondaryButton disabled={!newComment.trim()} onClick={submitComment}>Post</SecondaryButton>
                  </div>
                </div>
              </div>
            </SectionCard>
          )}
        </div>
      </div>
    </div>
  );
}
