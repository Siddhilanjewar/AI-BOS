"""Local embedding model (sentence-transformers/all-MiniLM-L6-v2). Runs on
CPU, no API key required. A process-wide singleton avoids reloading the
model (~90MB) on every call."""
import threading

import numpy as np
from sentence_transformers import SentenceTransformer

from app.core.config import get_settings

settings = get_settings()

_model = None
_lock = threading.Lock()


def get_model() -> SentenceTransformer:
    global _model
    if _model is None:
        with _lock:
            if _model is None:
                _model = SentenceTransformer(settings.EMBEDDING_MODEL)
    return _model


def embed_texts(texts: list[str]) -> list[list[float]]:
    if not texts:
        return []
    model = get_model()
    vectors = model.encode(texts, normalize_embeddings=True, show_progress_bar=False)
    return vectors.tolist()


def cosine_similarity(a: list[float], b: list[float]) -> float:
    va, vb = np.array(a), np.array(b)
    denom = (np.linalg.norm(va) * np.linalg.norm(vb))
    if denom == 0:
        return 0.0
    return float(np.dot(va, vb) / denom)


class SentenceTransformerEmbeddingFunction:
    """Chroma-compatible embedding function wrapping the shared singleton
    model, so the vector store and the ad-hoc similarity checks in the
    Skill/Experience agents always use identical embeddings."""

    def __call__(self, input: list[str]) -> list[list[float]]:
        return embed_texts(list(input))
