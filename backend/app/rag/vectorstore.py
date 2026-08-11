"""Chroma persistent vector store. One collection per document type so the
retriever can scope a search (e.g. only employee skills, or only proposal
chunks for a given project)."""
import os
import threading

os.environ.setdefault("ANONYMIZED_TELEMETRY", "False")

import chromadb
from chromadb.config import Settings as ChromaSettings

from app.core.config import get_settings
from app.rag.embeddings import SentenceTransformerEmbeddingFunction

settings = get_settings()

COLLECTIONS = ["proposals", "employee_skills", "employee_history", "employee_performance"]

_client = None
_lock = threading.Lock()
_embed_fn = SentenceTransformerEmbeddingFunction()


def get_client():
    global _client
    if _client is None:
        with _lock:
            if _client is None:
                _client = chromadb.PersistentClient(
                    path=settings.CHROMA_PERSIST_DIR,
                    settings=ChromaSettings(anonymized_telemetry=False),
                )
    return _client


def get_collection(name: str):
    if name not in COLLECTIONS:
        raise ValueError(f"Unknown collection '{name}'. Must be one of {COLLECTIONS}")
    client = get_client()
    return client.get_or_create_collection(name=name, embedding_function=_embed_fn)


def upsert(collection_name: str, ids: list[str], documents: list[str], metadatas: list[dict]) -> None:
    if not ids:
        return
    col = get_collection(collection_name)
    col.upsert(ids=ids, documents=documents, metadatas=metadatas)


def query(collection_name: str, query_text: str, k: int = 5, where: dict | None = None) -> list[dict]:
    col = get_collection(collection_name)
    if col.count() == 0:
        return []
    k = min(k, col.count())
    res = col.query(query_texts=[query_text], n_results=k, where=where)
    hits = []
    ids = res.get("ids", [[]])[0]
    docs = res.get("documents", [[]])[0]
    metas = res.get("metadatas", [[]])[0]
    dists = res.get("distances", [[]])[0]
    for i in range(len(ids)):
        hits.append({
            "id": ids[i],
            "document": docs[i],
            "metadata": metas[i],
            "distance": dists[i],
            "similarity": 1 - dists[i] if dists[i] is not None else None,
        })
    return hits
