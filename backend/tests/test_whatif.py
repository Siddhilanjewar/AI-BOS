import datetime as dt

import pytest

from app.models.execution import ProjectSchedule, ProjectTask, TaskDependency
from app.models.project import Project
from app.services.critical_path import generate_critical_path
from app.services.scheduler import SchedulingError, generate_schedule
from app.services.whatif import simulate_what_if


def _next_monday(d: dt.date) -> dt.date:
    while d.weekday() != 0:
        d += dt.timedelta(days=1)
    return d


MONDAY = _next_monday(dt.date(2026, 1, 1))


def _project(db_session) -> Project:
    p = Project(name="What-If Test", status="UPLOADED", start_date=MONDAY)
    db_session.add(p)
    db_session.commit()
    return p


def _task(db_session, project_id, code, hours) -> ProjectTask:
    t = ProjectTask(project_id=project_id, task_code=code, name=code, estimated_hours=hours, remaining_hours=hours)
    db_session.add(t)
    db_session.commit()
    return t


def _dep(db_session, pred_id, succ_id, dep_type="FS") -> TaskDependency:
    d = TaskDependency(predecessor_task_id=pred_id, successor_task_id=succ_id, dependency_type=dep_type)
    db_session.add(d)
    db_session.commit()
    return d


def _diamond_with_slack(db_session, project_id):
    """A(5d) -> B(3d) -> F(1d)  [critical chain, 9 working days total]
    A(5d) -> C(1d) -> E(1d)    [C/E chain, 7 working days total -> 2 days slack]
    Schedules + computes critical path for real so there's a current
    ProjectSchedule to simulate against."""
    a = _task(db_session, project_id, "A", 40)
    b = _task(db_session, project_id, "B", 24)
    f = _task(db_session, project_id, "F", 8)
    c = _task(db_session, project_id, "C", 8)
    e = _task(db_session, project_id, "E", 8)
    dep_ab = _dep(db_session, a.id, b.id)
    dep_bf = _dep(db_session, b.id, f.id)
    dep_ac = _dep(db_session, a.id, c.id)
    dep_ce = _dep(db_session, c.id, e.id)

    generate_schedule(db_session, project_id)
    generate_critical_path(db_session, project_id)
    for t in (a, b, f, c, e):
        db_session.refresh(t)
    return (
        {"A": a, "B": b, "F": f, "C": c, "E": e},
        {"AB": dep_ab, "BF": dep_bf, "AC": dep_ac, "CE": dep_ce},
    )


# --- validation -------------------------------------------------------------

def test_requires_existing_schedule(db_session):
    project = _project(db_session)
    _task(db_session, project.id, "A", 8)
    with pytest.raises(ValueError, match="no generated schedule"):
        simulate_what_if(db_session, project.id)


def test_unknown_task_code_in_overrides_raises(db_session):
    project = _project(db_session)
    _diamond_with_slack(db_session, project.id)
    with pytest.raises(ValueError, match="Unknown task_code"):
        simulate_what_if(db_session, project.id, task_hour_overrides={"NOPE": 10})


def test_unknown_dependency_id_in_remove_raises(db_session):
    project = _project(db_session)
    _diamond_with_slack(db_session, project.id)
    with pytest.raises(ValueError, match="Unknown dependency id"):
        simulate_what_if(db_session, project.id, remove_dependency_ids=[999999])


def test_excluding_every_task_raises(db_session):
    project = _project(db_session)
    tasks, _ = _diamond_with_slack(db_session, project.id)
    with pytest.raises(ValueError, match="every task"):
        simulate_what_if(db_session, project.id, exclude_task_codes=[t.task_code for t in tasks.values()])


def test_add_dependency_with_unknown_task_code_raises(db_session):
    project = _project(db_session)
    _diamond_with_slack(db_session, project.id)
    with pytest.raises(ValueError, match="Unknown task_code"):
        simulate_what_if(
            db_session, project.id,
            add_dependencies=[{"predecessor_task_code": "F", "successor_task_code": "NOPE"}],
        )


def test_add_dependency_creating_a_cycle_raises(db_session):
    project = _project(db_session)
    _diamond_with_slack(db_session, project.id)
    with pytest.raises(SchedulingError):
        simulate_what_if(
            db_session, project.id,
            add_dependencies=[{"predecessor_task_code": "F", "successor_task_code": "A"}],
        )


# --- no-op scenario matches the current schedule exactly -------------------------

def test_noop_scenario_matches_current_schedule(db_session):
    project = _project(db_session)
    tasks, _ = _diamond_with_slack(db_session, project.id)

    result = simulate_what_if(db_session, project.id)

    assert result["impacts"] == []
    assert result["hypothetical_planned_end_date"] == result["current_planned_end_date"]
    assert result["hypothetical_critical_path"] == result["current_critical_path"]
    assert set(result["current_critical_path"]) == {"A", "B", "F"}


# --- task duration override -------------------------------------------------------

