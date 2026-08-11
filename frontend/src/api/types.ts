export interface User {
  id: number;
  email: string;
  full_name: string;
  role: string;
}

export interface EmployeeSummary {
  id: string;
  name: string;
  role: string;
  department: string;
  employment_status: string;
  join_date: string;
  available_hours_per_week: number;
  skill_count: number;
}

export interface Skill {
  skill_name: string;
  proficiency: string;
  years_experience: number;
}

export interface Certification {
  name: string;
  issued_date: string;
  expiry_date: string | null;
}

export interface ProjectHistoryItem {
  project_name: string;
  role: string;
  technologies: string;
  responsibilities: string;
  start_date: string;
  end_date: string | null;
  outcome_rating: number;
}

export interface PerformanceReview {
  review_period: string;
  quality_score: number;
  delivery_score: number;
  manager_eval_score: number;
  notes: string;
}

export interface AvailabilityRecord {
  date_from: string;
  date_to: string;
  type: string;
  reason: string;
}

export interface EmployeeDetail extends EmployeeSummary {
  skills: Skill[];
  certifications: Certification[];
  project_history: ProjectHistoryItem[];
  performance_reviews: PerformanceReview[];
  availability_records: AvailabilityRecord[];
}

export interface Project {
  id: number;
  name: string;
  description: string;
  status: string;
  start_date: string | null;
  end_date: string | null;
  created_at: string;
  proposal_pdf_path: string;
}

export interface AgentRun {
  id: number;
  agent_name: string;
  status: string;
  input_json: unknown;
  output_json: unknown;
  decision: string;
  evidence_json: unknown;
  confidence: number | null;
  execution_time_ms: number | null;
  started_at: string | null;
  finished_at: string | null;
  sequence: number;
}

export interface RaciMatrixRow {
  activity_id: number;
  activity_name: string;
  employee_id: string;
  employee_name: string;
  raci_role: "R" | "A" | "C" | "I";
  is_primary: boolean;
  is_backup: boolean;
  is_alternative: boolean;
  score: number;
  status: string;
}

export interface ValidationRow {
  employee_id: string;
  employee_name: string;
  activity_id: number;
  activity_name: string;
  validation: "PASS" | "FAIL" | "INSUFFICIENT_EVIDENCE" | "CONFLICT";
  confidence: number;
  evidence: unknown;
  missing_requirements: string[];
  reason: string;
  created_at: string;
}

export interface AuditLogRow {
  id: number;
  project_id: number;
  project_name: string;
  employee_id: string | null;
  employee_name: string;
  agent_name: string;
  decision: string;
  score: number | null;
  evidence: unknown;
  validation: string;
  confidence: number | null;
  reason: string;
  timestamp: string;
}

export interface DashboardSummary {
  total_projects: number;
  projects_by_status: Record<string, number>;
  total_employees: number;
  active_employees: number;
  total_agent_runs: number;
  agent_runs_today: number;
  failed_agent_runs: number;
  avg_validation_confidence: number;
  validation_pass_rate: number;
  overloaded_employees: { employee_id: string; name: string; utilization_percentage: number }[];
  recent_projects: { id: number; name: string; status: string; created_at: string }[];
}

export const AGENT_PIPELINE_ORDER = [
  "Project Analyzer Agent",
  "Skill Matching Agent",
  "Experience Agent",
  "Availability Agent",
  "Workload Agent",
  "Performance Agent",
  "Hard Constraint Filter",
  "Recommendation Agent",
  "RACI Agent",
  "RACI Super Agent",
  "Validation Agent",
];
