"""PDF document loading via pdfplumber."""
import pdfplumber


def load_pdf_text(path: str) -> str:
    """Extracts all text from a PDF, page by page, preserving page boundaries
    with a form-feed-like marker so downstream chunking can still see them."""
    pages_text: list[str] = []
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages:
            text = page.extract_text() or ""
            pages_text.append(text)
    return "\n\n".join(pages_text)
