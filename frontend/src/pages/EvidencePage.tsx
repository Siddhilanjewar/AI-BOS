import { useEffect, useState } from "react";
import { apiClient } from "../api/client";
import { useProjects } from "../store/project";
import { Loading, ErrorState, SectionCard, ProjectRequiredNotice } from "../components/ui";
import type { EmployeeSummary } from "../api/types";

interface EvidenceHit {
  id: string;
  document: string;
  metadata: Record<string, unknown>;
  similarity: number | null;
}

interface EvidenceResponse {
  proposal_evidence: EvidenceHit[];
  skill_evidence?: EvidenceHit[];
  history_evidence?: EvidenceHit[];
}

function HitList({ hits }: { hits: EvidenceHit[] | undefined }) {
  if (!hits || hits.length === 0) return <p className="text-sm text-[var(--color-text-muted)]">No evidence retrieved.</p>;
  return (
    <div className="flex flex-col gap-2">
      {hits.map((h) => (
        <div key={h.id} className="rounded-lg bg-slate-50 p-3 text-sm">
          <p>{h.document}</p>
          {h.similarity != null && (
            <p className="mt-1 text-xs text-[var(--color-text-muted)]">Similarity: {(h.similarity * 100).toFixed(1)}%</p>
          )}
        </div>
      ))}
    </div>
  );
}

export default function EvidencePage() {
  const { selectedProjectId } = useProjects();
  const [employees, setEmployees] = useState<EmployeeSummary[]>([]);
  const [employeeId, setEmployeeId] = useState("");
  const [query, setQuery] = useState("");
  const [result, setResult] = useState<EvidenceResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    apiClient.get<EmployeeSummary[]>("/api/employees").then((res) => setEmployees(res.data));
  }, []);

  async function search() {
    if (selectedProjectId === null) return;
    setLoading(true);
    setError(null);
    try {
      const res = await apiClient.get<EvidenceResponse>(`/api/projects/${selectedProjectId}/evidence`, {
        params: { employee_id: employeeId || undefined, query: query || undefined },
      });
      setResult(res.data);
    } catch {
      setError("Failed to retrieve evidence.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    if (selectedProjectId !== null) search();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedProjectId]);

  if (selectedProjectId === null) return <ProjectRequiredNotice />;

  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="text-xl font-semibold">Evidence</h1>
        <p className="text-sm text-[var(--color-text-muted)]">
          RAG-retrieved evidence backing every recommendation: proposal excerpts and employee skill/history records.
        </p>
      </div>

      <SectionCard title="Search Evidence">
        <div className="flex flex-wrap items-end gap-3">
          <div>
            <label className="mb-1 block text-xs font-medium text-[var(--color-text-muted)]">Employee (optional)</label>
            <select
              className="rounded-lg border border-[var(--color-border)] px-3 py-2 text-sm"
              value={employeeId}
              onChange={(e) => setEmployeeId(e.target.value)}
            >
              <option value="">All / none</option>
              {employees.map((e) => (
                <option key={e.id} value={e.id}>{e.id} — {e.name}</option>
              ))}
            </select>
          </div>
          <div className="flex-1">
            <label className="mb-1 block text-xs font-medium text-[var(--color-text-muted)]">Query</label>
            <input
              className="w-full rounded-lg border border-[var(--color-border)] px-3 py-2 text-sm"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="e.g. REST API development experience"
            />
          </div>
          <button onClick={search} className="rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-700">
            Search
          </button>
        </div>
      </SectionCard>

      {loading && <Loading label="Retrieving evidence..." />}
      {error && <ErrorState message={error} />}

      {result && !loading && (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
          <SectionCard title="Proposal Evidence"><HitList hits={result.proposal_evidence} /></SectionCard>
          <SectionCard title="Employee Skill Evidence"><HitList hits={result.skill_evidence} /></SectionCard>
          <SectionCard title="Employee History Evidence"><HitList hits={result.history_evidence} /></SectionCard>
        </div>
      )}
    </div>
  );
}
