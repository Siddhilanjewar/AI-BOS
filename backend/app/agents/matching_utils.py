"""Shared exact + semantic skill-matching arithmetic, used by both the Skill
Matching Agent (project-wide) and the RACI Agent (per-activity). Pure Python
+ embeddings -- no LLM call here; the LLM is only used afterward to phrase
evidence sentences for the semantic matches this function finds."""
import numpy as np

from app.core.config import get_settings
from app.rag.embeddings import embed_texts

settings = get_settings()


def _norm(s: str) -> str:
    return s.strip().lower()


def match_skills(required_skills: list[str], employee_skills: list[str], threshold: float | None = None) -> dict:
    threshold = threshold if threshold is not None else settings.SEMANTIC_MATCH_THRESHOLD
    required_skills = [s for s in required_skills if s and s.strip()]
    employee_skills = [s for s in employee_skills if s and s.strip()]

    if not required_skills:
        return {"exact_matches": [], "semantic_matches": [], "missing_skills": [], "match_pct": 100.0}

    if not employee_skills:
        return {"exact_matches": [], "semantic_matches": [], "missing_skills": list(required_skills), "match_pct": 0.0}

    req_norm = {_norm(s): s for s in required_skills}
    emp_norm = {_norm(s): s for s in employee_skills}

    exact_matches = [req_norm[k] for k in req_norm if k in emp_norm]
    remaining_required = [req_norm[k] for k in req_norm if k not in emp_norm]
    remaining_employee = list(employee_skills)  # a skill can support multiple semantic matches

    semantic_matches: list[dict] = []
    missing: list[str] = []

    if remaining_required and remaining_employee:
        req_vecs = np.array(embed_texts(remaining_required))
        emp_vecs = np.array(embed_texts(remaining_employee))
        sims = req_vecs @ emp_vecs.T  # both are normalized -> dot product == cosine similarity

        for i, req_skill in enumerate(remaining_required):
            best_j = int(np.argmax(sims[i]))
            best_score = float(sims[i][best_j])
            if best_score >= threshold:
                semantic_matches.append({
                    "required_skill": req_skill,
                    "employee_skill": remaining_employee[best_j],
                    "similarity": round(best_score, 3),
                })
            else:
                missing.append(req_skill)
    else:
        missing = remaining_required

    matched_count = len(exact_matches) + len(semantic_matches)
    match_pct = round(100.0 * matched_count / len(required_skills), 2)

    return {
        "exact_matches": exact_matches,
        "semantic_matches": semantic_matches,
        "missing_skills": missing,
        "match_pct": match_pct,
    }
