import { useProjectData } from "../hooks/useProjectData";
import { Loading, ErrorState, SectionCard, ProjectRequiredNotice, StatusBadge, ConfidenceBar } from "../components/ui";
import type { ValidationRow } from "../api/types";

export default function ValidationPage() {
  const { data, loading, error, selectedProjectId } = useProjectData<ValidationRow[]>(
    (id) => `/api/projects/${id}/validation`
  );

  if (selectedProjectId === null) return <ProjectRequiredNotice />;
  if (loading) return <Loading label="Loading validation results..." />;
  if (error) return <ErrorState message={error} />;

  const rows = data ?? [];

  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="text-xl font-semibold">Validation</h1>
        <p className="text-sm text-[var(--color-text-muted)]">
          Independent re-verification of every primary/backup assignment against database-derived facts and
          retrieved evidence. The verdict is always Python-derived from the checklist below -- never invented by
          the LLM.
        </p>
      </div>

      {rows.length === 0 && <ErrorState message="No validation results yet. Run the pipeline from Upload Proposal." />}

      <div className="flex flex-col gap-3">
        {rows.map((v, i) => (
          <SectionCard key={i} title={`${v.activity_name} — ${v.employee_name} (${v.employee_id})`}>
            <div className="flex flex-wrap items-center gap-4">
              <StatusBadge status={v.validation} />
              <ConfidenceBar value={v.confidence} />
            </div>
            <p className="mt-2 text-sm">{v.reason}</p>
            {v.missing_requirements?.length > 0 && (
              <div className="mt-2">
                <p className="text-xs font-semibold text-rose-700">Missing / failed checks:</p>
                <ul className="list-disc pl-4 text-xs text-rose-700">
                  {v.missing_requirements.map((m) => <li key={m}>{m.replaceAll("_", " ")}</li>)}
                </ul>
              </div>
            )}
          </SectionCard>
        ))}
      </div>
    </div>
  );
}
