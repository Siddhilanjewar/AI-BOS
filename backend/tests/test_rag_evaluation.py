import pytest

from app.db.seed_data import EMPLOYEES
from app.rag.evaluation import (
    build_skill_eval_cases,
    evaluate_skill_retrieval,
    mean_reciprocal_rank,
    precision_at_k,
    recall_at_k,
    reciprocal_rank,
)


# --- precision_at_k -----------------------------------------------------------

def test_precision_at_k_all_relevant():
    assert precision_at_k(["a", "b", "c"], {"a", "b", "c"}, k=3) == 1.0


def test_precision_at_k_none_relevant():
    assert precision_at_k(["a", "b", "c"], {"x", "y"}, k=3) == 0.0


def test_precision_at_k_partial():
    assert precision_at_k(["a", "b", "c", "d"], {"a", "c"}, k=4) == 0.5


def test_precision_at_k_divides_by_actual_retrieved_not_nominal_k():
    # Only 2 items retrieved even though k=5 was requested (small corpus) --
    # precision should be relative to what was actually retrieved (1/2), not
    # penalized as if 3 empty slots were non-relevant (which would give 1/5).
    assert precision_at_k(["a", "b"], {"a"}, k=5) == 0.5


def test_precision_at_k_zero_or_negative_k_is_zero():
    assert precision_at_k(["a", "b"], {"a"}, k=0) == 0.0
    assert precision_at_k(["a", "b"], {"a"}, k=-1) == 0.0


def test_precision_at_k_empty_retrieved_is_zero():
    assert precision_at_k([], {"a"}, k=3) == 0.0


# --- recall_at_k ----------------------------------------------------------------

def test_recall_at_k_finds_all_relevant():
    assert recall_at_k(["a", "b", "c"], {"a", "b"}, k=3) == 1.0


def test_recall_at_k_finds_none():
    assert recall_at_k(["a", "b"], {"x", "y"}, k=2) == 0.0


def test_recall_at_k_partial():
    assert recall_at_k(["a", "x", "y"], {"a", "b"}, k=3) == 0.5


def test_recall_at_k_cutoff_excludes_later_relevant_items():
    assert recall_at_k(["x", "a", "b"], {"a", "b"}, k=1) == 0.0
    assert recall_at_k(["x", "a", "b"], {"a", "b"}, k=3) == 1.0


def test_recall_at_k_no_relevant_ids_is_zero():
    assert recall_at_k(["a", "b"], set(), k=2) == 0.0


# --- reciprocal_rank --------------------------------------------------------------

def test_reciprocal_rank_first_item_relevant():
    assert reciprocal_rank(["a", "b", "c"], {"a"}) == 1.0


def test_reciprocal_rank_second_item_relevant():
    assert reciprocal_rank(["x", "a", "c"], {"a"}) == 0.5


def test_reciprocal_rank_third_item_relevant():
    assert reciprocal_rank(["x", "y", "a"], {"a"}) == pytest.approx(1 / 3)


def test_reciprocal_rank_none_relevant():
    assert reciprocal_rank(["x", "y"], {"a"}) == 0.0


def test_reciprocal_rank_respects_k_cutoff():
    assert reciprocal_rank(["x", "y", "a"], {"a"}, k=2) == 0.0
    assert reciprocal_rank(["x", "y", "a"], {"a"}, k=3) == pytest.approx(1 / 3)


def test_mean_reciprocal_rank():
    assert mean_reciprocal_rank([1.0, 0.5, 0.0]) == pytest.approx(0.5)


def test_mean_reciprocal_rank_empty_is_zero():
    assert mean_reciprocal_rank([]) == 0.0


# --- build_skill_eval_cases (ground truth derived from seed_data.py) -----------------

def test_build_skill_eval_cases_covers_every_distinct_skill():
    cases = build_skill_eval_cases()
    expected_skills = {skill_name for emp in EMPLOYEES for skill_name, _prof, _years in emp["skills"]}
    assert {c.query for c in cases} == expected_skills


def test_build_skill_eval_cases_relevant_ids_match_seed_data():
    cases = build_skill_eval_cases()
    python_case = next(c for c in cases if c.query == "Python")
    expected_ids = {
        f"emp{emp['id']}-skills"
        for emp in EMPLOYEES
        if any(skill_name == "Python" for skill_name, _prof, _years in emp["skills"])
    }
    assert python_case.relevant_ids == expected_ids
    assert len(expected_ids) > 0  # sanity: the seed roster actually has Python somewhere


def test_build_skill_eval_cases_no_duplicate_queries():
    cases = build_skill_eval_cases()
    queries = [c.query for c in cases]
    assert len(queries) == len(set(queries))


# --- evaluate_skill_retrieval (real embedding model + real Chroma collection) --------

def test_evaluate_skill_retrieval_structure_and_quality(client, db_session):
    # `client` fixture seeds employees and starts the app (which indexes them
    # into the vector store via the startup lifespan) -- ensures the
    # employee_skills collection is populated before we evaluate against it.
    result = evaluate_skill_retrieval(db_session, k_values=[1, 3, 5])

    assert result["collection"] == "employee_skills"
    assert result["k_values"] == [1, 3, 5]
    assert result["query_count"] == len(build_skill_eval_cases())
    assert len(result["per_query"]) == result["query_count"]

    agg = result["aggregate"]
    expected_keys = {"mean_reciprocal_rank"} | {f"mean_precision_at_{k}" for k in (1, 3, 5)} | {f"mean_recall_at_{k}" for k in (1, 3, 5)}
    assert set(agg.keys()) == expected_keys
    for k in (1, 3, 5):
        assert 0.0 <= agg[f"mean_precision_at_{k}"] <= 1.0
        assert 0.0 <= agg[f"mean_recall_at_{k}"] <= 1.0
    assert 0.0 <= agg["mean_reciprocal_rank"] <= 1.0

    # A skill NAME queried against a collection of skill DOCUMENTS containing
    # that exact name should retrieve genuinely relevant employees far more
    # often than not -- this is the real signal that the pipeline actually
    # works, not just that the harness runs without crashing.
    assert agg["mean_reciprocal_rank"] > 0.5


def test_evaluate_skill_retrieval_reindexes_if_collection_empty(client, db_session):
    from app.rag.vectorstore import get_client

    # Delete and recreate the collection to simulate a cold vector store --
    # the harness should notice it's empty and reindex before evaluating.
    get_client().delete_collection("employee_skills")

    result = evaluate_skill_retrieval(db_session, k_values=[1])
    assert result["query_count"] > 0
    assert result["aggregate"]["mean_reciprocal_rank"] > 0.0
