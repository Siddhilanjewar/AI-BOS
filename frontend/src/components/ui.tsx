import type { ButtonHTMLAttributes, InputHTMLAttributes, ReactNode, SelectHTMLAttributes, TextareaHTMLAttributes } from "react";

const STATUS_COLORS: Record<string, string> = {
  PASS: "bg-emerald-100 text-emerald-700",
  COMPLETED: "bg-emerald-100 text-emerald-700",
  COMPLETED_EARLY: "bg-emerald-100 text-emerald-700",
  AVAILABLE: "bg-emerald-100 text-emerald-700",
  NORMAL: "bg-emerald-100 text-emerald-700",
  ACTIVE: "bg-emerald-100 text-emerald-700",
  ON_TRACK: "bg-emerald-100 text-emerald-700",
  CONFIRMED: "bg-emerald-100 text-emerald-700",
  RESOLVED: "bg-emerald-100 text-emerald-700",
  RUNNING: "bg-blue-100 text-blue-700",
  ANALYZING: "bg-blue-100 text-blue-700",
  READY: "bg-blue-100 text-blue-700",
  IN_PROGRESS: "bg-blue-100 text-blue-700",
  ACKNOWLEDGED: "bg-blue-100 text-blue-700",
  MITIGATED: "bg-blue-100 text-blue-700",
  MEDIUM: "bg-blue-100 text-blue-700",
  PENDING: "bg-slate-100 text-slate-600",
  PROPOSED: "bg-slate-100 text-slate-600",
  UPLOADED: "bg-slate-100 text-slate-600",
  NOT_STARTED: "bg-slate-100 text-slate-600",
  CANCELLED: "bg-slate-100 text-slate-600",
  LOW: "bg-slate-100 text-slate-600",
  PARTIALLY_AVAILABLE: "bg-amber-100 text-amber-700",
  HIGH: "bg-amber-100 text-amber-700",
  INSUFFICIENT_EVIDENCE: "bg-amber-100 text-amber-700",
  ON_LEAVE: "bg-amber-100 text-amber-700",
  AT_RISK: "bg-amber-100 text-amber-700",
  OPEN: "bg-amber-100 text-amber-700",
  MODIFIED: "bg-amber-100 text-amber-700",
  FAIL: "bg-rose-100 text-rose-700",
  FAILED: "bg-rose-100 text-rose-700",
  OVERLOADED: "bg-rose-100 text-rose-700",
  UNAVAILABLE: "bg-rose-100 text-rose-700",
  CONFLICT: "bg-rose-100 text-rose-700",
  INACTIVE: "bg-rose-100 text-rose-700",
  NOT_ELIGIBLE: "bg-rose-100 text-rose-700",
  BLOCKED: "bg-rose-100 text-rose-700",
  DELAYED: "bg-rose-100 text-rose-700",
  CRITICAL: "bg-rose-100 text-rose-700",
  REJECTED: "bg-rose-100 text-rose-700",
};

export function StatusBadge({ status }: { status: string }) {
  const cls = STATUS_COLORS[status] ?? "bg-slate-100 text-slate-600";
  return <span className={`badge ${cls}`}>{status.replaceAll("_", " ")}</span>;
}

export function RaciPill({ role }: { role: string }) {
  const colors: Record<string, string> = {
    R: "bg-indigo-600 text-white",
    A: "bg-purple-600 text-white",
    C: "bg-sky-500 text-white",
    I: "bg-slate-400 text-white",
  };
  return (
    <span className={`inline-flex h-6 w-6 items-center justify-center rounded-md text-xs font-bold ${colors[role] ?? "bg-slate-300"}`}>
      {role}
    </span>
  );
}

export function Loading({ label = "Loading..." }: { label?: string }) {
  return (
    <div className="flex items-center gap-2 py-10 justify-center text-sm text-[var(--color-text-muted)]">
      <span className="h-4 w-4 animate-spin rounded-full border-2 border-indigo-300 border-t-indigo-600" />
      {label}
    </div>
  );
}

