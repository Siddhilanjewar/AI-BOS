import { useState } from "react";
import { useProjectData } from "../hooks/useProjectData";
import { Loading, ErrorState, StatusBadge, ConfidenceBar, ProjectRequiredNotice } from "../components/ui";
import { AGENT_PIPELINE_ORDER } from "../api/types";
import type { AgentRun } from "../api/types";

export default function AgentActivityPage() {
  const { data, loading, error, selectedProjectId } = useProjectData<AgentRun[]>(
    (id) => `/api/projects/${id}/agent-runs`,
    { pollMs: 2000 }
  );
  const [expanded, setExpanded] = useState<number | null>(null);

  if (selectedProjectId === null) return <ProjectRequiredNotice />;
  if (loading) return <Loading label="Loading agent activity..." />;
  if (error) return <ErrorState message={error} />;

  const runs = data ?? [];
  const byName = new Map(runs.map((r) => [r.agent_name, r]));

  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="text-xl font-semibold">AI Agent Activity</h1>
        <p className="text-sm text-[var(--color-text-muted)]">
          Real-time multi-agent workflow. Each node executes independently, queries live data, and persists its
          decision, evidence, confidence and execution time.
        </p>
      </div>

      <div className="flex flex-col">
        {AGENT_PIPELINE_ORDER.map((name, idx) => {
          const run = byName.get(name);
          const status = run?.status ?? "PENDING";
          const isOpen = expanded === idx;
          return (
            <div key={name} className="flex gap-3">
              <div className="flex flex-col items-center">
                <div
                  className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-full text-xs font-bold ${
                    status === "COMPLETED"
                      ? "bg-emerald-500 text-white"
                      : status === "RUNNING"
                      ? "bg-blue-500 text-white animate-pulse"
                      : status === "FAILED"
                      ? "bg-rose-500 text-white"
                      : "bg-slate-200 text-slate-500"
                  }`}
                >
                  {idx + 1}
                </div>
                {idx < AGENT_PIPELINE_ORDER.length - 1 && <div className="w-px flex-1 bg-[var(--color-border)]" />}
              </div>
              <div className="card mb-4 flex-1 cursor-pointer p-4" onClick={() => setExpanded(isOpen ? null : idx)}>
                <div className="flex items-center justify-between">
                  <div>
                    <p className="font-medium">{name}</p>
                    {run?.decision && <p className="text-sm text-[var(--color-text-muted)]">{run.decision}</p>}
                  </div>
                  <div className="flex items-center gap-3">
                    {run?.confidence != null && <ConfidenceBar value={run.confidence} />}
                    {run?.execution_time_ms != null && (
                      <span className="text-xs text-[var(--color-text-muted)]">{run.execution_time_ms}ms</span>
                    )}
                    <StatusBadge status={status} />
                  </div>
                </div>
                {isOpen && run && (
                  <div className="mt-3 grid grid-cols-1 gap-3 border-t border-[var(--color-border)] pt-3 text-xs md:grid-cols-3">
                    <div>
                      <p className="mb-1 font-semibold text-[var(--color-text-muted)]">Input</p>
                      <pre className="max-h-48 overflow-auto rounded-lg bg-slate-50 p-2">{JSON.stringify(run.input_json, null, 2)}</pre>
                    </div>
                    <div>
                      <p className="mb-1 font-semibold text-[var(--color-text-muted)]">Output</p>
                      <pre className="max-h-48 overflow-auto rounded-lg bg-slate-50 p-2">{JSON.stringify(run.output_json, null, 2)}</pre>
                    </div>
                    <div>
                      <p className="mb-1 font-semibold text-[var(--color-text-muted)]">Evidence</p>
                      <pre className="max-h-48 overflow-auto rounded-lg bg-slate-50 p-2">{JSON.stringify(run.evidence_json, null, 2)}</pre>
                    </div>
                  </div>
                )}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
