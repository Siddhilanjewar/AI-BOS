import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import assistant, audit, auth, critical_path, dashboard, employees, execution, manager_approvals, milestones, projects, raci, rag_eval, replanning, resource_calendar, resource_optimizer, risk, schedule, tasks, wbs, whatif
from app.core.config import get_settings
from app.db.session import SessionLocal

settings = get_settings()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    os.makedirs(settings.STORAGE_DIR, exist_ok=True)
    os.makedirs(settings.CHROMA_PERSIST_DIR, exist_ok=True)

    # Idempotently ensure the employee roster is embedded into the vector
    # store so RAG evidence retrieval works immediately after a fresh seed.
    # Never let this crash app startup -- if the embedding model can't load
    # right now (e.g. a transient network hiccup fetching model weights),
    # the API should still come up; the pipeline will retry indexing lazily
    # the first time an agent actually needs it.
    try:
        from app.rag.vectorstore import get_collection
        from app.rag.retriever import reindex_all_employees

        if get_collection("employee_skills").count() == 0:
            db = SessionLocal()
            try:
                count = reindex_all_employees(db)
                print(f"Indexed {count} employees into the vector store.")
            finally:
                db.close()
    except Exception as exc:  # noqa: BLE001
        print(f"Warning: startup employee re-indexing failed ({exc}). Will retry lazily on first RAG use.")

    yield


app = FastAPI(title=settings.APP_NAME, lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.CORS_ORIGINS.split(",") if o.strip()],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(employees.router)
app.include_router(projects.router)
app.include_router(milestones.router)
app.include_router(tasks.router)
app.include_router(wbs.router)
app.include_router(schedule.router)
app.include_router(critical_path.router)
app.include_router(resource_calendar.router)
app.include_router(resource_optimizer.router)
app.include_router(raci.router)
app.include_router(execution.router)
app.include_router(risk.router)
app.include_router(replanning.router)
app.include_router(manager_approvals.router)
app.include_router(whatif.router)
app.include_router(rag_eval.router)
app.include_router(dashboard.router)
app.include_router(audit.router)
app.include_router(assistant.router)


@app.get("/api/health")
def health():
    return {"status": "ok", "app": settings.APP_NAME}
