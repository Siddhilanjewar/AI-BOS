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

// --- Phase 1-14: dynamic project execution system ---------------------------

export interface ProjectMilestone {
  id: number;
  project_id: number;
  name: string;
  description: string;
  sequence: number;
  planned_start: string | null;
  planned_end: string | null;
  actual_start: string | null;
  actual_end: string | null;
  status: string;
  progress_percentage: number;
  priority: string;
  created_at: string;
  updated_at: string;
}

export interface ProjectTaskRow {
  id: number;
  project_id: number;
  milestone_id: number | null;
  parent_task_id: number | null;
  task_code: string;
  name: string;
  description: string;
  task_type: string;
  priority: string;
  required_role: string;
  required_skills_json: string[] | null;
  estimated_hours: number;
  remaining_hours: number;
  planned_start: string | null;
  planned_end: string | null;
  actual_start: string | null;
  actual_end: string | null;
  deadline: string | null;
  progress_percentage: number;
  status: string;
  slack_hours: number | null;
  is_critical: boolean;
  created_at: string;
  updated_at: string;
}

export interface TaskDependencyRow {
  id: number;
  predecessor_task_id: number;
  successor_task_id: number;
  dependency_type: "FS" | "SS" | "FF" | "SF";
  lag_hours: number;
}

export interface TaskAssignmentRow {
  id: number;
  task_id: number;
  employee_id: string;
  raci_role: "R" | "A" | "C" | "I" | null;
  is_primary: boolean;
  is_backup: boolean;
  is_alternative: boolean;
  allocated_hours: number;
  status: string;
  score: number | null;
  reason: string;
  created_at: string;
  updated_at: string;
}

export interface TaskCommentRow {
  id: number;
  task_id: number;
  author: string;
  comment: string;
  created_at: string;
}

export interface TaskStatusHistoryRow {
  id: number;
  task_id: number;
  old_status: string | null;
  new_status: string;
  changed_by: string;
  reason: string;
  created_at: string;
}

export interface TaskProgressUpdateRow {
  id: number;
  task_id: number;
  reported_by: string | null;
  progress_percentage: number;
  actual_start: string | null;
  actual_end: string | null;
  remaining_hours: number | null;
  status: string | null;
  comment: string;
  expected_progress_percentage: number | null;
  variance: number | null;
  created_at: string;
}

export interface PredictedCompletion {
  remaining_hours: number;
  daily_capacity: number | null;
  remaining_working_days: number | null;
  predicted_completion_date: string | null;
  deadline: string | null;
  at_risk: boolean;
}

export interface ProjectScheduleRow {
  id: number;
  project_id: number;
  version: number;
  generated_at: string;
  planned_end_date: string | null;
  predicted_end_date: string | null;
  critical_path_json: string[] | null;
  schedule_snapshot_json: Record<string, { planned_start: string; planned_end: string }> | null;
  is_current: boolean;
  created_by: string;
  notes: string;
}

export interface GenerateScheduleResult {
  project_id: number;
  version?: number;
  task_count: number;
  planned_end_date: string;
  persisted: boolean;
  tasks: Record<string, { planned_start: string; planned_end: string }>;
}

export interface CriticalPathTaskDetail {
  early_start: string;
  early_finish: string;
  late_start: string;
  late_finish: string;
  slack_hours: number;
  is_critical: boolean;
}

export interface GenerateCriticalPathResult {
  project_id: number;
  task_count: number;
  critical_path: string[];
  persisted: boolean;
  tasks: Record<string, CriticalPathTaskDetail>;
}

export interface DependencyGraphNode {
  id: number;
  task_code: string;
  name: string;
  status: string;
  milestone_id: number | null;
  is_critical: boolean;
}

export interface DependencyGraphEdge {
  id: number;
  predecessor_task_id: number;
  successor_task_id: number;
  dependency_type: string;
  lag_hours: number;
}

export interface DependencyGraph {
  nodes: DependencyGraphNode[];
  edges: DependencyGraphEdge[];
}

export interface CandidateSubScoreBreakdown {
  [key: string]: unknown;
}

export interface RankedCandidateOut {
  employee_id: string;
  employee_name: string;
  final_score: number;
  rank: number;
  tie_break_reason: string | null;
  breakdown: CandidateSubScoreBreakdown;
}

export interface IneligibleCandidateOut {
  employee_id: string;
  employee_name: string;
  final_score: number;
  failed_constraints: string[];
  missing_skills: string[];
}

