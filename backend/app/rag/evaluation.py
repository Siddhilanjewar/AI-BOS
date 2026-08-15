"""RAG evaluation (Phase 16): Precision@K, Recall@K, and Mean Reciprocal Rank
for the existing RAG pipeline (app/rag/{embeddings,vectorstore,retriever}.py).
Pure metric functions first, then a concrete evaluation harness for the
`employee_skills` collection specifically.

Why `employee_skills` and not the other three collections (`proposals`,
`employee_history`, `employee_performance`): P@K/R@K/MRR need a ground truth
of "which documents are actually relevant to this query", and
`employee_skills` is the only collection where that ground truth is both
large enough to be meaningful (one document per employee, 18 in the seeded
roster, real ranking competition) and objectively derivable from data that
already exists (`app/db/seed_data.py`'s own skill tags) rather than
hand-labeled and therefore possibly wrong or stale. `employee_history`/
`employee_performance` are queried scoped to a single already-known
employee_id (see retriever.py) -- the "corpus" per query is 1-2 documents,
too small for these metrics to mean anything. `proposals` has no tagged
ground truth at all; building one would mean hand-authoring query/expected-
chunk pairs, which is a real but separate effort, not attempted here.

The metric functions themselves (precision_at_k, recall_at_k,
reciprocal_rank) are generic -- they take plain ranked-ID-list +
relevant-ID-set inputs, so they're reusable for any future evaluation
(including a hand-labeled `proposals` set later) without modification.

No LLM anywhere in this file.
"""
from dataclasses import dataclass
from statistics import mean

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.rag.retriever import reindex_all_employees, retrieve_skill_evidence
from app.rag.vectorstore import get_collection

settings = get_settings()


# --- generic, reusable IR metrics -------------------------------------------

def precision_at_k(retrieved_ids: list[str], relevant_ids: set[str], k: int) -> float:
    """Fraction of the top-K retrieved IDs that are relevant. Divides by the
    number ACTUALLY retrieved in the top K (not the nominal K) -- correct for
    a small, fixed corpus like this one, where requesting k=10 against an
    18-document collection can never itself be a retrieval failure. (The
    textbook alternative -- always dividing by nominal K -- would unfairly
    punish precision whenever K exceeds the corpus size; not appropriate
    here.)"""
    if k <= 0:
        return 0.0
    top_k = retrieved_ids[:k]
    if not top_k:
        return 0.0
    hits = sum(1 for rid in top_k if rid in relevant_ids)
    return hits / len(top_k)


def recall_at_k(retrieved_ids: list[str], relevant_ids: set[str], k: int) -> float:
    """Fraction of ALL relevant IDs that appear in the top-K retrieved IDs."""
    if not relevant_ids or k <= 0:
        return 0.0
    top_k = set(retrieved_ids[:k])
    hits = sum(1 for rid in relevant_ids if rid in top_k)
    return hits / len(relevant_ids)


def reciprocal_rank(retrieved_ids: list[str], relevant_ids: set[str], k: int | None = None) -> float:
    """1 / (1-indexed rank of the first relevant ID), or 0.0 if none of the
    first `k` retrieved IDs (or the whole list, if k is None) are relevant."""
    candidates = retrieved_ids[:k] if k is not None else retrieved_ids
    for rank, rid in enumerate(candidates, start=1):
        if rid in relevant_ids:
            return 1.0 / rank
    return 0.0


def mean_reciprocal_rank(reciprocal_ranks: list[float]) -> float:
    return mean(reciprocal_ranks) if reciprocal_ranks else 0.0


# --- employee_skills ground truth, derived from seed_data.py ----------------

@dataclass
class SkillEvalCase:
    query: str
    relevant_ids: set[str]


def build_skill_eval_cases() -> list[SkillEvalCase]:
    """One eval case per distinct skill name in the seeded roster. Ground
    truth (which employees are "relevant" for that skill) comes directly
    from the same skill tags the roster itself defines in
    app/db/seed_data.py -- never hand-labeled, so it can't drift out of sync
    with the data being evaluated against. Document IDs match exactly what
    app/rag/retriever.py::index_employee upserts (f"emp{id}-skills")."""
    from app.db.seed_data import EMPLOYEES

    skill_to_employees: dict[str, set[str]] = {}
    for emp in EMPLOYEES:
        for skill_name, _proficiency, _years in emp["skills"]:
            skill_to_employees.setdefault(skill_name, set()).add(emp["id"])

    return [
        SkillEvalCase(query=skill, relevant_ids={f"emp{eid}-skills" for eid in employee_ids})
        for skill, employee_ids in sorted(skill_to_employees.items())
    ]


def _parse_k_values(k_values: list[int] | None) -> list[int]:
    if k_values:
        return k_values
    return [int(v.strip()) for v in settings.RAG_EVAL_DEFAULT_K_VALUES.split(",") if v.strip()]


def evaluate_skill_retrieval(db: Session, *, k_values: list[int] | None = None) -> dict:
    """Runs every skill-eval case through the REAL retrieve_skill_evidence()
    (real Chroma collection, real embedding model -- nothing mocked) and
    computes Precision@K/Recall@K/MRR, per-query and aggregated. Indexes the
    roster first if the collection is currently empty, mirroring the same
    idempotent-reindex guard app/main.py's startup lifespan already uses, so
    this is safe to call standalone (a script, a test) without the app
    having started first."""
    k_values = _parse_k_values(k_values)
    max_k = max(k_values)

    if get_collection("employee_skills").count() == 0:
        reindex_all_employees(db)

    cases = build_skill_eval_cases()
    per_query: list[dict] = []
    for case in cases:
        hits = retrieve_skill_evidence(case.query, k=max_k)
        retrieved_ids = [h["id"] for h in hits]

        row = {
            "query": case.query,
            "relevant_count": len(case.relevant_ids),
            "retrieved_count": len(retrieved_ids),
            "reciprocal_rank": reciprocal_rank(retrieved_ids, case.relevant_ids),
        }
        for k in k_values:
            row[f"precision_at_{k}"] = precision_at_k(retrieved_ids, case.relevant_ids, k)
            row[f"recall_at_{k}"] = recall_at_k(retrieved_ids, case.relevant_ids, k)
        per_query.append(row)

    aggregate = {
        "mean_reciprocal_rank": mean_reciprocal_rank([r["reciprocal_rank"] for r in per_query]),
    }
    for k in k_values:
        aggregate[f"mean_precision_at_{k}"] = mean(r[f"precision_at_{k}"] for r in per_query) if per_query else 0.0
        aggregate[f"mean_recall_at_{k}"] = mean(r[f"recall_at_{k}"] for r in per_query) if per_query else 0.0

    return {
        "collection": "employee_skills",
        "query_count": len(cases),
        "k_values": k_values,
        "aggregate": aggregate,
        "per_query": per_query,
    }