def test_task_hour_override_shifts_downstream_and_extends_project(db_session):
    project = _project(db_session)
    tasks, _ = _diamond_with_slack(db_session, project.id)

    result = simulate_what_if(db_session, project.id, task_hour_overrides={"B": 24 + 8})  # +1 working day

    f_impact = next(i for i in result["impacts"] if i["task_code"] == "F")
    assert f_impact["direction"] == "DELAYED"
    assert f_impact["is_critical"] is True
    assert result["hypothetical_planned_end_date"] > result["current_planned_end_date"]
    assert result["scenario"]["task_hour_overrides"] == {"B": 32}


def test_task_hour_override_within_slack_does_not_change_critical_path(db_session):
    project = _project(db_session)
    tasks, _ = _diamond_with_slack(db_session, project.id)

    # C has ~2 working days of slack; adding one day of work to it shouldn't
    # touch the project's critical path or overall finish date.
    result = simulate_what_if(db_session, project.id, task_hour_overrides={"C": 16})

    assert result["hypothetical_critical_path"] == result["current_critical_path"]
    assert result["hypothetical_planned_end_date"] == result["current_planned_end_date"]
    e_impact = next((i for i in result["impacts"] if i["task_code"] == "E"), None)
    assert e_impact is not None
    assert e_impact["is_critical"] is False


# --- excluding a task -------------------------------------------------------------

def test_exclude_task_drops_its_dependents_constraint(db_session):
    project = _project(db_session)
    tasks, _ = _diamond_with_slack(db_session, project.id)

    result = simulate_what_if(db_session, project.id, exclude_task_codes=["C"])

    assert "C" not in result["hypothetical_critical_path"]
    assert all(i["task_code"] != "C" for i in result["impacts"])
    # E no longer depends on anything -> starts at the project anchor, well
    # before its original (C-constrained) start.
    e_impact = next(i for i in result["impacts"] if i["task_code"] == "E")
    assert e_impact["direction"] == "ADVANCED"


# --- adding a dependency -----------------------------------------------------------

def test_add_dependency_pushes_successor_out(db_session):
    project = _project(db_session)
    tasks, _ = _diamond_with_slack(db_session, project.id)

    result = simulate_what_if(
        db_session, project.id,
        add_dependencies=[{"predecessor_task_code": "F", "successor_task_code": "E"}],
    )

    e_impact = next(i for i in result["impacts"] if i["task_code"] == "E")
    assert e_impact["direction"] == "DELAYED"
    assert result["scenario"]["add_dependencies"] == [
        {"predecessor_task_code": "F", "successor_task_code": "E", "dependency_type": "FS", "lag_hours": 0.0}
    ]


# --- removing a dependency ----------------------------------------------------------

def test_remove_dependency_frees_the_successor(db_session):
    project = _project(db_session)
    tasks, deps = _diamond_with_slack(db_session, project.id)

    result = simulate_what_if(db_session, project.id, remove_dependency_ids=[deps["AC"].id])

    c_impact = next(i for i in result["impacts"] if i["task_code"] == "C")
    assert c_impact["direction"] == "ADVANCED"
    # C is no longer constrained by A at all -- it starts right at the project anchor.
    assert c_impact["new_planned_start"] == MONDAY.isoformat()
    assert c_impact["new_planned_start"] != c_impact["old_planned_start"]


# --- project start date override ----------------------------------------------------

def test_project_start_date_override_shifts_every_task(db_session):
    project = _project(db_session)
    tasks, _ = _diamond_with_slack(db_session, project.id)
    new_start = MONDAY + dt.timedelta(days=14)

    result = simulate_what_if(db_session, project.id, project_start_date_override=new_start)

    assert len(result["impacts"]) == 5  # every task shifts
    assert all(i["direction"] == "DELAYED" for i in result["impacts"])
    assert result["hypothetical_planned_end_date"] > result["current_planned_end_date"]


# --- never touches the database -----------------------------------------------------

def test_does_not_mutate_the_database(db_session):
    project = _project(db_session)
    tasks, deps = _diamond_with_slack(db_session, project.id)
    original_b_hours = tasks["B"].estimated_hours
    original_f_start = tasks["F"].planned_start
    schedule_count_before = db_session.query(ProjectSchedule).filter(ProjectSchedule.project_id == project.id).count()
    dep_count_before = db_session.query(TaskDependency).count()

    simulate_what_if(
        db_session, project.id,
        task_hour_overrides={"B": 100},
        exclude_task_codes=["C"],
        add_dependencies=[{"predecessor_task_code": "F", "successor_task_code": "E"}],
        remove_dependency_ids=[deps["AC"].id],
        project_start_date_override=MONDAY + dt.timedelta(days=30),
    )

    db_session.expire_all()
    b = db_session.get(ProjectTask, tasks["B"].id)
    f = db_session.get(ProjectTask, tasks["F"].id)
    assert b.estimated_hours == original_b_hours
    assert f.planned_start == original_f_start
    assert db_session.query(ProjectSchedule).filter(ProjectSchedule.project_id == project.id).count() == schedule_count_before
    assert db_session.query(TaskDependency).count() == dep_count_before
    assert db_session.query(TaskDependency).filter(
        TaskDependency.predecessor_task_id == tasks["A"].id, TaskDependency.successor_task_id == tasks["C"].id,
    ).count() == 1  # the AC dependency is still there -- "removal" was hypothetical only
