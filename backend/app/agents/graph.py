"""LangGraph StateGraph wiring for the full decision pipeline:

Project Proposal -> Project Analyzer -> Skill Matching -> Experience ->
Availability -> Workload -> Performance -> Hard Constraint Filter ->
Recommendation -> RACI Agent -> RACI Super Agent -> Validation Agent ->
Final Assignment

No checkpointer is attached -- each node persists its own AgentRun/DB writes
directly, so graph-level state does not need to be serialized or resumed.
"""
from langgraph.graph import StateGraph, END

from app.agents import (
    project_analyzer, skill_matching, experience, availability, workload,
    performance, hard_constraints, recommendation, raci_agent, super_agent, validation,
)
from app.agents.state import PipelineState


def build_graph():
    graph = StateGraph(PipelineState)

    graph.add_node("project_analyzer", project_analyzer.run)
    graph.add_node("skill_matching", skill_matching.run)
    graph.add_node("experience", experience.run)
    graph.add_node("availability", availability.run)
    graph.add_node("workload", workload.run)
    graph.add_node("performance", performance.run)
    graph.add_node("hard_constraints", hard_constraints.run)
    graph.add_node("recommendation_agent", recommendation.run)
    graph.add_node("raci_agent", raci_agent.run)
    graph.add_node("super_agent", super_agent.run)
    graph.add_node("validation_agent", validation.run)

    graph.set_entry_point("project_analyzer")
    graph.add_edge("project_analyzer", "skill_matching")
    graph.add_edge("skill_matching", "experience")
    graph.add_edge("experience", "availability")
    graph.add_edge("availability", "workload")
    graph.add_edge("workload", "performance")
    graph.add_edge("performance", "hard_constraints")
    graph.add_edge("hard_constraints", "recommendation_agent")
    graph.add_edge("recommendation_agent", "raci_agent")
    graph.add_edge("raci_agent", "super_agent")
    graph.add_edge("super_agent", "validation_agent")
    graph.add_edge("validation_agent", END)

    return graph.compile()


_compiled = None


def get_pipeline():
    global _compiled
    if _compiled is None:
        _compiled = build_graph()
    return _compiled
