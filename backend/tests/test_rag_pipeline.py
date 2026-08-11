import os

from app.rag.chunking import chunk_text
from app.rag.loader import load_pdf_text
from app.rag.retriever import index_proposal, retrieve_proposal_context

SAMPLE_PDF = os.path.join(
    os.path.dirname(__file__), "..", "..", "sample_data", "proposals", "customer_loyalty_platform_proposal.pdf"
)


def test_chunking_splits_and_strips():
    text = "Paragraph one.\n\nParagraph two is a bit longer and talks about REST APIs and React."
    chunks = chunk_text(text)
    assert len(chunks) >= 1
    assert all(c == c.strip() for c in chunks)


def test_chunking_empty_text_returns_empty_list():
    assert chunk_text("") == []
    assert chunk_text("   ") == []


def test_load_and_index_sample_proposal_pdf():
    assert os.path.exists(SAMPLE_PDF), "run `python -m app.db.generate_proposals` before this test"
    text = load_pdf_text(SAMPLE_PDF)
    assert "Loyalty" in text
    assert "REST API" in text

    chunks = index_proposal(12345, SAMPLE_PDF)
    assert len(chunks) > 0

    hits = retrieve_proposal_context(12345, "What frontend framework is required?", k=3)
    assert len(hits) > 0
    assert any("React" in h["document"] for h in hits)


def test_retrieval_is_scoped_by_project_id():
    hits = retrieve_proposal_context(999999, "React frontend", k=3)
    assert hits == []
