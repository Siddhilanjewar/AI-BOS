"""High-level RAG operations used by the agent pipeline: indexing proposal
PDFs and employee records, and retrieving grounding context/evidence."""
from sqlalchemy.orm import Session

from app.rag import vectorstore
from app.rag.chunking import chunk_text
from app.rag.loader import load_pdf_text
from app.models.employee import Employee


def index_proposal(project_id: int, pdf_path: str) -> list[str]:
    """Loads + chunks + embeds a proposal PDF into the 'proposals' collection,
    scoped by project_id metadata. Returns the chunk texts (also used by the
    Project Analyzer Agent as the raw context for LLM extraction)."""
    text = load_pdf_text(pdf_path)
    chunks = chunk_text(text)
    ids = [f"proj{project_id}-chunk{i}" for i in range(len(chunks))]
    metas = [{"project_id": project_id, "chunk_index": i} for i in range(len(chunks))]
    vectorstore.upsert("proposals", ids, chunks, metas)
    return chunks


def retrieve_proposal_context(project_id: int, query_text: str, k: int = 6) -> list[dict]:
    return vectorstore.query("proposals", query_text, k=k, where={"project_id": project_id})


def _employee_skill_doc(employee: Employee) -> str:
    parts = [f"{s.skill_name} ({s.proficiency}, {s.years_experience} years)" for s in employee.skills]
    return f"Employee {employee.id} ({employee.name}, {employee.role}) skills: " + "; ".join(parts)


def _employee_history_docs(employee: Employee) -> list[tuple[str, str]]:
    docs = []
    for h in employee.project_history:
        text = (
            f"Employee {employee.id} ({employee.name}) worked as {h.role} on project '{h.project_name}' "
            f"using {h.technologies}. Responsibilities: {h.responsibilities}. Outcome rating: {h.outcome_rating}/100."
        )
        docs.append((f"emp{employee.id}-hist{h.id}", text))
    return docs


def _employee_performance_docs(employee: Employee) -> list[tuple[str, str]]:
    docs = []
    for p in employee.performance_reviews:
        text = (
            f"Employee {employee.id} ({employee.name}) performance review {p.review_period}: "
            f"quality {p.quality_score}/100, delivery {p.delivery_score}/100, manager evaluation "
            f"{p.manager_eval_score}/100. Notes: {p.notes}"
        )
        docs.append((f"emp{employee.id}-perf{p.id}", text))
    return docs


def index_employee(employee: Employee) -> None:
    skill_doc = _employee_skill_doc(employee)
    vectorstore.upsert(
        "employee_skills",
        [f"emp{employee.id}-skills"],
        [skill_doc],
        [{"employee_id": employee.id, "role": employee.role}],
    )

    hist_docs = _employee_history_docs(employee)
    if hist_docs:
        vectorstore.upsert(
            "employee_history",
            [d[0] for d in hist_docs],
            [d[1] for d in hist_docs],
            [{"employee_id": employee.id} for _ in hist_docs],
        )

    perf_docs = _employee_performance_docs(employee)
    if perf_docs:
        vectorstore.upsert(
            "employee_performance",
            [d[0] for d in perf_docs],
            [d[1] for d in perf_docs],
            [{"employee_id": employee.id} for _ in perf_docs],
        )


def reindex_all_employees(db: Session) -> int:
    employees = db.query(Employee).all()
    for e in employees:
        index_employee(e)
    return len(employees)


def retrieve_skill_evidence(query_text: str, k: int = 8) -> list[dict]:
    return vectorstore.query("employee_skills", query_text, k=k)


def retrieve_employee_history_evidence(employee_id: str, query_text: str, k: int = 4) -> list[dict]:
    return vectorstore.query("employee_history", query_text, k=k, where={"employee_id": employee_id})


def retrieve_employee_performance_evidence(employee_id: str, k: int = 4) -> list[dict]:
    return vectorstore.query("employee_performance", employee_id, k=k, where={"employee_id": employee_id})
