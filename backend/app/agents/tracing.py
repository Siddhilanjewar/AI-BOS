"""Persists an AgentRun row for every node execution, powering the AI Agent
Activity page and the audit trail. Real execution timing, not simulated."""
import time
from contextlib import contextmanager
from datetime import datetime, timezone

from app.models.agent_run import AgentRun

_sequence_counter = {"n": 0}


@contextmanager
def trace_agent(db, project_id: int, agent_name: str, input_payload: dict):
    _sequence_counter["n"] += 1
    seq = _sequence_counter["n"]
    run = AgentRun(
        project_id=project_id,
        agent_name=agent_name,
        status="RUNNING",
        input_json=input_payload,
        started_at=datetime.now(timezone.utc),
        sequence=seq,
    )
    db.add(run)
    db.commit()
    db.refresh(run)

    start = time.perf_counter()
    result_holder: dict = {}
    try:
        yield result_holder
        run.status = "COMPLETED"
    except Exception as exc:  # noqa: BLE001
        run.status = "FAILED"
        run.decision = f"Agent failed: {exc}"
        raise
    finally:
        elapsed_ms = int((time.perf_counter() - start) * 1000)
        run.execution_time_ms = elapsed_ms
        run.finished_at = datetime.now(timezone.utc)
        run.output_json = result_holder.get("output")
        run.decision = result_holder.get("decision", run.decision)
        run.evidence_json = result_holder.get("evidence")
        run.confidence = result_holder.get("confidence")
        db.add(run)
        db.commit()
