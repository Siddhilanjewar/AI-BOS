import { useState } from "react";
import { apiClient } from "../api/client";
import { useProjectData } from "../hooks/useProjectData";
import { Loading, ErrorState, SectionCard, ProjectRequiredNotice, StatusBadge, Field, TextInput, SelectInput, PrimaryButton, SecondaryButton } from "../components/ui";
import type { DependencyGraph, WhatIfResult } from "../api/types";

const DEP_TYPES = ["FS", "SS", "FF", "SF"];

interface HourOverrideRow { taskCode: string; hours: string }
interface AddDependencyRow { predecessor: string; successor: string; type: string; lag: string }

export default function WhatIfPage() {
  const { data: graph, loading, error, selectedProjectId } = useProjectData<DependencyGraph>(
    (id) => `/api/projects/${id}/dependency-graph`
  );

  const [overrides, setOverrides] = useState<HourOverrideRow[]>([]);
  const [excluded, setExcluded] = useState<Set<string>>(new Set());
  const [addRows, setAddRows] = useState<AddDependencyRow[]>([]);
  const [removedDepIds, setRemovedDepIds] = useState<Set<number>>(new Set());
  const [startDateOverride, setStartDateOverride] = useState("");

  const [running, setRunning] = useState(false);
  const [result, setResult] = useState<WhatIfResult | null>(null);
  const [simError, setSimError] = useState<string | null>(null);

  if (selectedProjectId === null) return <ProjectRequiredNotice />;
  if (loading) return <Loading label="Loading tasks..." />;
  if (error) return <ErrorState message={error} />;

  const nodes = graph?.nodes ?? [];
  const edges = graph?.edges ?? [];

  function toggleExcluded(code: string) {
    setExcluded((prev) => {
      const next = new Set(prev);
      if (next.has(code)) next.delete(code); else next.add(code);
      return next;
    });
  }

  function toggleRemoved(id: number) {
    setRemovedDepIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id); else next.add(id);
      return next;
    });
  }

  async function runSimulation() {
    setRunning(true);
    setSimError(null);
    setResult(null);
    try {
      const task_hour_overrides: Record<string, number> = {};
      for (const row of overrides) {
        if (row.taskCode && row.hours) task_hour_overrides[row.taskCode] = Number(row.hours);
      }
      const add_dependencies = addRows
        .filter((r) => r.predecessor && r.successor)
        .map((r) => ({
          predecessor_task_code: r.predecessor, successor_task_code: r.successor,
          dependency_type: r.type, lag_hours: Number(r.lag) || 0,
        }));

      const res = await apiClient.post<WhatIfResult>(`/api/projects/${selectedProjectId}/what-if`, {
        task_hour_overrides,
        exclude_task_codes: Array.from(excluded),
        add_dependencies,
        remove_dependency_ids: Array.from(removedDepIds),
        project_start_date_override: startDateOverride || null,
      });
      setResult(res.data);
    } catch (e: any) {
      const detail = e?.response?.data?.detail;
      setSimError(typeof detail === "string" ? detail : detail?.message ?? "Simulation failed.");
    } finally {
      setRunning(false);
    }
  }

  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="text-xl font-semibold">What-If Simulation</h1>
        <p className="text-sm text-[var(--color-text-muted)]">
          Runs a hypothetical scenario through the scheduler and critical path engine without touching the
          database, then diffs it against the current schedule.
        </p>
      </div>

      <SectionCard title="Task Duration Overrides">
        {overrides.map((row, i) => (
          <div key={i} className="mb-2 flex items-center gap-2">
            <SelectInput
              value={row.taskCode}
              onChange={(e) => setOverrides(overrides.map((r, j) => (j === i ? { ...r, taskCode: e.target.value } : r)))}
            >
              <option value="">Select task</option>
              {nodes.map((n) => <option key={n.id} value={n.task_code}>{n.task_code} — {n.name}</option>)}
            </SelectInput>
            <TextInput
              type="number" min="0" className="w-32" placeholder="hours"
              value={row.hours}
              onChange={(e) => setOverrides(overrides.map((r, j) => (j === i ? { ...r, hours: e.target.value } : r)))}
            />
            <SecondaryButton onClick={() => setOverrides(overrides.filter((_, j) => j !== i))}>Remove</SecondaryButton>
          </div>
        ))}
        <SecondaryButton onClick={() => setOverrides([...overrides, { taskCode: "", hours: "" }])}>+ Add Override</SecondaryButton>
      </SectionCard>

      <SectionCard title="Exclude Tasks" description="Removed from the simulation entirely, along with any dependency touching them.">
        <div className="flex flex-wrap gap-3">
          {nodes.map((n) => (
            <label key={n.id} className="flex items-center gap-1.5 text-xs">
              <input type="checkbox" checked={excluded.has(n.task_code)} onChange={() => toggleExcluded(n.task_code)} />
              {n.task_code} — {n.name}
            </label>
          ))}
          {nodes.length === 0 && <p className="text-xs text-[var(--color-text-muted)]">No tasks yet.</p>}
        </div>
      </SectionCard>

      <SectionCard title="Add Dependencies (hypothetical)">
        {addRows.map((row, i) => (
          <div key={i} className="mb-2 flex items-center gap-2">
            <SelectInput value={row.predecessor} onChange={(e) => setAddRows(addRows.map((r, j) => (j === i ? { ...r, predecessor: e.target.value } : r)))}>
              <option value="">Predecessor</option>
              {nodes.map((n) => <option key={n.id} value={n.task_code}>{n.task_code}</option>)}
            </SelectInput>
            <SelectInput value={row.successor} onChange={(e) => setAddRows(addRows.map((r, j) => (j === i ? { ...r, successor: e.target.value } : r)))}>
              <option value="">Successor</option>
              {nodes.map((n) => <option key={n.id} value={n.task_code}>{n.task_code}</option>)}
            </SelectInput>
            <SelectInput value={row.type} onChange={(e) => setAddRows(addRows.map((r, j) => (j === i ? { ...r, type: e.target.value } : r)))}>
              {DEP_TYPES.map((t) => <option key={t} value={t}>{t}</option>)}
            </SelectInput>
            <TextInput type="number" min="0" className="w-24" placeholder="lag h" value={row.lag} onChange={(e) => setAddRows(addRows.map((r, j) => (j === i ? { ...r, lag: e.target.value } : r)))} />
            <SecondaryButton onClick={() => setAddRows(addRows.filter((_, j) => j !== i))}>Remove</SecondaryButton>
          </div>
        ))}
        <SecondaryButton onClick={() => setAddRows([...addRows, { predecessor: "", successor: "", type: "FS", lag: "0" }])}>+ Add Dependency</SecondaryButton>
      </SectionCard>

      <SectionCard title="Remove Dependencies (hypothetical)">
        <div className="flex flex-col gap-1.5">
          {edges.map((e) => {
            const from = nodes.find((n) => n.id === e.predecessor_task_id);
            const to = nodes.find((n) => n.id === e.successor_task_id);
            return (
              <label key={e.id} className="flex items-center gap-1.5 text-xs">
                <input type="checkbox" checked={removedDepIds.has(e.id)} onChange={() => toggleRemoved(e.id)} />
                {from?.task_code ?? e.predecessor_task_id} → {to?.task_code ?? e.successor_task_id} ({e.dependency_type})
              </label>
            );
          })}
          {edges.length === 0 && <p className="text-xs text-[var(--color-text-muted)]">No dependencies yet.</p>}
        </div>
      </SectionCard>

      <SectionCard title="Project Start Date Override">
        <Field label="New start date (optional)">
          <TextInput type="date" value={startDateOverride} onChange={(e) => setStartDateOverride(e.target.value)} />
        </Field>
      </SectionCard>

      <PrimaryButton disabled={running} onClick={runSimulation} className="self-start">
        {running ? "Simulating..." : "Run Simulation"}
      </PrimaryButton>

      {simError && <ErrorState message={simError} />}

      {result && (
        <SectionCard title="Result">
          <p className="mb-3 text-sm">
            Planned end: <strong>{result.current_planned_end_date ?? "—"}</strong> →{" "}
            <strong>{result.hypothetical_planned_end_date}</strong>
          </p>
          <div className="mb-4 grid grid-cols-1 gap-3 md:grid-cols-2 text-xs">
            <div>
              <p className="mb-1 font-semibold text-[var(--color-text-muted)]">Current Critical Path</p>
              <div className="flex flex-wrap gap-1">
                {result.current_critical_path.length > 0
                  ? result.current_critical_path.map((c) => <span key={c} className="badge bg-slate-100 text-slate-600">{c}</span>)
                  : <span className="text-[var(--color-text-muted)]">none</span>}
              </div>
            </div>
            <div>
              <p className="mb-1 font-semibold text-[var(--color-text-muted)]">Hypothetical Critical Path</p>
              <div className="flex flex-wrap gap-1">
                {result.hypothetical_critical_path.length > 0
                  ? result.hypothetical_critical_path.map((c) => <span key={c} className="badge bg-rose-100 text-rose-700">{c}</span>)
                  : <span className="text-[var(--color-text-muted)]">none</span>}
              </div>
            </div>
          </div>
          <table className="data-table">
            <thead><tr><th>Task</th><th>Old Dates</th><th>New Dates</th><th>Shift (days)</th><th>Direction</th><th>Critical</th></tr></thead>
            <tbody>
              {result.impacts.map((i) => (
                <tr key={i.task_id}>
                  <td>{i.task_code}</td>
                  <td className="text-xs">{i.old_planned_start ?? "—"} → {i.old_planned_end ?? "—"}</td>
                  <td className="text-xs">{i.new_planned_start ?? "—"} → {i.new_planned_end ?? "—"}</td>
                  <td>{i.shift_working_days ?? "—"}</td>
                  <td><StatusBadge status={i.direction} /></td>
                  <td>{i.is_critical ? "Yes" : "No"}</td>
                </tr>
              ))}
              {result.impacts.length === 0 && <tr><td colSpan={6} className="text-center text-[var(--color-text-muted)]">Nothing shifted under this scenario.</td></tr>}
            </tbody>
          </table>
        </SectionCard>
      )}
    </div>
  );
}
