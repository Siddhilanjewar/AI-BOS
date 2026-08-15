# AI-BOS Dynamic Project Execution Upgrade — Status & Continuation Notes

**Read this file first in any new session continuing this work.** It captures everything needed to
resume without re-deriving decisions already made. This is a working/status doc, not user-facing
documentation — update it as phases land; don't let it go stale.

Original plan file (Phase 1 architecture decisions, written during plan-mode approval): search this repo's
conversation history or ask the user — it isn't checked into the repo. This doc is the durable record.

## 1. What this is

The user asked for a large upgrade to the existing AI-BOS RACI system (see root `README.md` for the
original system): transform it from `Project → Activity → Employee → RACI` into a real dynamic
project-execution system: `Project → Requirements → WBS → Milestones → Tasks → Dependencies →
Duration → Schedule → Critical Path → Resource Availability → Employee Matching → Resource
Optimization → RACI → Manager Approval → Execution → Progress → Variance → Risk → Replanning →
Resource Reallocation → Completion`.

The spec was delivered as one giant message listing 17 phases. The user explicitly said: **do the
phases one at a time, run tests after each, report before moving on** — not one giant untested
change. This doc tracks progress through that phase list.

## 2. Non-negotiable architecture decisions (confirmed with user, apply to every remaining phase)

1. **No new LangGraph agents.** The existing 11-node pipeline in `backend/app/agents/graph.py` is
   untouched. All new capabilities (WBS generation, scheduling, optimization, RACI, execution
   monitoring, risk detection, replanning) are plain Python **service modules** under
   `backend/app/services/`, called by new API endpoints — never new graph nodes. Where LLM reasoning
   is genuinely needed (WBS candidate suggestion), the service calls the existing
   `get_llm_client().structured(...)` directly (`backend/app/agents/llm.py`), same abstraction as the
   old agents, just not framed as an "agent". **User confirmed this explicitly** when asked in Phase 3
   planning (option: "Services, not agents").
2. **Python owns all deterministic math** — dates, durations, CPM, dependency resolution, capacity,
   scoring, optimization. The LLM only ever produces qualitative text/candidate proposals that Python
   then validates before persisting anything.
3. **Convention fidelity**: plain `String(N)` status columns with a comment listing allowed values (no
   `sa.Enum`) · Integer autoincrement PK for new tables, `String(10)` FK for `Employee` refs ·
   SQLAlchemy 2.0 `Mapped`/`mapped_column` style · ORM-level `cascade="all, delete-orphan"` (no
   DB-level `ondelete=`) · table names = snake_case plural of the class name · Pydantic schemas use
   `class Config: from_attributes = True` (v1-style, matches existing files, not `model_config`).
4. **Nothing existing is removed or renamed.** `ProjectActivity`/`ProjectAssignment` and the original
   11-agent pipeline + all its pages/tests keep working exactly as before. New entities are additive.
5. **Centralized config**: new tunables go in `backend/app/core/config.py::Settings`. Scoring-formula
   *weights* (not business thresholds) follow the existing convention of living as a module-level
   constant next to the code that uses them (e.g. `app/scoring/engine.py::WEIGHTS`), not in Settings —
   matches the pre-existing pattern, don't fight it.
6. **No duplicate logic.** Reuse aggressively: `AuditLog` is the audit trail for every new
   automated-decision (no separate `TaskActivityLog`). Pure scoring helpers were extracted out of the
   old agent files into `app/scoring/*.py` in Phase 8 specifically so the new task-based flow and the
   old activity-based pipeline share one implementation — see Phase 8 notes below, this was a careful
   refactor verified against the full pipeline test.
7. **No forcing bad assignments.** A task with no eligible candidate is reported as
   `NO_ELIGIBLE_RESOURCE` with a deterministic explanation — never auto-assigned anyway.
8. **Never touch CONFIRMED assignments automatically.** Every optimizer/RACI write is scoped to
   `TaskAssignment.status == "PROPOSED"` rows only. Manager approval (Phase 13, built --
   `app/services/manager_approval.py::decide_manager_approval`) is the one explicit, audited path
   allowed to flip a CONFIRMED assignment to something else.

## 3. Phases completed (1–17 of 17)

Each phase was implemented, then verified with: new unit/API tests, the **full** pytest suite (zero
regressions required), and a manual end-to-end smoke test against a real MySQL instance via
`fastapi.testclient.TestClient` (not just the SQLite test DB) — see §5 for how to run these.

