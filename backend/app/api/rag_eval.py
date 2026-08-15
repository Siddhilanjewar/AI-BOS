from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.deps import get_current_user
from app.db.session import get_db
from app.models.user import User
from app.rag.evaluation import evaluate_skill_retrieval

router = APIRouter(prefix="/api/rag", tags=["rag-evaluation"])


@router.post("/evaluate/skills")
def evaluate_skill_retrieval_endpoint(
    k: str | None = None,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    k_values = None
    if k:
        try:
            k_values = [int(v.strip()) for v in k.split(",") if v.strip()]
        except ValueError:
            raise HTTPException(400, "k must be a comma-separated list of integers, e.g. '1,3,5'")
        if not k_values or any(v <= 0 for v in k_values):
            raise HTTPException(400, "k must contain only positive integers")

    return evaluate_skill_retrieval(db, k_values=k_values)