export function EmptyState({ title, description }: { title: string; description?: string }) {
  return (
    <div className="card flex flex-col items-center justify-center gap-1 py-14 text-center">
      <p className="font-medium text-[var(--color-text)]">{title}</p>
      {description && <p className="text-sm text-[var(--color-text-muted)] max-w-sm">{description}</p>}
    </div>
  );
}

export function ErrorState({ message }: { message: string }) {
  return (
    <div className="card border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">{message}</div>
  );
}

export function StatCard({ label, value, sub, tone }: { label: string; value: ReactNode; sub?: string; tone?: "default" | "danger" | "success" }) {
  const toneClass = tone === "danger" ? "text-rose-600" : tone === "success" ? "text-emerald-600" : "text-[var(--color-text)]";
  return (
    <div className="card p-4">
      <p className="text-xs font-medium uppercase tracking-wide text-[var(--color-text-muted)]">{label}</p>
      <p className={`mt-1 text-2xl font-semibold ${toneClass}`}>{value}</p>
      {sub && <p className="mt-1 text-xs text-[var(--color-text-muted)]">{sub}</p>}
    </div>
  );
}

export function SectionCard({ title, description, children, actions }: { title: string; description?: string; children: ReactNode; actions?: ReactNode }) {
  return (
    <div className="card p-5">
      <div className="mb-4 flex items-start justify-between gap-3">
        <div>
          <h2 className="text-base font-semibold">{title}</h2>
          {description && <p className="text-sm text-[var(--color-text-muted)]">{description}</p>}
        </div>
        {actions}
      </div>
      {children}
    </div>
  );
}

export function ConfidenceBar({ value }: { value: number | null | undefined }) {
  const v = Math.max(0, Math.min(100, value ?? 0));
  const color = v >= 80 ? "bg-emerald-500" : v >= 55 ? "bg-amber-500" : "bg-rose-500";
  return (
    <div className="flex items-center gap-2">
      <div className="h-1.5 w-24 overflow-hidden rounded-full bg-slate-200">
        <div className={`h-full ${color}`} style={{ width: `${v}%` }} />
      </div>
      <span className="text-xs text-[var(--color-text-muted)]">{v.toFixed(0)}%</span>
    </div>
  );
}

export function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <label className="flex flex-col gap-1">
      <span className="text-xs font-medium text-[var(--color-text-muted)]">{label}</span>
      {children}
    </label>
  );
}

const inputClass = "rounded-lg border border-[var(--color-border)] px-3 py-2 text-sm";

export function TextInput(props: InputHTMLAttributes<HTMLInputElement>) {
  return <input {...props} className={`${inputClass} ${props.className ?? ""}`} />;
}

export function SelectInput(props: SelectHTMLAttributes<HTMLSelectElement>) {
  return <select {...props} className={`${inputClass} ${props.className ?? ""}`} />;
}

export function TextArea(props: TextareaHTMLAttributes<HTMLTextAreaElement>) {
  return <textarea {...props} className={`${inputClass} ${props.className ?? ""}`} />;
}

export function PrimaryButton({ className, ...props }: ButtonHTMLAttributes<HTMLButtonElement>) {
  return (
    <button
      {...props}
      className={`rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-700 disabled:opacity-50 ${className ?? ""}`}
    />
  );
}

export function SecondaryButton({ className, ...props }: ButtonHTMLAttributes<HTMLButtonElement>) {
  return (
    <button
      {...props}
      className={`rounded-lg border border-[var(--color-border)] px-3 py-1.5 text-xs font-medium hover:bg-slate-50 disabled:opacity-50 ${className ?? ""}`}
    />
  );
}

export function ProjectRequiredNotice() {
  return (
    <EmptyState
      title="Select a project"
      description="Choose a project from the dropdown in the top bar, or upload a new proposal, to see this page's data."
    />
  );
}
