import { useMemo, useState } from "react";
import { apiClient } from "../api/client";
import { useProjectData } from "../hooks/useProjectData";
import { Loading, ErrorState, SectionCard, ProjectRequiredNotice, Field, SelectInput, TextInput, PrimaryButton, SecondaryButton } from "../components/ui";
import type { DependencyGraph } from "../api/types";

const DEP_TYPES = ["FS", "SS", "FF", "SF"];
const COLUMN_WIDTH = 210;
const ROW_HEIGHT = 64;
const NODE_WIDTH = 170;
const NODE_HEIGHT = 42;

interface LayoutNode {
  id: number;
  task_code: string;
  name: string;
  status: string;
  is_critical: boolean;
  x: number;
  y: number;
}

function layoutGraph(graph: DependencyGraph): { nodes: LayoutNode[]; width: number; height: number } {
  const inDegree = new Map<number, number>();
  const adj = new Map<number, number[]>();
  const layer = new Map<number, number>();
  graph.nodes.forEach((n) => { inDegree.set(n.id, 0); adj.set(n.id, []); });
  graph.edges.forEach((e) => {
    inDegree.set(e.successor_task_id, (inDegree.get(e.successor_task_id) ?? 0) + 1);
    adj.get(e.predecessor_task_id)?.push(e.successor_task_id);
  });

  const queue: number[] = [];
  graph.nodes.forEach((n) => {
    if ((inDegree.get(n.id) ?? 0) === 0) {
      queue.push(n.id);
      layer.set(n.id, 0);
    }
  });
  let i = 0;
  while (i < queue.length) {
    const node = queue[i++];
    for (const next of adj.get(node) ?? []) {
      const candidate = (layer.get(node) ?? 0) + 1;
      if ((layer.get(next) ?? -1) < candidate) layer.set(next, candidate);
      const deg = (inDegree.get(next) ?? 0) - 1;
      inDegree.set(next, deg);
      if (deg === 0) queue.push(next);
    }
  }
  graph.nodes.forEach((n) => { if (!layer.has(n.id)) layer.set(n.id, 0); });

  const byLayer = new Map<number, typeof graph.nodes>();
  graph.nodes.forEach((n) => {
    const l = layer.get(n.id) ?? 0;
    if (!byLayer.has(l)) byLayer.set(l, []);
    byLayer.get(l)!.push(n);
  });

  const nodes: LayoutNode[] = [];
  let maxRows = 1;
  let maxLayer = 0;
  byLayer.forEach((group, l) => {
    maxLayer = Math.max(maxLayer, l);
    maxRows = Math.max(maxRows, group.length);
    group
      .slice()
      .sort((a, b) => a.task_code.localeCompare(b.task_code))
      .forEach((n, idx) => {
        nodes.push({ ...n, x: l * COLUMN_WIDTH + 20, y: idx * ROW_HEIGHT + 20 });
      });
  });

  return { nodes, width: (maxLayer + 1) * COLUMN_WIDTH + 40, height: maxRows * ROW_HEIGHT + 40 };
}

