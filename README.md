# AI-Powered Multi-Agent RACI Project Assignment System

A real, working multi-agent AI system that reads a project proposal PDF, analyzes an employee
database, and automatically produces a validated RACI matrix with evidence-backed employee
recommendations — orchestrated with **LangGraph**, grounded with **RAG** (ChromaDB +
sentence-transformers), scored with a **deterministic Python scoring engine**, and explained by
**Claude**.

This is not a CRUD app and not a chatbot demo: every agent queries real data (MySQL/SQLAlchemy),
and every LLM call is grounded in facts pulled from the database or retrieved via RAG — the model
is never asked to invent a skill, a score, or a verdict.

## Architecture

```
Project Proposal (PDF)
        │
        ▼
Project Analyzer Agent  ──▶ extracts structured requirements (roles, skills, activities, timeline)
        │
        ▼
Skill Matching Agent    ──▶ exact + semantic (embedding) skill matching, LLM evidence per match
        │
        ▼
Experience Agent        ──▶ relevant project history (not just years), LLM reason
        │
        ▼
Availability Agent      ──▶ date-overlap arithmetic vs holidays/leave (deterministic)
        │
        ▼
Workload Agent           ──▶ live utilization from real ProjectAssignment hours (deterministic)
        │
        ▼
Performance Agent        ──▶ weighted historical performance, LLM evidence
        │
        ▼
Hard Constraint Filter   ──▶ deterministic eligibility gate (mandatory skills, availability,
        │                    workload, employment status, dates) -- nothing downstream can override this
        ▼
Recommendation Agent     ──▶ deterministic scoring engine + tie-breaking, LLM explanation
        │
        ▼
RACI Agent                ──▶ deterministic R/A/C/I rule engine per activity
        │
        ▼
RACI Super Agent          ──▶ orchestrator: cross-checks every agent, resolves conflicts,
        │                    persists final assignments, LLM per-activity explanation
        ▼
Validation Agent          ──▶ independent re-verification against DB + RAG evidence;
        │                    verdict is always Python-derived, LLM only phrases the reason
        ▼
Final Assignment (RACI matrix + audit trail)
```

Every node persists an `AgentRun` row (status, input, output, decision, evidence, confidence,
execution time), which powers the **AI Agent Activity** page and the audit trail.

### Why the LLM never computes the score

Per the design constraint, **the LLM never calculates a numerical score**. All scoring is done by
`backend/app/scoring/engine.py` (fixed weights: Skill 40% / Experience 20% / Role Fit 15% /
Relevant Project 10% / Certification 5% / Performance 5% / Availability 5%), constraint checking
by `backend/app/scoring/constraints.py`, and tie-breaking by `backend/app/scoring/tie_breaking.py`
— all pure Python, all unit-tested with no network calls. The LLM is used only for: extracting
structured requirements from free text, writing evidence sentences for semantic skill matches,
summarizing relevant-experience/performance reasoning, explaining a ranking that was already
computed, and phrasing (never determining) a validation verdict.

## Technology

| Layer | Technology |
|---|---|
| Frontend | React 19 + TypeScript + Vite + Tailwind CSS 4 + React Router |
| Backend | Python 3.11 + FastAPI + SQLAlchemy 2 + Alembic |
| Database | MySQL 8 |
| Agent orchestration | LangGraph (`StateGraph`) |
| LLM | Anthropic Claude, OpenAI, NVIDIA NIM (Nemotron), or local Ollama (free, no API key) -- configurable via `LLM_PROVIDER`, swappable client in `app/agents/llm.py` |
| Embeddings | `sentence-transformers/all-MiniLM-L6-v2` (local, no API key) |
| Vector store | ChromaDB (persisted) |
| RAG | LangChain text splitters + a small custom retriever layer |
| PDF parsing | pdfplumber |
| Auth | JWT (`python-jose` + `passlib`) |
| Deployment | Docker / docker-compose |

## Quick Start (Docker)

1. Copy the backend env file and configure an LLM provider (optional — the system runs without
   one using a schema-shaped mock LLM client so you can see the full dataflow immediately; add a
   real provider to get real reasoning/explanations):

   ```bash
   cp backend/.env.example backend/.env
   # For Anthropic (default): set ANTHROPIC_API_KEY=sk-ant-...
   # For OpenAI instead: set LLM_PROVIDER=openai and OPENAI_API_KEY=sk-...
   # For NVIDIA NIM (Nemotron models) instead: set LLM_PROVIDER=nvidia and
   #   NVIDIA_API_KEY=nvapi-... (get a key at https://build.nvidia.com)
   # For local/free Ollama instead: install Ollama (https://ollama.com/download),
   #   run `ollama pull llama3.1`, then set LLM_PROVIDER=ollama (no API key needed)
   ```

