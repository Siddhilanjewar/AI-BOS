"""Shared LangGraph pipeline state. Kept as a single TypedDict-like object
threaded through every node. No checkpointer is used (results are persisted
directly to MySQL as each node runs), so the state only needs to be a valid
in-process Python object, not fully serializable."""
from __future__ import annotations

from typing import Any, TypedDict

from sqlalchemy.orm import Session


class PipelineState(TypedDict, total=False):
    project_id: int
    db: Session
    proposal_path: str

    requirements: dict[str, Any]
    activities: list[dict[str, Any]]  # persisted ProjectActivity rows, as dicts

    candidate_ids: list[str]

    skill_results: dict[str, dict[str, Any]]
    experience_results: dict[str, dict[str, Any]]
    availability_results: dict[str, dict[str, Any]]
    workload_results: dict[str, dict[str, Any]]
    performance_results: dict[str, dict[str, Any]]

    eligibility: dict[str, dict[str, Any]]
    sub_scores: dict[str, dict[str, Any]]
    scored: dict[str, dict[str, Any]]
    ranking: list[dict[str, Any]]

    recommendation: dict[str, Any]
    raci_matrix: list[dict[str, Any]]
    activity_recommendations: list[dict[str, Any]]
    conflicts: list[dict[str, Any]]
    final_assignment: dict[str, Any]
    validation_results: list[dict[str, Any]]

    agent_trace: list[dict[str, Any]]
    errors: list[str]
