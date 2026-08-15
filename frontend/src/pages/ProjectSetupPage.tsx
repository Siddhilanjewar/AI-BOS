import { useState } from "react";
import { apiClient } from "../api/client";
import { useProjects } from "../store/project";
import { SectionCard, ErrorState, TextInput, TextArea, Field, PrimaryButton, StatusBadge } from "../components/ui";
import type { WbsGenerateResult } from "../api/types";

export default function ProjectSetupPage() {
  const { projects, selectedProjectId, setSelectedProjectId, refreshProjects } = useProjects();
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState<string | null>(null);

  const [wbsRunning, setWbsRunning] = useState(false);
  const [wbsResult, setWbsResult] = useState<WbsGenerateResult | null>(null);
  const [wbsError, setWbsError] = useState<string | null>(null);
  const [force, setForce] = useState(false);

  const selectedProject = projects.find((p) => p.id === selectedProjectId) ?? null;

  async function handleCreate() {
    if (!name.trim()) return;
    setCreating(true);
    setCreateError(null);
    try {
      const res = await apiClient.post("/api/projects", {
        name: name.trim(),
        description,
        start_date: startDate || null,
        end_date: endDate || null,
      });
      await refreshProjects();
      setSelectedProjectId(res.data.id);
      setName("");
      setDescription("");
      setStartDate("");
      setEndDate("");
    } catch (e: any) {
      setCreateError(e?.response?.data?.detail ?? "Failed to create project.");
    } finally {
      setCreating(false);
    }
  }

  async function handleGenerateWbs() {
    if (!selectedProjectId) return;
    setWbsRunning(true);
    setWbsError(null);
    setWbsResult(null);
    try {
      const res = await apiClient.post<WbsGenerateResult>(
        `/api/projects/${selectedProjectId}/wbs/generate`,
        undefined,
        { params: { force } }
      );
      setWbsResult(res.data);
    } catch (e: any) {
      const detail = e?.response?.data?.detail;
      setWbsError(typeof detail === "string" ? detail : detail?.message ?? "WBS generation failed.");
    } finally {
      setWbsRunning(false);
    }
  }

  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="text-xl font-semibold">Project Setup</h1>
        <p className="text-sm text-[var(--color-text-muted)]">
          Create a project for the task-based execution flow -- no proposal PDF required -- or generate a
          Work Breakdown Structure for the currently selected project.
        </p>
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <SectionCard
          title="New Project"
          description="Build the WBS manually afterward (WBS & Tasks page) or generate one here if this project already has extracted requirements from the Upload flow."
        >
          {createError && (
            <div className="mb-3">
              <ErrorState message={createError} />
            </div>
          )}
          <div className="flex flex-col gap-3">
            <Field label="Name">
              <TextInput value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. Customer Portal Revamp" />
            </Field>
            <Field label="Description">
              <TextArea rows={3} value={description} onChange={(e) => setDescription(e.target.value)} />
            </Field>
            <div className="grid grid-cols-2 gap-3">
              <Field label="Start date">
                <TextInput type="date" value={startDate} onChange={(e) => setStartDate(e.target.value)} />
              </Field>
              <Field label="End date">
                <TextInput type="date" value={endDate} onChange={(e) => setEndDate(e.target.value)} />
              </Field>
            </div>
            <PrimaryButton disabled={!name.trim() || creating} onClick={handleCreate}>
              {creating ? "Creating..." : "Create Project"}
            </PrimaryButton>
          </div>
        </SectionCard>

        <SectionCard title="Selected Project" description="Choose a project from the dropdown in the top bar to see it here.">
          {!selectedProject && <p className="text-sm text-[var(--color-text-muted)]">No project selected.</p>}
          {selectedProject && (
            <div className="flex flex-col gap-4 text-sm">
              <div>
                <p className="font-medium">{selectedProject.name}</p>
                <p className="text-xs text-[var(--color-text-muted)]">{selectedProject.description || "No description."}</p>
                <div className="mt-2 flex items-center gap-2">
                  <StatusBadge status={selectedProject.status} />
                  <span className="text-xs text-[var(--color-text-muted)]">
                    {selectedProject.start_date ?? "no start date"} → {selectedProject.end_date ?? "no end date"}
                  </span>
                </div>
              </div>

              <div className="border-t border-[var(--color-border)] pt-4">
                <p className="mb-2 text-xs font-semibold text-[var(--color-text-muted)]">Generate WBS</p>
                <label className="mb-3 flex items-center gap-2 text-xs">
                  <input type="checkbox" checked={force} onChange={(e) => setForce(e.target.checked)} />
                  Force regenerate (deletes existing milestones/tasks first)
                </label>
                <PrimaryButton disabled={wbsRunning} onClick={handleGenerateWbs}>
                  {wbsRunning ? "Generating..." : "Generate WBS from Requirements"}
                </PrimaryButton>
                {wbsError && (
                  <div className="mt-3">
                    <ErrorState message={wbsError} />
                  </div>
                )}
                {wbsResult && (
                  <p className="mt-3 text-xs text-emerald-700">
                    Created {wbsResult.milestones} milestone(s), {wbsResult.tasks} task(s)
                    {wbsResult.dependencies !== null ? `, ${wbsResult.dependencies} dependency(ies)` : ""}.
                  </p>
                )}
              </div>
            </div>
          )}
        </SectionCard>
      </div>
    </div>
  );
}
