"""Phase 16 manual smoke test -- runs the real RAG-evaluation harness against
a real, running backend (not the pytest SQLite fixture) and prints the
Precision@K/Recall@K/MRR results for manual inspection. Uses whatever
DATABASE_URL is already set in the environment (real MySQL if available,
falls back to a local SQLite dev DB otherwise -- see
PROJECT_EXECUTION_UPGRADE_STATUS.md's Phase 16 notes for why Docker/MySQL
was unavailable this session). No rows are created or need cleanup -- this
phase only reads (employee skills already seeded) and writes to the vector
store, never to the relational DB."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("DATABASE_URL", "mysql+pymysql://raci_user:raci_pass@localhost:3307/raci_db")

from app.db.session import SessionLocal
from app.rag.evaluation import evaluate_skill_retrieval

db = SessionLocal()
try:
    result = evaluate_skill_retrieval(db, k_values=[1, 3, 5])

    print(f"Collection: {result['collection']}")
    print(f"Queries evaluated: {result['query_count']}")
    print(f"K values: {result['k_values']}")
    print("\nAggregate:")
    for key, value in result["aggregate"].items():
        print(f"  {key}: {value:.3f}")

    print("\nWorst 5 queries by reciprocal rank (most room for improvement):")
    worst = sorted(result["per_query"], key=lambda r: r["reciprocal_rank"])[:5]
    for row in worst:
        print(f"  '{row['query']}': RR={row['reciprocal_rank']:.3f}, "
              f"relevant={row['relevant_count']}, P@5={row['precision_at_5']:.3f}, R@5={row['recall_at_5']:.3f}")

    assert result["query_count"] > 0, "expected at least one eval case derived from the seeded roster"
    assert result["aggregate"]["mean_reciprocal_rank"] > 0.5, (
        "MRR unexpectedly low -- either the embedding model degraded or the vector store isn't indexed correctly"
    )
    print("\nPASS: Phase 16 RAG evaluation smoke test succeeded.")
finally:
    db.close()