export default function DependencyGraphPage() {
  const { data, loading, error, selectedProjectId, refetch } = useProjectData<DependencyGraph>(
    (id) => `/api/projects/${id}/dependency-graph`
  );

  const [predId, setPredId] = useState<number | "">("");
  const [succId, setSuccId] = useState<number | "">("");
  const [depType, setDepType] = useState("FS");
  const [lagHours, setLagHours] = useState("0");
  const [formError, setFormError] = useState<string | null>(null);

  const layout = useMemo(() => (data ? layoutGraph(data) : null), [data]);

  if (selectedProjectId === null) return <ProjectRequiredNotice />;
  if (loading) return <Loading label="Loading dependency graph..." />;
  if (error) return <ErrorState message={error} />;
  if (!data) return <ErrorState message="Failed to load dependency graph." />;

  const nodeById = new Map(layout!.nodes.map((n) => [n.id, n]));

  async function addDependency() {
    if (!predId || !succId) return;
    setFormError(null);
    try {
      await apiClient.post("/api/task-dependencies", {
        predecessor_task_id: predId, successor_task_id: succId,
        dependency_type: depType, lag_hours: Number(lagHours) || 0,
      });
      setPredId("");
      setSuccId("");
      setLagHours("0");
      await refetch();
    } catch (e: any) {
      setFormError(e?.response?.data?.detail ?? "Failed to add dependency.");
    }
  }

  async function removeDependency(id: number) {
    await apiClient.delete(`/api/task-dependencies/${id}`);
    await refetch();
  }

  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="text-xl font-semibold">Dependency Graph</h1>
        <p className="text-sm text-[var(--color-text-muted)]">
          Tasks laid out by dependency depth (topological layer). Rose border = on the critical path.
        </p>
      </div>

      <SectionCard title="Graph">
        {data.nodes.length === 0 ? (
          <p className="text-sm text-[var(--color-text-muted)]">No tasks yet — add some in WBS & Tasks.</p>
        ) : (
          <div className="overflow-auto">
            <svg width={layout!.width} height={layout!.height} className="min-w-full">
              <defs>
                <marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
                  <path d="M0,0 L10,5 L0,10 z" fill="#94a3b8" />
                </marker>
              </defs>
              {data.edges.map((e) => {
                const from = nodeById.get(e.predecessor_task_id);
                const to = nodeById.get(e.successor_task_id);
                if (!from || !to) return null;
                const x1 = from.x + NODE_WIDTH;
                const y1 = from.y + NODE_HEIGHT / 2;
                const x2 = to.x;
                const y2 = to.y + NODE_HEIGHT / 2;
                const midX = (x1 + x2) / 2;
                return (
                  <g key={e.id}>
                    <path
                      d={`M${x1},${y1} C${midX},${y1} ${midX},${y2} ${x2},${y2}`}
                      fill="none" stroke="#94a3b8" strokeWidth={1.5} markerEnd="url(#arrow)"
                    />
                    {e.dependency_type !== "FS" && (
                      <text x={midX} y={(y1 + y2) / 2 - 4} fontSize={10} fill="#64748b" textAnchor="middle">
                        {e.dependency_type}
                      </text>
                    )}
                  </g>
                );
              })}
              {layout!.nodes.map((n) => (
                <g key={n.id}>
                  <rect
                    x={n.x} y={n.y} width={NODE_WIDTH} height={NODE_HEIGHT} rx={8}
                    fill={n.is_critical ? "#fff1f2" : "#eef2ff"}
                    stroke={n.is_critical ? "#e11d48" : "#6366f1"}
                    strokeWidth={1.5}
                  />
                  <text x={n.x + 10} y={n.y + 17} fontSize={11} fontWeight={600} fill="#1c2130">
                    {n.task_code}
                  </text>
                  <text x={n.x + 10} y={n.y + 32} fontSize={10} fill="#656d7e">
                    {n.name.length > 22 ? `${n.name.slice(0, 22)}…` : n.name}
                  </text>
                </g>
              ))}
            </svg>
          </div>
        )}
      </SectionCard>

      <SectionCard title="Add Dependency">
        {formError && <div className="mb-3"><ErrorState message={formError} /></div>}
        <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
          <Field label="Predecessor">
            <SelectInput value={predId} onChange={(e) => setPredId(e.target.value ? Number(e.target.value) : "")}>
              <option value="">Select task</option>
              {data.nodes.map((n) => <option key={n.id} value={n.id}>{n.task_code} — {n.name}</option>)}
            </SelectInput>
          </Field>
          <Field label="Successor">
            <SelectInput value={succId} onChange={(e) => setSuccId(e.target.value ? Number(e.target.value) : "")}>
              <option value="">Select task</option>
              {data.nodes.map((n) => <option key={n.id} value={n.id}>{n.task_code} — {n.name}</option>)}
            </SelectInput>
          </Field>
          <Field label="Type">
            <SelectInput value={depType} onChange={(e) => setDepType(e.target.value)}>
              {DEP_TYPES.map((t) => <option key={t} value={t}>{t}</option>)}
            </SelectInput>
          </Field>
          <Field label="Lag hours">
            <TextInput type="number" min="0" value={lagHours} onChange={(e) => setLagHours(e.target.value)} />
          </Field>
          <div className="flex items-end">
            <PrimaryButton disabled={!predId || !succId} onClick={addDependency}>Add</PrimaryButton>
          </div>
        </div>
      </SectionCard>

      <SectionCard title="Dependencies">
        <table className="data-table">
          <thead>
            <tr><th>Predecessor</th><th>Successor</th><th>Type</th><th>Lag (h)</th><th></th></tr>
          </thead>
          <tbody>
            {data.edges.map((e) => {
              const from = nodeById.get(e.predecessor_task_id);
              const to = nodeById.get(e.successor_task_id);
              return (
                <tr key={e.id}>
                  <td>{from ? `${from.task_code} — ${from.name}` : e.predecessor_task_id}</td>
                  <td>{to ? `${to.task_code} — ${to.name}` : e.successor_task_id}</td>
                  <td>{e.dependency_type}</td>
                  <td>{e.lag_hours}</td>
                  <td className="text-right"><SecondaryButton onClick={() => removeDependency(e.id)}>Delete</SecondaryButton></td>
                </tr>
              );
            })}
            {data.edges.length === 0 && (
              <tr><td colSpan={5} className="text-center text-[var(--color-text-muted)]">No dependencies yet.</td></tr>
            )}
          </tbody>
        </table>
      </SectionCard>
    </div>
  );
}