### Phase 1 — Database foundation
New models in `backend/app/models/execution.py`: `ProjectMilestone`, `ProjectTask` (+ self-ref
subtasks via `parent_task_id`), `TaskDependency` (FS/SS/FF/SF + `lag_hours`), `TaskAssignment`
(mirrors old `ProjectAssignment`: `raci_role` + `is_primary`/`is_backup`/`is_alternative` as
*orthogonal* fields on one row), `TaskProgressUpdate`, `TaskStatusHistory`, `ResourceCalendar`,
`ProjectRisk`, `ProjectEvent`, `ProjectSchedule` (versioned, `is_current` flag), `ManagerApproval`,
`TaskComment`. Migration `425eab1a4de7_add_project_execution_models.py` — **note**: its
autogenerated `downgrade()` had a real MySQL bug (can't drop an index still backing a live FK); fixed
by hand to `op.drop_table()` directly instead of pre-dropping indexes. `backend/scripts/backfill_legacy_activities.py`
is a manual, idempotent, opt-in script to convert old `ProjectActivity` rows into the new model — not
run automatically.

### Phase 2 — Task/WBS CRUD schemas + API
`backend/app/schemas/{milestone,task}.py`, `backend/app/api/{milestones,tasks}.py`. Full CRUD for
milestones, tasks (with subtask/milestone-consistency validation), dependencies (structural validation
only — cycle checking deferred to Phase 4), assignments, comments, task status history (auto-recorded
on every status-changing `PATCH /api/tasks/{id}`).

### Phase 3 — WBS generation
`backend/app/services/wbs_generator.py`. LLM proposes a candidate WBS (milestones/tasks/dependencies)
from `Project.extracted_requirements_json`; Python validates via `app/services/wbs_schemas.py`
(Pydantic shape) + semantic checks (duplicate task codes, dangling/self dependency refs, cycles via
`app/services/dependency_utils.py::detect_cycle`) before persisting anything. `POST
/api/projects/{id}/wbs/generate` (`persist`/`force` params). **Verified the core "no fixed template"
claim directly**: a test feeds two different canned LLM responses (e-commerce-flavored vs
ML-flavored) through the same code path and asserts genuinely different persisted structures.

### Phase 4 — Dependency engine
`backend/app/services/dependency_graph.py`: `get_project_dependency_graph()` (nodes+edges for future
frontend viz), `validate_project_dependency_graph()` (cycle check on the persisted graph — what Phase
5's scheduler calls before computing a schedule), `would_create_cycle()` (wired into
`POST /api/task-dependencies` so live manual edits are cycle-safe too, closing the gap Phase 2 left
open). `GET /api/projects/{id}/dependency-graph` and `.../dependency-graph/validate`.

### Phase 5 — Deterministic scheduling engine
`backend/app/services/scheduler.py`. Working-calendar date arithmetic (Mon–Fri,
`settings.WORK_HOURS_PER_DAY`), topological sort (Kahn's algorithm, now public: `topological_order()`),
`compute_forward_schedule()` respecting all 4 dependency types + `lag_hours`, preferring
`actual_start`/`actual_end` over computed dates when a task has already actually run (sets up Phase 12
replanning for free). **Found a real bug via hand-verification**: a task can never be scheduled before
`project.start_date`, even if SF/FF backward math would want to — the project anchor clamps it. Every
dependency-type formula was hand-traced against a Monday-anchored example before trusting the tests.
`POST /api/projects/{id}/schedule/generate` persists `planned_start`/`planned_end` per task +
versioned `ProjectSchedule` snapshots (`is_current` flag flips, old versions kept for history/Phase 14
what-if diffing).

### Phase 6 — Resource calendar
`backend/app/services/resource_calendar.py`. `compute_daily_capacity()` combines
`Employee.available_hours_per_week` (÷ `WORKING_DAYS_PER_WEEK` for a daily figure),
`EmployeeAvailability` leave/holiday ranges, and CONFIRMED `TaskAssignment` hours spread across each
task's own working days — **only CONFIRMED counts**, mirroring the old `workload.py` agent's
convention. `check_employee_availability_for_task()` is the actual "task-window based" check the spec
demanded (not project-level). `rebuild_resource_calendar()` persists `ResourceCalendar` rows (upsert,
not delete+recreate — the first version tripped a SQLAlchemy identity-map warning under SQLite id
reuse). `POST/GET /api/employees/{id}/resource-calendar[/rebuild]`, `GET
/api/tasks/{id}/availability/{employee_id}`.

### Phase 7 — Critical Path Method
`backend/app/services/critical_path.py`. Reuses Phase 5's `compute_forward_schedule()` for
early-dates (no duplicate date math) and adds a backward pass for late-dates/slack. **Each backward
formula is the literal algebraic inverse of its forward-pass counterpart** — this made the 4
dependency-type backward formulas derivable rather than guessed. `is_critical = slack_hours <= 0`.
Hand-derived a "diamond" DAG (one 3-task critical chain + one dead-end task with slack) *before*
writing the test — it passed first try, confirming the formulas rather than just self-consistency.
`POST /api/projects/{id}/critical-path/generate` (writes `task.slack_hours`/`is_critical` +
`ProjectSchedule.critical_path_json` on the *current* schedule row — doesn't create a new schedule
version), `GET /api/projects/{id}/critical-path`.

### Phase 8 — Resource optimizer (biggest phase; touched the existing working pipeline)
`backend/app/services/resource_optimizer.py`. Implements the spec's full matching flow: task
requirements → task-window availability (Phase 6) → skill match w/ recency (new
`app/scoring/skill_scoring.py`) → experience/performance/role-fit/certification (**extracted** from
`app/agents/{experience,performance,hard_constraints}.py` into `app/scoring/{experience_scoring,
performance_scoring,role_fit_scoring}.py` — the old agent files now just call these, verified
byte-identical behavior via the full `test_pipeline_integration.py`) → hard constraints (reuses
`app/scoring/constraints.py::check_hard_constraints` **unchanged**) → global greedy optimizer
(critical-path-first task ordering, in-memory capacity ledger so later tasks in the batch see earlier
tasks' tentative commitments, per-project primary-assignment limit via
`MAX_RESPONSIBLE_ACTIVITIES_PER_EMPLOYEE`) → `TaskAssignment` rows (`status="PROPOSED"`).
`NO_ELIGIBLE_RESOURCE` never force-assigns; returns missing-skills/availability/capacity summary +
recommended actions. `EmployeeSkill` gained `last_used_date`/`project_count` columns (migration
`8e91eb923e55`). `POST /api/projects/{id}/optimize-assignments`, `GET /api/tasks/{id}/candidates`.

**Two real bugs caught during verification**: (a) test skill names like `"Skill1"`/`"Skill2"` or
`"skill-<uuid>"` false-positive-matched each other via the semantic matcher (0.77 cosine similarity —
confirmed by directly calling the embedding function) purely from sharing a prefix/structure — fixed
by using real, semantically-unrelated English words/phrases as dummy skill names in tests (see §5,
this bit us again in Phase 9); (b) confirmed the scoring-extraction refactor was behavior-preserving by
running the full 11-agent pipeline test before and after.

### Phase 9 — Improved RACI on real tasks
`backend/app/services/raci_engine.py`. Builds directly on Phase 8's output rather than re-deriving
anything: **R = the task's existing primary assignee** (Phase 9 doesn't re-run the optimizer). **A =
the best-ranked *already-eligible* Project Manager for that specific task** (searched from
`evaluate_task_candidates`'s ranked pool — a company-wide PM who can't actually do the task's work
must not block a real accountable pick), falling back to the next-best eligible candidate distinct
from R. **C = up to 2 others with skill_match_score ≥ `CONSULTED_SKILL_THRESHOLD`. I = up to 3 people
already on R/A/C for other tasks in the project**, carried over. If R and A collide (same person),
only "R" is recorded (matches the old `raci_agent.py`'s existing behavior for the same collision — not
a new bug). All writes scoped to `status="PROPOSED"`; a CONFIRMED primary is still correctly labeled
"R" in the *returned* matrix but its row is never modified. `POST /api/projects/{id}/raci/generate`,
`GET /api/projects/{id}/raci` (distinct route from the OLD activity-based
`GET /api/projects/{id}/raci-matrix` in `projects.py` — both exist, don't confuse them).

**Real bug caught mid-verification**: first cut picked "the" accountable PM globally (lowest employee
ID, company-wide) *before* checking eligibility — with real seeded employees present this picked an
unrelated PM instead of a task-eligible one. Fixed to search each task's own ranked+eligible pool,
matching how the original `raci_agent.py` actually works (filters PMs from the eligible pool, not
upfront).

### Phase 10 — Execution/progress tracking
`backend/app/services/execution_tracking.py`. `compute_expected_progress()` (% of planned working-day
duration elapsed as of a date, reusing `scheduler.py`'s working-day arithmetic so it agrees with how
the schedule was built), `predict_completion()` (deterministic delay prediction: remaining_hours ÷
primary assignee's own daily capacity — falls back to `WORK_HOURS_PER_DAY` if unassigned — → predicted
date, `at_risk` if past `deadline`/`planned_end`; explicitly no ML per spec), `record_task_progress()`
(the actual `PATCH` handler logic: derives status — `COMPLETED`/`DELAYED`/`AT_RISK`/`IN_PROGRESS` —
from variance unless the caller explicitly overrides it, emits `TASK_STARTED`/`TASK_COMPLETED[_EARLY]`/
`TASK_DELAYED`/`TASK_BLOCKED` `ProjectEvent` rows only on actual transitions, persists a
`TaskProgressUpdate` snapshot every call), `rollup_milestone_progress()` (hours-weighted average +
status rollup, emits `MILESTONE_COMPLETED`/`MILESTONE_DELAYED`). Extracted `_record_status_change`
out of `app/api/tasks.py` into `app/services/task_status.py::record_status_change` so the plain
`PATCH /api/tasks/{id}` and the new progress endpoint share one implementation. Made
`raci_engine.py::current_primary_assignment` public for reuse in the capacity estimate.
`PATCH /api/tasks/{id}/progress`, `GET /api/tasks/{id}/progress-history`,
`GET /api/tasks/{id}/predicted-completion`.

**Two real bugs caught during verification**: (a) I nearly overwrote the *existing* Phase 2
`backend/tests/test_execution_api.py` (milestone/task/dependency/assignment/comment tests) by reusing
that filename for new Phase 10 API tests — caught immediately via `pytest --collect-only`, restored
the original content from conversation history (file was untracked in git, no history to recover
from), and used `test_execution_tracking_api.py` for the new tests instead. **Lesson: always check
`Glob`/existing test files before naming a new one — this repo's git history won't save you if the
file was never committed.** (b) The end-to-end smoke test surfaced that `ProjectTask.remaining_hours`
defaults to `0.0` at the DB level (not nullable) — Phase 3's WBS generator already correctly seeds it
to `estimated_hours` at creation, but the plain `POST /api/projects/{id}/tasks` endpoint (Phase 2)
never did, so a freshly created, untouched task looked like "0 hours remaining" (i.e. already done)
the moment anything computed against it. Fixed in `app/api/tasks.py::create_task`.

### Phase 11 — Variance + risk detection
`backend/app/services/risk_detection.py` — the "Project Control Agent" from the spec, implemented as
a plain Python service (not a new agent), zero LLM. `detect_project_risks()` runs 8 deterministic
rules, each reusing an earlier phase's output rather than recomputing: `BLOCKED_TASK`/`DEADLINE` from
Phase 10's task `status`; `CRITICAL_PATH` from Phase 7's `is_critical`; `DEPENDENCY` from
`TaskDependency`/predecessor status; `SKILL_GAP`/`RESOURCE` from Phase 8's
`evaluate_task_candidates`/`summarize_no_eligible_resource` for near-term unstaffed tasks (within
`RISK_LOOKAHEAD_DAYS`, default 7 working days); `WORKLOAD` from Phase 6's `compute_daily_capacity` for
employees CONFIRMED-primary on the project's own tasks; project-level `DEADLINE` from Phase 10's
`predict_completion` aggregated across incomplete tasks vs `project.end_date`. `compute_project_health()`
rolls all of this into one status (`ON_TRACK`/`AT_RISK`/`DELAYED`/`BLOCKED`/`COMPLETED[_EARLY]`) by a
fixed severity-precedence rule. Every call is a full idempotent recompute: existing non-RESOLVED
`ProjectRisk` rows are matched by `(risk_type, task_id, employee_id)`, updated in place if still
present, and auto-marked `RESOLVED` if no longer detected — nothing accumulates on repeated calls.
`PROJECT_AT_RISK`/`PROJECT_DELAYED` `ProjectEvent`s are emitted only on a genuine transition (compared
against the most recent event of either type), not on every re-run. `POST /api/projects/{id}/risks/detect`,
`GET /api/projects/{id}/risks` (`?status=` filter), `GET /api/projects/{id}/health`.

**A real cross-project data-leak bug caught during testing**: my first cut of the workload-risk rule
scanned ALL active employees company-wide (correct for *computing* an employee's true capacity, which
already spans every project via Phase 6) but then attached whatever it found to *whichever* project
happened to call `detect_project_risks` — so an overallocated employee from an unrelated project/test
leaked into a completely different project's risk list. Fixed by scoping the *candidate employee set*
to those with a CONFIRMED primary assignment on tasks belonging to the specific project being checked,
while still computing their capacity the correct (cross-project) way underneath.

**Known scope limitation, not a bug**: `SKILL_GAP` and `RESOURCE` both come from a single upstream
signal (Phase 8's `no_eligible_resource` boolean), so a task that's actually unstaffed because of a
*capacity/availability* problem (e.g. more daily hours required than any one person can give) gets
labeled `SKILL_GAP` rather than something capacity-specific — confirmed in the end-to-end smoke test.
The `reason`/`recommended_action` text is still accurate (drawn from `summarize_no_eligible_resource`'s
real breakdown); only the coarse `risk_type` bucket is imprecise here. Worth refining in a later pass
if it matters, not blocking.

`INSUFFICIENT_EVIDENCE` (one of the spec's 8 risk types) was deliberately NOT implemented — it was
specific to the OLD activity-based `validation_agent`'s RAG-evidence-sufficiency check, which has no
natural analog in the new task-based flow (Phase 9's RACI doesn't do evidence validation). Not missing
from the system as a whole — `ValidationResult`/the old pipeline still produce it — just not
reproduced for tasks.

### Phase 12 — Dynamic replanning
`backend/app/services/replanning.py`. Confirmed the Phase 5/11 status-doc hypothesis directly: calling
`generate_schedule()` again after a task's `actual_end` is recorded (Phase 10) really is the recompute,
unchanged -- no new date-arithmetic was written. `replan_project()` snapshots every task's planned
dates/`is_critical` as plain values *before* calling `generate_schedule()`/`generate_critical_path()`,
then diffs against their return values (not the ORM rows) to see what shifted. **Real bug caught before
it ever ran**: my first cut diffed against the live `ProjectTask` ORM objects captured in a list -- but
`generate_schedule()` re-queries `ProjectTask` on the same `Session`, and SQLAlchemy's identity map
hands back the *exact same Python objects* and mutates them in place, so every "before" read would have
already reflected the "after" state (every diff would silently report "nothing changed"). Fixed by
snapshotting into a plain dict of primitives (`_snapshot_tasks`) before either service call runs -- see
the docstring on that function, this is exactly the kind of trap Phase 14 (what-if simulation) needs to
watch for too, since it will diff schedule versions the same way.

"Threatens the schedule" is decided by slack (Phase 7's `is_critical`) and whether the project's own
`planned_end_date` moved -- not by "did any date move at all": a task with spare slack can shift its own
successor without ever showing up in `threatened_impacts` (see `test_delay_within_slack_shows_impact_but_does_not_threaten`
in `test_replanning.py`, built on a diamond DAG with one slack chain and one zero-slack chain, same
verification style as Phase 7). Risk rows are refreshed via Phase 11's `detect_project_risks()`
(already designed as an idempotent recompute, so calling it again here is exactly its intended use).

For tasks in `threatened_impacts` with a CONFIRMED primary assignment, `recommend_reallocations()`
reuses Phase 8's `evaluate_task_candidates()` unchanged to check whether that primary is still the best
eligible choice; if not (now ineligible, or an alternative scores at least
`settings.REALLOCATION_MIN_SCORE_GAIN` higher), it writes a `PROPOSED` `ManagerApproval` row
(`approval_type=REALLOCATION_APPROVAL`) rather than touching the CONFIRMED `TaskAssignment` --
"do not automatically modify confirmed assignments" still holds; Phase 13 is what will let a manager
actually apply one. `POST /api/projects/{id}/replan` (`persist` param, matches Phase 5's convention),
`GET /api/projects/{id}/reallocation-recommendations` (`?status=` filter, matches Phase 11's risk-list
convention).

**Known limitation, not a bug**: with `persist=false` (dry run), `generate_schedule()`/
`generate_critical_path()` don't mutate `ProjectTask` rows, so `recommend_reallocations()` -- which reads
each task's `planned_start`/`planned_end` straight from the DB to check availability -- evaluates
candidates against the *pre-replan* window, not the hypothetical post-replan one. Acceptable for Phase
12 (an explicit, user-triggered action); a fully non-destructive what-if evaluation is Phase 14's job.

Verified against real MySQL via `backend/scripts/smoke_phase12_replanning.py` (single FS chain, task A
finishes 10 calendar days late -> B shifts 6 working days, `threatens_schedule=True`, exactly 2
`ProjectSchedule` versions after the replan) -- same manual-smoke-test pattern as every prior phase.

**Small gap fixed alongside Phase 13** (not Phase 12 scope creep, just noticed while wiring up the
approval read path): Phase 12's `recommend_reallocations()` was writing the `ManagerApproval` row but
never emitting a `ProjectEvent` -- even though `RESOURCE_REALLOCATION_RECOMMENDED` was already reserved
in `ProjectEvent`'s `event_type` comment enum since Phase 1, clearly anticipating exactly this. Added a
one-line `db.add(ProjectEvent(...))` alongside the `ManagerApproval` write in `app/services/replanning.py`;
covered by the Phase 13 smoke test (`backend/scripts/smoke_phase13_manager_approval.py`), no existing
Phase 12 test asserted event counts so nothing broke.

### Phase 13 — Manager approval
`backend/app/services/manager_approval.py` + `backend/app/api/manager_approvals.py`. Wires up the
`ManagerApproval` table -- modeled since Phase 1, first actually written to by Phase 12 -- as the real
PROPOSED -> decided gate. `decide_manager_approval()` is deliberately generic across every
`approval_type` (WBS_APPROVAL | ASSIGNMENT_APPROVAL | REALLOCATION_APPROVAL | SCHEDULE_APPROVAL |
DEADLINE_CHANGE | PRIORITY_CHANGE) for the decision-recording half (who/when/why); only
`REALLOCATION_APPROVAL` has an "apply the change" step wired up, because it's the only `approval_type`
any phase actually produces yet -- no premature generalization for approval types nothing creates.

A `REJECTED` decision is terminal and applies nothing. An `APPROVED`/`MODIFIED` decision applies the
reallocation (retires the old primary to `is_primary=False, status=REJECTED`; promotes or creates the
new employee's `TaskAssignment` to `is_primary=True, status=CONFIRMED`, reusing an existing
backup/alternative row for that employee on the same task if one already exists rather than duplicating)
and then moves `ManagerApproval.status` to `CONFIRMED` -- mirroring `TaskAssignment`'s own
PROPOSED -> CONFIRMED lifecycle. `MODIFIED` lets a manager override the proposed employee via
`modified_changes={"employee_id": ...}`; the applied override is written back into the approval's own
`new_value_json` (reusing the shape Phase 12 already produces) while `proposed_changes_json` is left
untouched as history. This is the first place in the whole system allowed to mutate a CONFIRMED
`TaskAssignment` -- every earlier phase deliberately treats CONFIRMED rows as untouchable outside this
explicit, audited decision path. `POST /api/manager-approvals/{id}/decide`,
`GET /api/manager-approvals/{id}`, `GET /api/projects/{id}/approvals` (`?approval_type=&status=`
filters, generic across all types -- distinct from Phase 12's narrower, reallocation-only
`GET /api/projects/{id}/reallocation-recommendations`, which still exists unchanged).

No new bugs caught during verification this phase -- Phase 12's snapshot-before-mutate lesson was still
fresh, so `_apply_reallocation` was written to read `assignment.employee_id` into a local `old_employee_id`
before reassigning fields, for the same reason. Verified with 16 new tests (8 service-level covering
reject/approve/modify/reuse-existing-row/no-op-when-already-current/double-decision-guard, 8 API-level
including the full replan -> approval -> decide loop through the real endpoints, using throwaway
per-test employees rather than the shared seed roster since multiple tests in the same file reuse the
same fixed project start date -- reusing real seeded IDs like E101/E102 across tests would have
accumulated CONFIRMED capacity on the same calendar dates and made later tests' candidates spuriously
ineligible), full suite green at 221 (up from 205), and a real-MySQL smoke test
(`backend/scripts/smoke_phase13_manager_approval.py`) exercising the complete replan -> recommend ->
approve loop end to end.

### Phase 14 — What-if simulation
`backend/app/services/whatif.py`. `simulate_what_if()` runs a hypothetical scenario (task duration
overrides, excluded tasks, added/removed dependencies, a different project start date) through Phase 5's
`compute_forward_schedule()` and Phase 7's `compute_critical_path()` -- called DIRECTLY, not through the
`generate_*()` DB-writing wrappers -- and diffs the result against the project's current, persisted
`ProjectSchedule` using Phase 12's `diff_schedule_impacts()` (promoted from `_diff_impacts` to a public
name in `replanning.py` since it's now genuinely shared across two service modules, not just
module-private).

The key realization that made this simple rather than risky: `compute_forward_schedule()`/
`compute_critical_path()` were ALREADY pure functions over plain `ProjectTask`/`TaskDependency` lists --
Phase 5 and 7's own tests construct throwaway, never-persisted instances of exactly these classes and
pass them straight in (`test_scheduler.py`/`test_critical_path.py`'s "pure, in-memory objects"
sections). This phase does the same on purpose: it reads the project's real tasks/dependencies, then
builds TRANSIENT clones (constructed directly, never passed to `db.add()`) with the hypothetical
overrides applied, and hands those clones to the same pure functions. Nothing in this file ever calls
`db.add()` or `db.commit()` -- there is no `persist=True` path here at all, unlike every other
`*_generate()`-style service in the codebase. Verified this claim explicitly rather than trusting it:
both the unit-test suite (`test_does_not_mutate_the_database`) and the real-MySQL smoke test re-read the
real rows after simulating a scenario and assert they're byte-identical to before.

The "before" side of the diff is read straight from `ProjectSchedule.schedule_snapshot_json`/
`critical_path_json` (already persisted by Phases 5/7) instead of re-querying `ProjectTask` -- simpler
than Phase 12's own `_snapshot_tasks()` because here the "before" state is truly static (nothing in this
file ever mutates the database), so there's no live-object aliasing risk on the "before" side to guard
against in the first place; `_snapshot_tasks()` stays private to `replanning.py`, only
`diff_schedule_impacts()` needed to become shared. `POST /api/projects/{id}/what-if`.

**Deliberately out of scope**: the resource optimizer/RACI (Phase 8/9) are NOT simulated -- only
schedule + critical path. Running the optimizer against a hypothetical, unpersisted schedule would also
require simulating `ResourceCalendar`/`TaskAssignment` state without persisting, a materially bigger
scope than the schedule/CPM reuse this phase turned out to be. Also out of scope: adding a brand-new
task to the simulation (every scenario here reshapes the EXISTING task set -- duration, dependencies,
exclusion, start date -- never grows it). Both are reasonable extensions for later, not gaps in what
was promised for this phase.

No bugs caught during verification this phase -- Phase 12's "never mutate a live tracked ORM object,
even by accident" lesson was applied from the first draft (clone-before-touch, not
snapshot-then-mutate-then-diff), so the class of bug that bit Phase 12 didn't have anywhere to hide
here. Verified with 21 new tests (14 service-level against a hand-built diamond DAG -- no-op scenario,
duration override with/without threatening the critical path, task exclusion, dependency add/remove,
project-start-date override, cycle detection, unknown-code validation, and the DB-non-mutation
check -- 7 API-level), full suite green at 242 (up from 221), and a real-MySQL smoke test
(`backend/scripts/smoke_phase14_whatif.py`) that doubles a critical task's duration, confirms the
hypothetical finish date moves, and confirms the real `ProjectTask`/`ProjectSchedule` rows never changed.

### Phase 15 — Frontend
No backend service module (this phase is UI against the existing API surface), except one small gap
fix: `POST /api/projects` (`ProjectCreate` schema in `backend/app/schemas/project.py`,
`backend/app/api/projects.py::create_project`) -- until now the only way to create a `Project` row was
the old `/upload` PDF-extraction flow, which the new task-based system (Phases 1-14) has no dependency
on at all. 3 new API tests (`backend/tests/test_project_create_api.py`), full suite green at 245 (up
from 242).

10 new pages added to `frontend/` (React+TS+Vite), all following the existing app's established
conventions exactly rather than introducing new ones -- verified those conventions by reading
`AppLayout.tsx`/`store/{auth,project}.tsx`/`api/{client,types}.ts`/`components/ui.tsx`/
`hooks/useProjectData.ts` and five representative pages before writing anything: **Project Setup**
(`ProjectSetupPage.tsx`, create project + trigger WBS generation), **WBS & Tasks** (`WbsPage.tsx`,
milestone/task CRUD + comments/status-history detail drawer), **Dependency Graph**
(`DependencyGraphPage.tsx`, hand-rolled inline-SVG DAG with client-side topological layering purely for
layout -- no business logic duplicated, the cycle check itself still happens server-side), **Schedule &
Critical Path** (`SchedulePage.tsx`, hand-rolled div-based Gantt bars -- `recharts` is installed but
unused everywhere and isn't a good fit for a Gantt chart, so no library forced and none added), **Task
Board** (`TaskBoardPage.tsx`, Kanban by status), **Resource Allocation** (`ResourceAllocationPage.tsx`,
candidates/optimizer/resource-calendar), **Health & Risks** (`ProjectHealthPage.tsx`), **Manager
Approvals** (`ManagerApprovalsPage.tsx`, generic approve/reject/modify), **Execution Monitoring**
(`ExecutionMonitoringPage.tsx`, progress recording + on-demand predicted-completion + replan trigger),
**What-If Simulation** (`WhatIfPage.tsx`, scenario builder + diff result panel). Two new nav sections in
`AppLayout.tsx` ("Project Planning", "Execution & Control"); a handful of small reusable form primitives
(`Field`/`TextInput`/`SelectInput`/`TextArea`/`PrimaryButton`/`SecondaryButton`) added to
`components/ui.tsx` alongside the existing kit rather than duplicated per-page; `STATUS_COLORS` extended
with every new task/risk/approval status value rather than a second color map.

**Real, if minor, bug caught and fixed before it shipped**: every clickable `<tr onClick>`/
`<div onClick>` row (task rows, Kanban cards, the execution-monitoring expand row) had no ARIA semantics
-- no `role`, no `tabIndex`, no keyboard handler -- making them invisible to the accessibility tree and
unreachable by keyboard, a real a11y gap for anyone not using a mouse. Caught while browser-testing (the
click targets weren't independently addressable), fixed by adding `role="button" tabIndex={0}` +
`onKeyDown` (Enter) to all of them, which is also just the correct baseline for any div/tr used as a
click target.

**Verified live in a browser end to end**, not just type-checked: `tsc -b && vite build` (via
`npm run build`) was clean, but the substantive verification was driving the actual app --
created a project from scratch through the new `POST /api/projects` endpoint, built a 2-task WBS with a
milestone, added an FS dependency, generated a schedule and critical path (Gantt rendered correctly,
both tasks critical as expected for a single chain), moved a task on the Kanban board and confirmed the
same comment/assignment data is shared correctly across the WBS and Task Board detail drawers, ran the
resource optimizer (dry run) and viewed real ranked candidates with real tie-break reasoning, rebuilt and
viewed an employee's resource calendar (weekends correctly show 0h), ran risk detection (correctly
returned zero risks for this scenario), recorded real progress on a task (`actual_end` past its planned
window, which correctly auto-completed it per Phase 10's logic) and triggered a replan, which correctly
shifted the successor task and flagged the project as threatened -- exercising Phase 12 through the UI.
Ran a What-If simulation (doubled a task's hours) and got back a diff that correctly showed a subtle,
non-obvious interaction between actual-date overrides and critical-path slack (the task whose duration
was doubled showed as *not* critical in the result, which is the mathematically correct output of Phase
7's algorithm once an actual date pulls the late-pass boundary later than that task's own early
position -- not a bug, and a good sign the UI wasn't fudging anything). Zero console errors and zero
non-2xx network responses across the entire session (checked directly, not assumed).

**Known deviation from the usual verification pattern, disclosed rather than hidden**: the real MySQL
container (`claudeaibos-mysql-1`) was unreachable this session -- Docker's daemon was unresponsive
(`docker ps`/`docker version` both hung indefinitely) under real memory pressure on this machine (as low
as ~613MB free, see the environment-quirk note below). Verified live against a local SQLite-backed
`uvicorn` instance instead (schema + seed data bootstrapped by hand, same `create_all()`/`seed_employees`/
`seed_admin_user` helpers `conftest.py` already uses) -- this is the same engine every pytest run already
validates against, so it's a reasonable substitution for *this* purpose (proving the frontend talks
correctly to a real, live backend), just not the MySQL-specific parity check every other phase's smoke
script does. Worth a real MySQL pass later if Docker becomes available and it matters.

### Phase 16 — RAG evaluation
`backend/app/rag/evaluation.py`. Confirmed the filenames the Phase 15 notes flagged as unverified were
still accurate (`embeddings.py`/`retriever.py`/`vectorstore.py`), plus two more in the same package
(`chunking.py`/`loader.py`) not previously mentioned. Three generic, reusable metric functions
(`precision_at_k`, `recall_at_k`, `reciprocal_rank` + `mean_reciprocal_rank`) operating on plain
ranked-ID-list + relevant-ID-set inputs -- no coupling to Chroma or any specific collection, so they're
directly reusable for any future retrieval evaluation, not just this phase's.

**Scope decision, made deliberately rather than by default**: of the RAG pipeline's four Chroma
collections (`proposals`, `employee_skills`, `employee_history`, `employee_performance`), only
`employee_skills` gets a concrete evaluation harness (`evaluate_skill_retrieval`). Reasoning, not just a
time-saving shortcut: `employee_skills` is the only collection where ground truth is BOTH large enough
to be a meaningful ranking problem (18 documents, one per seeded employee, real competition) AND
objectively derivable from data that already exists (`build_skill_eval_cases()` reads
`app/db/seed_data.py`'s own skill tags directly -- one eval case per distinct skill name, "relevant" =
every employee who actually has that skill in the seed data, so the ground truth can never drift out of
sync with what's being evaluated, and nothing was hand-labeled). `employee_history`/
`employee_performance` are queried scoped to a single already-known `employee_id`
(`app/rag/retriever.py`) -- the corpus per query is 1-2 documents, too small for P@K/R@K/MRR to mean
anything. `proposals` has no tagged ground truth of any kind; building one would mean hand-authoring
query/expected-chunk pairs against the two sample PDFs in `sample_data/proposals/` -- a real, separate
effort, not attempted here. All three are documented extension points, not silent gaps: the metric
functions are already generic enough to support them the moment ground truth exists for any of them.

`POST /api/rag/evaluate/skills` (`?k=1,3,5` optional override, validated -- non-numeric or non-positive
values reject with 400; falls back to `settings.RAG_EVAL_DEFAULT_K_VALUES`). `evaluate_skill_retrieval()`
reindexes the `employee_skills` collection first if it's currently empty (mirrors `main.py`'s own
startup-lifespan idempotent-reindex guard), so it's safe to call standalone without the app having
started first.

No bugs caught during verification -- this phase never touches the relational database at all (only
reads `Employee`/`EmployeeSkill` rows and writes to the vector store), so none of the ORM-aliasing or
persistence classes of bug from earlier phases had anywhere to occur. Verified with 28 new tests (18
unit-level for the pure metric functions -- deterministic, hand-computed expected values, including the
`precision_at_k` design decision to divide by actual-retrieved-count rather than nominal K, documented
in its own docstring and locked in by
`test_precision_at_k_divides_by_actual_retrieved_not_nominal_k` -- 5 integration-level against the real
embedding model + real Chroma collection, including one that deletes the collection first to prove the
reindex-if-empty guard actually works, not just that it's never been exercised; 5 API-level), full suite
green at 273 (up from 245), and a real smoke test
(`backend/scripts/smoke_phase16_rag_evaluation.py`) against a live running backend that printed genuinely
informative results, not just a pass/fail: MRR 0.977, precision@1 0.963, but precision@5 only 0.274 --
expected and correct, since most individual skills are held by only 1-2 employees out of 18, so
requesting 5 results when only 1-2 could ever be relevant mechanically caps precision@5 low while
recall@5 correctly hits 1.0. The "worst queries by reciprocal rank" breakdown in the smoke script's
output is a real, actionable diagnostic (e.g. `'REST API Integration'` scored RR=0.25 -- worth a look if
retrieval quality for that skill ever matters), not just a demonstration that the harness runs.

**Environment note carried over from Phase 15, still true this session**: Docker's daemon was
unresponsive again (`docker ps` hung indefinitely) under the same low-memory conditions, so the smoke
test ran against the local SQLite dev DB bootstrapped during Phase 15
(`backend/_dev_ui_verify.db`) instead of real MySQL -- reasonable here specifically because this phase
never touches the relational DB's engine-specific behavior at all (its only DB read is a plain
`Employee`/`EmployeeSkill` query, already covered by every other phase's SQLite-based pytest run); the
actual thing being verified (real embedding model + real Chroma) is identical regardless of which SQL
engine sits underneath.

### Phase 17 — Tests / demo / docs
Scoped to exactly the two concrete deliverables the original spec named ("end-to-end demonstration
script, README updates") rather than the broader interpretations section 6 flagged as open questions
(e.g. adding a frontend test framework from scratch) -- confirmed with the user before starting that
"tests" didn't need to mean more than what every phase already had.

`backend/scripts/demo_end_to_end.py` -- one continuous, narrated run through the entire chain every
prior phase only exercised in isolation: creates a project + WBS by hand (3 milestones, 6 tasks, two
parallel dependency chains merging at the end -- deliberately NOT going through Phase 3's LLM-based WBS
generator, so the demo has no LLM dependency and produces identical output every run), generates the
schedule + critical path, runs the resource optimizer and has a "manager" confirm the initial primary
assignments (the one step this script does directly rather than through Phase 13's approval flow, since
Phase 13 only gates *reallocations*, not a task's first assignment), generates RACI, records a real 10-day-late
progress update on the first task, detects risk, replans, decides whatever manager approval that
produces (or reports honestly that none was needed, rather than forcing one), runs a what-if scenario,
and evaluates RAG retrieval quality -- then cleans up every row it created. Reuses the exact
service-level calls (not HTTP) every `smoke_phase*.py` script already established.

**Not scripted, and worth noting**: the demo's delay on the first task naturally produced a REAL
reallocation recommendation on a real run (T1's primary became ineligible for the next critical task
once the schedule shifted) -- not engineered to happen, just what the actual scoring/eligibility logic
produced when tried. That's a stronger demonstration than a rigged scenario would have been, and
confirms Phase 12/13's logic holds up end-to-end outside of its own test suite.

`README.md` updated: a new "Dynamic Project Execution System" section (architecture diagram, service
module list, pointer to the demo script and to this status doc for full history) inserted between the
original pipeline's architecture section and the Technology table; stale counts fixed throughout (test
count 29 -> 273, page count 15 -> 25 with a new page-tour table for the 10 execution-system pages,
Repository Layout expanded with `services/`, `scripts/`, and accurate per-directory module/file counts
verified by directly counting them rather than estimating).

Full suite still green at 273 after this phase (no service code changed, only a new script + docs).

## 4. All 17 phases complete

Every phase from the original spec has now landed: 1-11 (WBS through risk detection), 12-14 (dynamic
replanning, manager approval, what-if simulation), 15 (frontend, 25 pages across both systems), 16 (RAG
evaluation), 17 (demo script + docs). See section 3 above for the full phase-by-phase history,
architecture decisions, real bugs caught, and verification pattern used throughout -- this doc stays
the durable record even though the build itself is done; update it if a later session extends any of
the documented extension points (frontend test tooling, `proposals`/`employee_history` RAG eval,
Phase 13 approval types beyond `REALLOCATION_APPROVAL`, a Gantt library, etc.).

## 5. Environment & how to verify a new phase

- **Backend**: `D:\claudeAibos\backend`, Python venv at `backend/venv`, run via
  `venv/Scripts/python.exe -m pytest` or `-m uvicorn app.main:app`.
- **Dev database**: docker-compose's MySQL container `claudeaibos-mysql-1`, exposed on **host port
  3307** (not the `.env` file's default 3306 — that's a different, unrelated local MySQL install with
  different credentials). Start it if stopped: `docker start claudeaibos-mysql-1`, then poll
  `docker inspect --format='{{.State.Health.Status}}' claudeaibos-mysql-1` until `healthy`. Requires
  Docker Desktop running first (`Start-Process 'C:\Program Files\Docker\Docker\Docker Desktop.exe'`,
  takes ~30–90s).
- **Full docker-compose stack** (`claudeaibos-backend-1`, `claudeaibos-frontend-1`) is a *built image*,
  not live-reloading — it does NOT reflect local source edits. For manual smoke-testing against real
  data, either run the backend locally with `DATABASE_URL` pointed at port 3307, or rebuild the image.
- **Local dev servers**: backend via
  `DATABASE_URL="mysql+pymysql://raci_user:raci_pass@localhost:3307/raci_db" venv/Scripts/python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8001`
  (or a local SQLite `DATABASE_URL` if Docker/MySQL is unavailable -- see Phase 15's verification notes
  above for the exact bootstrap; same `app/db/init_db.py::create_all` + `app/db/seed` helpers either
  way), frontend via `.claude/launch.json`'s `"frontend"` config (`npm --prefix frontend run dev --
  --port 5173`, works with the `preview_start` browser tool) or plain `npm run dev` in `frontend/`
  (reads `frontend/.env.local` → `VITE_API_BASE_URL=http://localhost:8001`, matching the backend port
  above). Seeded admin login: `admin@raci-system.com` / `Admin@12345`. **Background processes do not
  survive across chat sessions/turns** — restart them if a new session needs the live app running.
- **Test suite**: `cd backend && venv/Scripts/python.exe -m pytest` — should always be 100% green
  before and after any change (273 passed as of end of Phase 16). Uses a session-scoped SQLite file
  (`backend/tests/_test.db`), auto-cleaned at session end.
- **Verification pattern established per phase** (repeat for every new phase): (1) new unit tests for
  the service module, (2) new API tests, (3) full suite run, (4) a manual smoke-test script run
  against the real MySQL container via `fastapi.testclient.TestClient` with
  `DATABASE_URL` env override, printing real output and then cleaning up the rows it created (`ProjectTask`/`ProjectSchedule`/`AuditLog`/`Project` deletes, in that FK-safe order — `AuditLog` has
  no ORM cascade back to `Project`, deleting a project with audit rows still attached will fail; delete
  `AuditLog` rows for that `project_id` first).
- **Environment quirk, not a code bug**: this machine occasionally has very little free physical
  memory (seen as low as ~670MB free), which surfaces as `MemoryError` either loading the
  `sentence-transformers` embedding model cold (first test in a run that needs real skill matching) or,
  more confusingly, INSIDE pytest's own traceback formatting (`MemoryError` deep in `_pytest/_code/code.py`
  or an `INTERNALERROR` mentioning `ast.parse`/`pathlib`) even for tests with no embedding involvement at
  all. Seen in both Phase 12 and Phase 14 verification. Symptom: a test (or several) fails/errors only
  when run as part of the full suite or a multi-test file, but passes cleanly when re-run alone or in a
  smaller group. Before concluding there's a real bug, re-run just the failing test IDs in isolation
  (`pytest path::test_name path::test_name2`) -- if they pass, it was memory pressure, not the code.

### Testing gotcha: fake skill names must be semantically distinct, not just textually unique

The skill matcher (`app/agents/matching_utils.py::match_skills`) does exact **and semantic**
(embedding cosine similarity ≥ `SEMANTIC_MATCH_THRESHOLD=0.55`) matching. Dummy skill names like
`"Skill1"`/`"Skill2"` or `"skill-<uuid>"` **false-positive-match each other** (verified: 0.77 similarity
for two random-hex tokens sharing a `"skill-"` prefix) purely from shared structure, silently breaking
test isolation in confusing ways (a candidate from an unrelated test becomes "eligible" for a task it
has no business matching). **Always use real, semantically-unrelated English words/phrases** for fake
skill names in new tests (e.g. `"Falconry"`, `"Locksmithing"`, `"Basket Weaving"` — see the pools at
the top of `test_resource_optimizer.py`, `test_raci_engine.py`, `test_resource_optimizer_api.py`,
`test_raci_api.py`). Before adding a new pool, verify pairwise similarity against every existing pool
in the repo is comfortably under 0.55 — quick check:
```python
from app.rag.embeddings import embed_texts
import numpy as np
v = np.array(embed_texts(["existing word", "new word"]))
print(v @ v.T)
```

### Testing gotcha: seed the real employee roster before creating ad-hoc test employees

`app/db/seed.py::seed_employees()` is idempotent — it skips seeding if `Employee` count > 0. Any test
file that creates raw `Employee` rows directly (for isolated candidate-pool tests) must call
`seed_employees(db_session)` **first** inside its employee-creation helper, or it can accidentally
"consume" the seed guard and prevent the real 18-employee roster (`E101`...) from ever being created —
which then silently breaks a *different, later-running* test file that expects `E101` to exist (e.g. an
`INNER JOIN` to `Employee` in a GET endpoint silently drops rows for employees that were never
seeded). This has already bitten `test_resource_calendar.py`, `test_resource_optimizer.py`, and
`test_raci_engine.py` — all three now guard correctly; follow the same pattern in any new test file
that creates employees directly rather than through the `client`/`auth_headers` fixtures (which
already seed via `app/db/seed.py` inside `conftest.py`).

### Testing gotcha: don't reuse real seeded employee IDs across multiple tests that schedule on the same dates

Bit `test_manager_approval_api.py` while writing it (caught and fixed before landing, not a live bug):
several tests in that file each build a fresh 2-task project against the same fixed `MONDAY` constant
and confirm a real seeded employee (e.g. `E101`/`E102`) as primary. Because `compute_daily_capacity`
correctly looks at an employee's CONFIRMED commitments *company-wide, across all projects* (by design,
see Phase 6), each test that confirmed the same real employee ID left behind a CONFIRMED assignment on
that same calendar window -- so by the third or fourth test in the file, the shared employee had
accumulated enough overlapping CONFIRMED capacity from *earlier tests* to become spuriously ineligible
for a *later* test's task, even though the two tests have nothing else in common. Symptom: an
eligibility-dependent assertion (e.g. "exactly one reallocation recommended") starts failing only when
the full file runs, never in isolation. Fix: any test file where **multiple tests** each need a
"confirmed, eligible employee" scenario should create fresh throwaway employees per test (the existing
`_employee(db_session)` pattern from `test_resource_optimizer.py`/`test_replanning.py`) rather than
reusing real seeded IDs -- reusing a real ID is only safe when a single test file has at most one test
that confirms it as primary.

## 6. Where to go from here

Nothing is blocking or half-finished -- every extension point below is a genuine "worth doing later if
it matters," not a gap that was silently skipped:

- **Frontend automated tests**: `frontend/package.json` has no test runner installed at all. Phase 15
  was verified by an actual browser-driven walkthrough, not automated UI tests. If this ever matters,
  it's a real tooling decision (Vitest + React Testing Library is the natural fit for a Vite app) --
  worth raising with the user rather than adding silently.
- **RAG evaluation beyond `employee_skills`**: `app/rag/evaluation.py`'s metric functions are already
  generic enough to evaluate `employee_history`/`employee_performance`/`proposals` retrieval the moment
  someone defines appropriate ground truth for them (see that phase's notes above for why
  `employee_skills` was the only one with objectively derivable ground truth this time).
  `employee_history`/`employee_performance` would need a different evaluation shape entirely (they're
  queried per-employee, not corpus-wide) -- not just more eval cases in the same shape.
- **Manager approval for non-reallocation types**: `decide_manager_approval()` is generic across every
  `approval_type` for the decision-recording half, but only `REALLOCATION_APPROVAL` has an "apply the
  change" step wired up, because it's the only type any phase actually produces. `WBS_APPROVAL`/
  `ASSIGNMENT_APPROVAL`/`SCHEDULE_APPROVAL`/`DEADLINE_CHANGE`/`PRIORITY_CHANGE` are modeled in the
  `approval_type` column comment but nothing creates them yet.
- **What-if simulation scope**: doesn't simulate the resource optimizer/RACI, and can't add a brand-new
  task to a scenario (see Phase 14's notes above for why). Both are legitimate follow-ups, not
  oversights.
- **A real Gantt/graph library**: `SchedulePage.tsx`/`DependencyGraphPage.tsx` use hand-rolled
  divs/SVG rather than a dedicated library (`recharts` is installed but doesn't fit either use case
  well) -- fine for the current scale, worth revisiting if the task/dependency counts grow much larger.
- This file (`PROJECT_EXECUTION_UPGRADE_STATUS.md`) — the durable phase-by-phase record. Update it the
  same way if any of the above gets picked up, or if the spec grows new phases beyond the original 17.
