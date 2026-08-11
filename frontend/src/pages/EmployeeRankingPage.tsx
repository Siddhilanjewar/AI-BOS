import { useProjectData } from "../hooks/useProjectData";
import { Loading, ErrorState, SectionCard, ProjectRequiredNotice } from "../components/ui";
import type { AgentRun } from "../api/types";

interface RankingEntry {
  employee_id: string;
  final_score: number;
  rank: number;
  tie_break_reason: string | null;
}

interface RecommendationOutput {
  primary: string | null;
  backup: string | null;
  alternative: string | null;
  ranking: RankingEntry[];
  explanation?: {
    why_primary_selected: string[];
    why_backup_selected: string;
    why_alternative_selected: string;
    why_others_rejected: { employee_id: string; reason: string }[];
  };
}

function roleBadge(employeeId: string, rec: RecommendationOutput) {
  if (employeeId === rec.primary) return <span className="badge bg-indigo-100 text-indigo-700">PRIMARY</span>;
  if (employeeId === rec.backup) return <span className="badge bg-sky-100 text-sky-700">BACKUP</span>;
  if (employeeId === rec.alternative) return <span className="badge bg-slate-100 text-slate-600">ALTERNATIVE</span>;
  return null;
}

export default function EmployeeRankingPage() {
  const { data, loading, error, selectedProjectId } = useProjectData<AgentRun>(
    (id) => `/api/projects/${id}/agent-output/${encodeURIComponent("Recommendation Agent")}`
  );

  if (selectedProjectId === null) return <ProjectRequiredNotice />;
  if (loading) return <Loading label="Loading employee ranking..." />;
  if (error) return <ErrorState message={error} />;
  if (!data) return <ErrorState message="Recommendation Agent has not run for this project yet." />;

  const rec = (data.output_json ?? {}) as RecommendationOutput;

  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="text-xl font-semibold">Employee Ranking</h1>
        <p className="text-sm text-[var(--color-text-muted)]">{data.decision}</p>
      </div>

      <SectionCard title="Project-Wide Ranking" description="Deterministic score = 40% skill + 20% experience + 15% role fit + 10% relevant projects + 5% certification + 5% performance + 5% availability.">
        <table className="data-table">
          <thead>
            <tr>
              <th>Rank</th>
              <th>Employee</th>
              <th>Score</th>
              <th>Selection</th>
              <th>Tie-break reason</th>
            </tr>
          </thead>
          <tbody>
            {rec.ranking?.map((r) => (
              <tr key={r.employee_id}>
                <td>#{r.rank}</td>
                <td className="font-medium">{r.employee_id}</td>
                <td>{r.final_score}</td>
                <td>{roleBadge(r.employee_id, rec)}</td>
                <td className="text-xs text-[var(--color-text-muted)]">{r.tie_break_reason ?? "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </SectionCard>

      {rec.explanation && (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
          <SectionCard title="Why Primary Was Selected">
            <ul className="list-disc space-y-1 pl-4 text-sm">
              {rec.explanation.why_primary_selected?.map((s, i) => <li key={i}>{s}</li>)}
            </ul>
          </SectionCard>
          <SectionCard title="Why Backup / Alternative Were Selected">
            <p className="text-sm"><strong>Backup:</strong> {rec.explanation.why_backup_selected}</p>
            <p className="mt-2 text-sm"><strong>Alternative:</strong> {rec.explanation.why_alternative_selected}</p>
          </SectionCard>
          <SectionCard title="Why Others Were Rejected" description="">
            <ul className="space-y-1 text-sm">
              {rec.explanation.why_others_rejected?.map((r) => (
                <li key={r.employee_id}><strong>{r.employee_id}:</strong> {r.reason}</li>
              ))}
            </ul>
          </SectionCard>
        </div>
      )}
    </div>
  );
}
