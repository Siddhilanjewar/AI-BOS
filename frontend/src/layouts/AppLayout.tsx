import { NavLink, Outlet, Navigate } from "react-router-dom";
import { useAuth } from "../store/auth";
import { useProjects } from "../store/project";

const NAV_SECTIONS: { title: string; items: { to: string; label: string }[] }[] = [
  {
    title: "Overview",
    items: [{ to: "/", label: "Dashboard" }],
  },
  {
    title: "Intake",
    items: [
      { to: "/upload", label: "Upload Proposal" },
      { to: "/requirements", label: "AI Requirement Analysis" },
      { to: "/employees", label: "Employee Database" },
    ],
  },
  {
    title: "AI Matching",
    items: [
      { to: "/skill-matching", label: "AI Skill Matching" },
      { to: "/ranking", label: "Employee Ranking" },
      { to: "/raci-matrix", label: "RACI Matrix" },
      { to: "/agent-activity", label: "AI Agent Activity" },
      { to: "/recommendations", label: "Recommendation Explanation" },
      { to: "/evidence", label: "Evidence" },
    ],
  },
  {
    title: "Constraints",
    items: [
      { to: "/availability", label: "Availability" },
      { to: "/workload", label: "Workload" },
      { to: "/validation", label: "Validation" },
    ],
  },
  {
    title: "Governance",
    items: [
      { to: "/audit", label: "Audit History" },
      { to: "/assistant", label: "AI Assistant" },
    ],
  },
  {
    title: "Project Planning",
    items: [
      { to: "/planning/setup", label: "Project Setup" },
      { to: "/planning/wbs", label: "WBS & Tasks" },
      { to: "/planning/dependencies", label: "Dependency Graph" },
      { to: "/planning/schedule", label: "Schedule & Critical Path" },
    ],
  },
  {
    title: "Execution & Control",
    items: [
      { to: "/execution/board", label: "Task Board" },
      { to: "/execution/resources", label: "Resource Allocation" },
      { to: "/execution/health", label: "Health & Risks" },
      { to: "/execution/approvals", label: "Manager Approvals" },
      { to: "/execution/monitoring", label: "Execution Monitoring" },
      { to: "/execution/what-if", label: "What-If Simulation" },
    ],
  },
];

export default function AppLayout() {
  const { user, token, logout } = useAuth();
  const { projects, selectedProjectId, setSelectedProjectId } = useProjects();

  if (!token) return <Navigate to="/login" replace />;

  return (
    <div className="flex h-screen w-full overflow-hidden">
      <aside className="flex w-64 shrink-0 flex-col overflow-y-auto bg-[var(--color-sidebar)] px-4 py-5 text-[var(--color-sidebar-text)]">
        <div className="mb-6 flex items-center gap-2 px-2">
          <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-indigo-500 text-sm font-bold text-white">R</div>
          <div>
            <p className="text-sm font-semibold text-white leading-tight">RACI Multi-Agent</p>
            <p className="text-[10px] text-slate-400 leading-tight">AI Project Assignment</p>
          </div>
        </div>
        {NAV_SECTIONS.map((section) => (
          <div key={section.title} className="mb-4">
            <p className="mb-1 px-2 text-[10px] font-semibold uppercase tracking-wider text-slate-500">{section.title}</p>
            <nav className="flex flex-col gap-0.5">
              {section.items.map((item) => (
                <NavLink
                  key={item.to}
                  to={item.to}
                  end={item.to === "/"}
                  className={({ isActive }) =>
                    `rounded-lg px-3 py-1.5 text-sm transition ${
                      isActive ? "bg-indigo-500/20 text-white font-medium" : "hover:bg-white/5 hover:text-white"
                    }`
                  }
                >
                  {item.label}
                </NavLink>
              ))}
            </nav>
          </div>
        ))}
      </aside>

      <div className="flex flex-1 flex-col overflow-hidden">
        <header className="flex items-center justify-between border-b border-[var(--color-border)] bg-[var(--color-surface)] px-6 py-3">
          <div className="flex items-center gap-2">
            <label className="text-xs font-medium text-[var(--color-text-muted)]">Project:</label>
            <select
              className="rounded-lg border border-[var(--color-border)] bg-white px-2 py-1.5 text-sm"
              value={selectedProjectId ?? ""}
              onChange={(e) => setSelectedProjectId(e.target.value ? Number(e.target.value) : null)}
            >
              {projects.length === 0 && <option value="">No projects yet</option>}
              {projects.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name} ({p.status})
                </option>
              ))}
            </select>
          </div>
          <div className="flex items-center gap-3">
            <div className="text-right">
              <p className="text-sm font-medium leading-tight">{user?.full_name}</p>
              <p className="text-xs text-[var(--color-text-muted)] leading-tight">{user?.role}</p>
            </div>
            <button
              onClick={logout}
              className="rounded-lg border border-[var(--color-border)] px-3 py-1.5 text-xs font-medium hover:bg-slate-50"
            >
              Log out
            </button>
          </div>
        </header>
        <main className="flex-1 overflow-y-auto bg-[var(--color-bg)] p-6">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
