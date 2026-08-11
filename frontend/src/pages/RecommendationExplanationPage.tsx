import { useProjectData } from "../hooks/useProjectData";
import { Loading, ErrorState, SectionCard, ProjectRequiredNotice } from "../components/ui";

interface ActivityRecommendation {
  activity_id: number;
  activity_name: string;
  primary: string | null;
  backup: string | null;
  alternative: string | null;
  primary_score: number | null;
  backup_score: number | null;
  alternative_score: number | null;
}

interface Explanation {
  activity_name: string;
  why_primary_selected: string[];
  why_backup_selected: string;
  why_others_rejected: { employee_id: string; reason: string }[];
}

interface Conflict {
  employee_id: string;
  type: string;
  explanation: string;
}

interface FinalAssignment {
  project_id: number;
  activity_recommendations: ActivityRecommendation[];
  conflicts: Conflict[];
  explanations: Record<string, Explanation>;
}

export default function RecommendationExplanationPage() {
  const { data, loading, error, selectedProjectId } = useProjectData<FinalAssignment>(
    (id) => `/api/projects/${id}/recommendations`
  );

  if (selectedProjectId === null) return <ProjectRequiredNotice />;
  if (loading) return <Loading label="Loading final recommendations..." />;
  if (error) return <ErrorState message={error} />;
  if (!data) return <ErrorState message="The RACI Super Agent has not produced a final assignment yet." />;

  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="text-xl font-semibold">Recommendation Explanation</h1>
        <p className="text-sm text-[var(--color-text-muted)]">
          Final per-activity assignment from the RACI Super Agent, cross-checked against every specialized agent.
        </p>
      </div>

      {data.conflicts?.length > 0 && (
        <SectionCard title="Agent Conflicts Resolved" description="Cases where agents disagreed and the Super Agent applied hard-constraint rules.">
          <div className="flex flex-col gap-2">
            {data.conflicts.map((c, i) => (
              <div key={i} className="rounded-lg bg-amber-50 p-3 text-sm text-amber-800">{c.explanation}</div>
            ))}
          </div>
        </SectionCard>
      )}

      <div className="flex flex-col gap-4">
        {data.activity_recommendations.map((rec) => {
          const explanation = data.explanations?.[rec.activity_name];
          return (
            <SectionCard key={rec.activity_id} title={rec.activity_name}>
              <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
                <div className="rounded-lg bg-indigo-50 p-3">
                  <p className="text-xs font-semibold text-indigo-700">Primary Employee</p>
                  <p className="text-lg font-semibold">{rec.primary ?? "—"}</p>
                  <p className="text-xs text-[var(--color-text-muted)]">Score: {rec.primary_score ?? "—"}</p>
                </div>
                <div className="rounded-lg bg-sky-50 p-3">
                  <p className="text-xs font-semibold text-sky-700">Backup Employee</p>
                  <p className="text-lg font-semibold">{rec.backup ?? "—"}</p>
                  <p className="text-xs text-[var(--color-text-muted)]">Score: {rec.backup_score ?? "—"}</p>
                </div>
                <div className="rounded-lg bg-slate-50 p-3">
                  <p className="text-xs font-semibold text-slate-600">Alternative Employee</p>
                  <p className="text-lg font-semibold">{rec.alternative ?? "—"}</p>
                  <p className="text-xs text-[var(--color-text-muted)]">Score: {rec.alternative_score ?? "—"}</p>
                </div>
              </div>

              {explanation && (
                <div className="mt-4 grid grid-cols-1 gap-4 border-t border-[var(--color-border)] pt-4 md:grid-cols-2">
                  <div>
                    <p className="mb-1 text-xs font-semibold text-[var(--color-text-muted)]">Why Primary Selected</p>
                    <ul className="list-disc space-y-0.5 pl-4 text-sm">
                      {explanation.why_primary_selected?.map((s, i) => <li key={i}>{s}</li>)}
                    </ul>
                    <p className="mt-2 text-sm"><strong>Backup reason:</strong> {explanation.why_backup_selected}</p>
                  </div>
                  <div>
                    <p className="mb-1 text-xs font-semibold text-[var(--color-text-muted)]">Why Others Rejected</p>
                    <ul className="space-y-0.5 text-sm">
                      {explanation.why_others_rejected?.map((r) => (
                        <li key={r.employee_id}><strong>{r.employee_id}:</strong> {r.reason}</li>
                      ))}
                    </ul>
                  </div>
                </div>
              )}
            </SectionCard>
          );
        })}
      </div>
    </div>
  );
}