export interface TaskCandidatesResult {
  task_id: number;
  task_code: string;
  ranked: RankedCandidateOut[];
  ineligible: IneligibleCandidateOut[];
  no_eligible_resource: boolean;
  summary?: {
    missing_skills: string[];
    availability_issue: boolean;
    capacity_issue: boolean;
    recommended_actions: string[];
  };
}

export interface OptimizeAssignmentsResult {
  project_id: number;
  task_count: number;
  assigned_count: number;
  unassignable_count: number;
  assignments: { task_id: number; task_code: string; primary: string; backup: string | null; alternative: string | null }[];
  no_eligible_resource: { task_id: number; task_code: string; missing_skills: string[]; availability_issue: boolean; capacity_issue: boolean; recommended_actions: string[] }[];
  persisted: boolean;
}

export interface ResourceCalendarDay {
  id: number;
  employee_id: string;
  date: string;
  available_hours: number;
  leave_hours: number;
  allocated_hours: number;
  remaining_hours: number;
}

export interface RaciMatrixTaskRow {
  task_id: number;
  task_code: string;
  task_name: string;
  employee_id: string;
  employee_name: string;
  raci_role: "R" | "A" | "C" | "I";
  is_primary: boolean;
  is_backup: boolean;
  is_alternative: boolean;
  status: string;
  score: number | null;
}

export interface ProjectRiskRow {
  id: number;
  project_id: number;
  task_id: number | null;
  milestone_id: number | null;
  employee_id: string | null;
  risk_type: string;
  severity: "LOW" | "MEDIUM" | "HIGH" | "CRITICAL";
  reason: string;
  impact: string;
  recommended_action: string;
  status: string;
  created_at: string;
  updated_at: string;
}

export interface ProjectHealth {
  status: string;
  task_counts: {
    total_tasks: number;
    completed: number;
    in_progress: number;
    blocked: number;
    at_risk: number;
    delayed: number;
    critical: number;
  };
  open_risk_counts: Record<string, number>;
}

export interface RiskDetectResult {
  project_id: number;
  health: ProjectHealth;
  risks: ProjectRiskRow[];
  persisted: boolean;
  created: number;
  updated: number;
  resolved: number;
}

export interface ScheduleImpact {
  task_id: number;
  task_code: string;
  old_planned_start: string | null;
  old_planned_end: string | null;
  new_planned_start: string | null;
  new_planned_end: string | null;
  shift_working_days: number | null;
  direction: "DELAYED" | "ADVANCED" | "UNCHANGED";
  was_critical: boolean;
  is_critical: boolean;
}

export interface ReallocationRecommendation {
  task_id: number;
  task_code: string;
  current_employee_id: string;
  recommended_employee_id: string;
  current_eligible: boolean;
  current_score: number | null;
  recommended_score: number;
  reason: string;
}

export interface ReplanResult {
  project_id: number;
  schedule_changed: boolean;
  threatens_schedule: boolean;
  project_end_shift_working_days: number | null;
  previous_planned_end_date: string | null;
  new_planned_end_date: string;
  schedule_version?: number;
  impacts: ScheduleImpact[];
  threatened_impacts: ScheduleImpact[];
  critical_path: string[];
  health: ProjectHealth;
  reallocation_recommendations: ReallocationRecommendation[];
  persisted: boolean;
}

export interface ManagerApprovalRow {
  id: number;
  project_id: number;
  task_id: number | null;
  task_assignment_id: number | null;
  approval_type: string;
  status: string;
  proposed_by: string;
  proposed_changes_json: Record<string, unknown> | null;
  decided_by: string | null;
  decision_reason: string;
  previous_value_json: Record<string, unknown> | null;
  new_value_json: Record<string, unknown> | null;
  created_at: string;
  decided_at: string | null;
}

export interface WhatIfDependencyOverride {
  predecessor_task_code: string;
  successor_task_code: string;
  dependency_type: string;
  lag_hours: number;
}

export interface WhatIfScenario {
  task_hour_overrides: Record<string, number>;
  exclude_task_codes: string[];
  add_dependencies: WhatIfDependencyOverride[];
  remove_dependency_ids: number[];
  project_start_date_override: string | null;
}

export interface WhatIfResult {
  project_id: number;
  scenario: WhatIfScenario;
  current_planned_end_date: string | null;
  hypothetical_planned_end_date: string;
  current_critical_path: string[];
  hypothetical_critical_path: string[];
  impacts: ScheduleImpact[];
  schedule_version_compared: number;
}

export interface WbsGenerateResult {
  milestones: number;
  tasks: number;
  dependencies: number | null;
  persisted: boolean;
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
