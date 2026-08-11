import { useProjectData } from "../hooks/useProjectData";
import { Loading, ErrorState, SectionCard, ProjectRequiredNotice, ConfidenceBar } from "../components/ui";
import type { AgentRun } from "../api/types";

interface SkillMatchEntry {
  employee_id: string;
  matched_skills: string[];
  missing_skills: string[];
  semantic_matches: { required_skill: string; employee_skill: string; similarity: number; evidence?: string }[];
  skill_match_score: number;
}

export default function SkillMatchingPage() {
  const { data, loading, error, selectedProjectId } = useProjectData<AgentRun>(
    (id) => `/api/projects/${id}/agent-output/${encodeURIComponent("Skill Matching Agent")}`
  );

  if (selectedProjectId === null) return <ProjectRequiredNotice />;
  if (loading) return <Loading label="Loading skill matching results..." />;
  if (error) return <ErrorState message={error} />;
  if (!data) return <ErrorState message="Skill Matching Agent has not run for this project yet." />;

  const results = (data.output_json ?? {}) as Record<string, SkillMatchEntry>;
  const rows = Object.values(results).sort((a, b) => b.skill_match_score - a.skill_match_score);

  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="text-xl font-semibold">AI Skill Matching</h1>
        <p className="text-sm text-[var(--color-text-muted)]">{data.decision}</p>
      </div>

      <div className="flex flex-col gap-4">
        {rows.map((r) => (
          <SectionCard key={r.employee_id} title={r.employee_id}>
            <div className="mb-3 flex items-center gap-3">
              <span className="text-lg font-semibold">{r.skill_match_score}%</span>
              <ConfidenceBar value={r.skill_match_score} />
            </div>
            <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
              <div>
                <p className="mb-1 text-xs font-semibold text-emerald-700">Matched Skills</p>
                <div className="flex flex-wrap gap-1">
                  {r.matched_skills.map((s) => (
                    <span key={s} className="rounded-full bg-emerald-50 px-2 py-0.5 text-xs text-emerald-700">{s}</span>
                  ))}
                  {r.matched_skills.length === 0 && <span className="text-xs text-[var(--color-text-muted)]">None</span>}
                </div>
              </div>
              <div>
                <p className="mb-1 text-xs font-semibold text-rose-700">Missing Skills</p>
                <div className="flex flex-wrap gap-1">
                  {r.missing_skills.map((s) => (
                    <span key={s} className="rounded-full bg-rose-50 px-2 py-0.5 text-xs text-rose-700">{s}</span>
                  ))}
                  {r.missing_skills.length === 0 && <span className="text-xs text-[var(--color-text-muted)]">None</span>}
                </div>
              </div>
              <div>
                <p className="mb-1 text-xs font-semibold text-indigo-700">Semantic Matches (AI evidence)</p>
                {r.semantic_matches.length === 0 && <span className="text-xs text-[var(--color-text-muted)]">None</span>}
                {r.semantic_matches.map((sm, i) => (
                  <div key={i} className="mb-1 rounded-lg bg-indigo-50 p-1.5 text-xs">
                    <p className="font-medium">{sm.employee_skill} → {sm.required_skill} ({(sm.similarity * 100).toFixed(0)}%)</p>
                    {sm.evidence && <p className="text-[var(--color-text-muted)]">{sm.evidence}</p>}
                  </div>
                ))}
              </div>
            </div>
          </SectionCard>
        ))}
      </div>
    </div>
  );
}
