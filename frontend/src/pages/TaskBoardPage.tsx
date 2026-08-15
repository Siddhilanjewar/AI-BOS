import { useState } from "react";
import { apiClient } from "../api/client";
import { useProjectData } from "../hooks/useProjectData";
import { Loading, ErrorState, SectionCard, ProjectRequiredNotice, StatusBadge, SelectInput, TextInput, SecondaryButton } from "../components/ui";
import type { ProjectTaskRow, TaskAssignmentRow, TaskCommentRow } from "../api/types";

const COLUMNS = ["NOT_STARTED", "READY", "IN_PROGRESS", "BLOCKED", "AT_RISK", "DELAYED", "COMPLETED"];
const ALL_STATUSES = [...COLUMNS, "CANCELLED"];

export default function TaskBoardPage() {
  const { data: tasks, loading, error, selectedProjectId, refetch } = useProjectData<ProjectTaskRow[]>(
    (id) => `/api/projects/${id}/tasks`
  );

  const [selectedTaskId, setSelectedTaskId] = useState<number | null>(null);
  const [assignments, setAssignments] = useState<TaskAssignmentRow[] | null>(null);
  const [comments, setComments] = useState<TaskCommentRow[] | null>(null);
  const [newComment, setNewComment] = useState("");

  if (selectedProjectId === null) return <ProjectRequiredNotice />;
  if (loading) return <Loading label="Loading task board..." />;
  if (error) return <ErrorState message={error} />;

  const taskList = tasks ?? [];
  const selectedTask = taskList.find((t) => t.id === selectedTaskId) ?? null;

  async function changeStatus(taskId: number, status: string) {
    await apiClient.patch(`/api/tasks/${taskId}`, { status });
    await refetch();
  }

  async function openDetail(id: number) {
    setSelectedTaskId(id);
    setAssignments(null);
    setComments(null);
    const [aRes, cRes] = await Promise.all([
      apiClient.get<TaskAssignmentRow[]>(`/api/tasks/${id}/assignments`),
      apiClient.get<TaskCommentRow[]>(`/api/tasks/${id}/comments`),
    ]);
    setAssignments(aRes.data);
    setComments(cRes.data);
  }

  async function submitComment() {
    if (!selectedTaskId || !newComment.trim()) return;
    await apiClient.post(`/api/tasks/${selectedTaskId}/comments`, { comment: newComment.trim() });
    setNewComment("");
    const res = await apiClient.get<TaskCommentRow[]>(`/api/tasks/${selectedTaskId}/comments`);
    setComments(res.data);
  }

  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="text-xl font-semibold">Task Board</h1>
        <p className="text-sm text-[var(--color-text-muted)]">
          Drag-free Kanban — change a card's status directly, or click it to see assignments and comments.
        </p>
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-4">
        <div className="lg:col-span-3">
          <div className="flex gap-3 overflow-x-auto pb-2">
            {COLUMNS.map((col) => {
              const colTasks = taskList.filter((t) => t.status === col);
              return (
                <div key={col} className="card w-64 shrink-0 p-3">
                  <div className="mb-2 flex items-center justify-between">
                    <StatusBadge status={col} />
                    <span className="text-xs text-[var(--color-text-muted)]">{colTasks.length}</span>
                  </div>
                  <div className="flex flex-col gap-2">
                    {colTasks.map((t) => (
                      <div
                        key={t.id}
                        role="button" tabIndex={0}
                        aria-label={`Open ${t.task_code} details`}
                        onClick={() => openDetail(t.id)}
                        onKeyDown={(e) => e.key === "Enter" && openDetail(t.id)}
                        className={`cursor-pointer rounded-lg border p-2 text-xs hover:border-indigo-400 ${
                          selectedTaskId === t.id ? "border-indigo-400 bg-indigo-50" : "border-[var(--color-border)]"
                        }`}
                      >
                        <p className="font-mono text-[10px] text-[var(--color-text-muted)]">{t.task_code}</p>
                        <p className="font-medium">{t.name}</p>
                        <div className="mt-1 flex items-center justify-between gap-1">
                          <StatusBadge status={t.priority} />
                          {t.is_critical && <StatusBadge status="CRITICAL" />}
                        </div>
                        <SelectInput
                          className="mt-2 w-full text-[11px]"
                          value={t.status}
                          onClick={(e) => e.stopPropagation()}
                          onChange={(e) => changeStatus(t.id, e.target.value)}
                        >
                          {ALL_STATUSES.map((s) => <option key={s} value={s}>{s}</option>)}
                        </SelectInput>
                      </div>
                    ))}
                    {colTasks.length === 0 && <p className="text-center text-[10px] text-[var(--color-text-muted)]">Empty</p>}
                  </div>
                </div>
              );
            })}
          </div>
        </div>

        <div>
          {!selectedTask && (
            <SectionCard title="Task Detail" description="Click a card to see assignments and comments.">
              <p className="text-sm text-[var(--color-text-muted)]">No task selected.</p>
            </SectionCard>
          )}
          {selectedTask && (
            <SectionCard title={`${selectedTask.task_code} — ${selectedTask.name}`}>
              <div className="flex flex-col gap-4 text-sm">
                <div>
                  <p className="mb-1 text-xs font-semibold text-[var(--color-text-muted)]">Assignments</p>
                  {assignments === null && <p className="text-[var(--color-text-muted)]">Loading...</p>}
                  {assignments?.map((a) => (
                    <div key={a.id} className="mb-1.5 flex items-center justify-between text-xs">
                      <span>
                        {a.employee_id} {a.is_primary && <span className="text-indigo-600">(primary)</span>}
                        {a.is_backup && <span className="text-[var(--color-text-muted)]"> (backup)</span>}
                        {a.is_alternative && <span className="text-[var(--color-text-muted)]"> (alt)</span>}
                      </span>
                      <StatusBadge status={a.status} />
                    </div>
                  ))}
                  {assignments?.length === 0 && <p className="text-xs text-[var(--color-text-muted)]">No one assigned yet.</p>}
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
                    <TextInput className="flex-1" value={newComment} onChange={(e) => setNewComment(e.target.value)} placeholder="Add a comment..." />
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