2. Start everything:

   ```bash
   docker compose up --build
   ```

   This brings up MySQL, runs Alembic migrations, seeds ~18 sample employees (with skills,
   certifications, project history, performance reviews, availability, and one deliberately
   *overloaded* employee to demonstrate the workload hard-constraint), generates two sample
   proposal PDFs into `sample_data/proposals/`, and starts the API and the frontend.

3. Open the app: **http://localhost:3000**
   Login with the seeded admin: `admin@raci-system.com` / `Admin@12345`

4. Go to **Upload Proposal**, upload one of the PDFs from `sample_data/proposals/`, and watch the
   full agent pipeline run on **AI Agent Activity**.

The API is at `http://localhost:8010` (interactive docs at `/docs`).

> Ports are mapped as `3000` (frontend), `8010` (backend API), `3307` (MySQL) to avoid clashing
> with common local services already using `3000`/`8000`/`3306`. Change the left-hand side of the
> `ports:` mappings in `docker-compose.yml` (and `VITE_API_BASE_URL`) if you need different ports
> — the containers still talk to each other over the internal Docker network regardless.

## Local Development (without Docker)

**Backend:**
```bash
cd backend
python -m venv venv
./venv/Scripts/activate   # or source venv/bin/activate on macOS/Linux
pip install -r requirements.txt
cp .env.example .env      # point DATABASE_URL at a local MySQL, or use sqlite:///./dev.db
python -m app.db.seed     # creates schema (dev convenience) + seeds data + generates sample PDFs
uvicorn app.main:app --reload
```

**Frontend:**
```bash
cd frontend
npm install
cp .env.example .env.local
npm run dev
```

## Testing

```bash
cd backend
pytest
```

29 tests covering: the deterministic scoring/constraints/tie-breaking engines, the RAG
pipeline (real PDF chunking/embedding/retrieval), a full 11-agent LangGraph pipeline run
end-to-end against seeded data with a mocked LLM (verifies the deliberately-overloaded seed
employee is correctly excluded from every recommendation), and the REST API (auth, employees,
dashboard). Tests run against a scratch SQLite database and a scratch Chroma directory — they
never touch your real MySQL data or vector store.

```bash
cd frontend
npx tsc -b       # type-check
npm run build    # production build
```

## Page Tour (15 pages)

| Page | What it shows |
|---|---|
| Dashboard | Live KPIs: projects by status, overloaded employees, validation pass rate |
| Upload Proposal | Upload a PDF, triggers the full pipeline as a background job |
| AI Requirement Analysis | The structured requirement object extracted by the Project Analyzer Agent |
| Employee Database | Full roster with skills, certs, history, performance, availability |
| AI Skill Matching | Exact + semantic matches per employee, with LLM-authored evidence |
| Employee Ranking | Deterministic project-wide ranking, primary/backup/alternative, tie-break reasons |
| RACI Matrix | Activities × employees grid of R/A/C/I |
| AI Agent Activity | Real-time view of all 11 agents: status, input, output, decision, evidence, confidence, timing |
| Recommendation Explanation | Per-activity primary/backup/alternative with why-selected / why-rejected |
| Evidence | RAG-retrieved proposal excerpts and employee skill/history evidence, searchable |
| Availability | Date-overlap availability status per employee against the project timeline |
| Workload | Live utilization bars, overload flags |
| Validation | Independent PASS/FAIL/INSUFFICIENT_EVIDENCE/CONFLICT verdicts with checklist evidence |
| Audit History | Full audit trail: every agent decision, score, evidence, validation, timestamp |
| AI Assistant | RAG + DB grounded Q&A (e.g. "why wasn't E102 selected as primary?") |

## Repository Layout

```
backend/app/
  agents/       11 LangGraph nodes + graph.py (orchestration) + llm.py (provider-agnostic client)
  rag/          PDF loader, chunking, embeddings, Chroma vector store, retriever
  scoring/      deterministic scoring engine, hard constraints, tie-breaking
  models/       SQLAlchemy models
  api/          FastAPI routers
  db/           seed data + sample proposal PDF generator
backend/tests/  29 pytest tests
frontend/src/
  pages/        the 15 pages above
  api/          axios client + shared types
  store/        auth + selected-project context
sample_data/proposals/   generated sample proposal PDFs
docker-compose.yml
```
