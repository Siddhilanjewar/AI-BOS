import { useProjectData } from "../hooks/useProjectData";
import { Loading, ErrorState, SectionCard, ProjectRequiredNotice } from "../components/ui";

interface RequirementsResponse {
  requirements: {
    project_name: string;
    business_objective: string;
    roles: string[];
    skills: string[];
    technologies: string[];
    responsibilities: string[];
    experience_requirements: string[];
    deliverables: string[];
    timeline: { start_date: string; end_date: string; phases: string[] };
  } | null;
  activities: { id: number; name: string; description: string; required_skills: string[]; phase: string }[];
}

function TagList({ items }: { items: string[] }) {
  if (!items?.length) return <p className="text-sm text-[var(--color-text-muted)]">None extracted.</p>;
  return (
    <div className="flex flex-wrap gap-1.5">
      {items.map((item) => (
        <span key={item} className="rounded-full bg-indigo-50 px-2.5 py-1 text-xs font-medium text-indigo-700">
          {item}
        </span>
      ))}
    </div>
  );
}

export default function RequirementAnalysisPage() {
  const { data, loading, error, selectedProjectId } = useProjectData<RequirementsResponse>(
    (id) => `/api/projects/${id}/requirements`
  );

  if (selectedProjectId === null) return <ProjectRequiredNotice />;
  if (loading) return <Loading label="Loading requirement analysis..." />;
  if (error) return <ErrorState message={error} />;
  if (!data?.requirements) {
    return <ErrorState message="The Project Analyzer Agent has not extracted requirements for this project yet. Run the pipeline from Upload Proposal." />;
  }

  const r = data.requirements;

  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="text-xl font-semibold">AI Requirement Analysis</h1>
        <p className="text-sm text-[var(--color-text-muted)]">
          Structured project requirement object extracted by the Project Analyzer Agent from the proposal PDF.
        </p>
      </div>

      <SectionCard title={r.project_name}>
        <p className="text-sm">{r.business_objective}</p>
        <div className="mt-4 grid grid-cols-3 gap-4 text-sm">
          <div>
            <p className="text-xs font-medium text-[var(--color-text-muted)]">Start</p>
            <p>{r.timeline?.start_date || "—"}</p>
          </div>
          <div>
            <p className="text-xs font-medium text-[var(--color-text-muted)]">End</p>
            <p>{r.timeline?.end_date || "—"}</p>
          </div>
          <div>
            <p className="text-xs font-medium text-[var(--color-text-muted)]">Phases</p>
            <p>{r.timeline?.phases?.join(", ") || "—"}</p>
          </div>
        </div>
      </SectionCard>

      <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
        <SectionCard title="Required Roles"><TagList items={r.roles} /></SectionCard>
        <SectionCard title="Required Skills"><TagList items={r.skills} /></SectionCard>
        <SectionCard title="Technologies"><TagList items={r.technologies} /></SectionCard>
        <SectionCard title="Experience Requirements"><TagList items={r.experience_requirements} /></SectionCard>
        <SectionCard title="Responsibilities"><TagList items={r.responsibilities} /></SectionCard>
        <SectionCard title="Deliverables"><TagList items={r.deliverables} /></SectionCard>
      </div>

      <SectionCard title="Extracted Activities" description="Each activity feeds the RACI Agent's per-activity assignment.">
        <table className="data-table">
          <thead>
            <tr>
              <th>Activity</th>
              <th>Phase</th>
              <th>Required Skills</th>
              <th>Description</th>
            </tr>
          </thead>
          <tbody>
            {data.activities.map((a) => (
              <tr key={a.id}>
                <td className="font-medium">{a.name}</td>
                <td>{a.phase}</td>
                <td><TagList items={a.required_skills} /></td>
                <td className="text-[var(--color-text-muted)]">{a.description}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </SectionCard>
    </div>
  );
}
