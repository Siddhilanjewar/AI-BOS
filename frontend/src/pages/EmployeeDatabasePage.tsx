import { useEffect, useState } from "react";
import { apiClient } from "../api/client";
import type { EmployeeDetail, EmployeeSummary } from "../api/types";
import { Loading, ErrorState, SectionCard, StatusBadge } from "../components/ui";

export default function EmployeeDatabasePage() {
  const [employees, setEmployees] = useState<EmployeeSummary[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [selected, setSelected] = useState<EmployeeDetail | null>(null);

  useEffect(() => {
    apiClient
      .get<EmployeeSummary[]>("/api/employees")
      .then((res) => setEmployees(res.data))
      .catch(() => setError("Failed to load employees."));
  }, []);

  async function openDetail(id: string) {
    const res = await apiClient.get<EmployeeDetail>(`/api/employees/${id}`);
    setSelected(res.data);
  }

  if (error) return <ErrorState message={error} />;
  if (!employees) return <Loading label="Loading employee database..." />;

  const filtered = employees.filter((e) => {
    const q = search.toLowerCase();
    return !q || e.name.toLowerCase().includes(q) || e.role.toLowerCase().includes(q) || e.department.toLowerCase().includes(q) || e.id.toLowerCase().includes(q);
  });

  return (
    <div className="flex flex-col gap-6">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-xl font-semibold">Employee Database</h1>
          <p className="text-sm text-[var(--color-text-muted)]">
            {employees.length} employees with skills, certifications, project history, performance and availability records.
          </p>
        </div>
        <input
          className="w-64 rounded-lg border border-[var(--color-border)] px-3 py-2 text-sm"
          placeholder="Search name, role, department, ID..."
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <div className="lg:col-span-2">
          <SectionCard title="Roster">
            <table className="data-table">
              <thead>
                <tr>
                  <th>ID</th>
                  <th>Name</th>
                  <th>Role</th>
                  <th>Department</th>
                  <th>Status</th>
                  <th>Skills</th>
                </tr>
              </thead>
              <tbody>
                {filtered.map((e) => (
                  <tr key={e.id} className="cursor-pointer" onClick={() => openDetail(e.id)}>
                    <td className="font-mono text-xs">{e.id}</td>
                    <td className="font-medium">{e.name}</td>
                    <td>{e.role}</td>
                    <td>{e.department}</td>
                    <td><StatusBadge status={e.employment_status} /></td>
                    <td>{e.skill_count}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </SectionCard>
        </div>

        <div>
          {!selected && (
            <SectionCard title="Employee Detail" description="Click a row to view full profile.">
              <p className="text-sm text-[var(--color-text-muted)]">No employee selected.</p>
            </SectionCard>
          )}
          {selected && (
            <SectionCard title={`${selected.name} (${selected.id})`} description={`${selected.role} · ${selected.department}`}>
              <div className="flex flex-col gap-4 text-sm">
                <div>
                  <p className="mb-1 text-xs font-semibold text-[var(--color-text-muted)]">Skills</p>
                  <div className="flex flex-wrap gap-1.5">
                    {selected.skills.map((s) => (
                      <span key={s.skill_name} className="rounded-full bg-indigo-50 px-2 py-0.5 text-xs text-indigo-700">
                        {s.skill_name} · {s.proficiency} · {s.years_experience}y
                      </span>
                    ))}
                  </div>
                </div>
                {selected.certifications.length > 0 && (
                  <div>
                    <p className="mb-1 text-xs font-semibold text-[var(--color-text-muted)]">Certifications</p>
                    {selected.certifications.map((c) => (
                      <p key={c.name}>{c.name}</p>
                    ))}
                  </div>
                )}
                <div>
                  <p className="mb-1 text-xs font-semibold text-[var(--color-text-muted)]">Project History</p>
                  {selected.project_history.map((h) => (
                    <div key={h.project_name} className="mb-2 rounded-lg bg-slate-50 p-2">
                      <p className="font-medium">{h.project_name}</p>
                      <p className="text-xs text-[var(--color-text-muted)]">{h.role} · {h.technologies}</p>
                      <p className="text-xs text-[var(--color-text-muted)]">Outcome: {h.outcome_rating}/100</p>
                    </div>
                  ))}
                  {selected.project_history.length === 0 && <p className="text-[var(--color-text-muted)]">None recorded.</p>}
                </div>
                <div>
                  <p className="mb-1 text-xs font-semibold text-[var(--color-text-muted)]">Latest Performance</p>
                  {selected.performance_reviews.map((p) => (
                    <div key={p.review_period} className="mb-2">
                      <p className="font-medium">{p.review_period}</p>
                      <p className="text-xs text-[var(--color-text-muted)]">
                        Quality {p.quality_score} · Delivery {p.delivery_score} · Manager {p.manager_eval_score}
                      </p>
                      <p className="text-xs italic text-[var(--color-text-muted)]">"{p.notes}"</p>
                    </div>
                  ))}
                </div>
                {selected.availability_records.length > 0 && (
                  <div>
                    <p className="mb-1 text-xs font-semibold text-[var(--color-text-muted)]">Availability</p>
                    {selected.availability_records.map((a, i) => (
                      <p key={i} className="text-xs">
                        {a.type}: {a.date_from} → {a.date_to} ({a.reason})
                      </p>
                    ))}
                  </div>
                )}
              </div>
            </SectionCard>
          )}
        </div>
      </div>
    </div>
  );
}
