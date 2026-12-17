# MediClaim AI

MediClaim AI is an AI-assisted medical insurance claim assessment platform designed to support human claim reviewers.

## Core Principles

- **Human-in-the-loop decisioning**: MediClaim AI never autonomously approves or rejects claims, and never declares fraud based solely on detected anomalies. All outputs are structured advisory assessments for human review.
- **Evidence-grounded findings**: Every finding produced by an agent must include a description, severity, supporting evidence, source document identifier, page reference, and confidence/uncertainty information.
- **Deterministic financial arithmetic**: Eligible expense calculations and policy sub-limit math use deterministic Python logic—never LLM-generated arithmetic.
- **Synthetic data only**: Only synthetic or anonymized test documents may be used during development and testing.

## Technology Stack

- **Frontend**: React + Vite
- **Backend**: Python + FastAPI
- **Validation**: Pydantic
- **AI Orchestration**: LangGraph
- **Database**: Supabase PostgreSQL
- **File Storage**: Supabase Storage
- **Document Processing**: PyMuPDF + Tesseract OCR
- **LLM**: Single common provider, configurable via environment variables

## Repository Structure

```text
pod-4/
├── frontend/                   # React + Vite + TypeScript examiner dashboard
├── backend/
│   ├── app/
│   │   ├── api/                # FastAPI routers and endpoint handlers
│   │   ├── core/               # Configuration, logging, and shared exceptions
│   │   ├── schemas/            # Shared Pydantic models and ClaimState
│   │   ├── graph/              # LangGraph workflow orchestration
│   │   ├── agents/             # Five modular assessment agents
│   │   │   ├── document_intelligence/
│   │   │   ├── medical_verification/
│   │   │   ├── policy_interpretation/
│   │   │   ├── anomaly_detection/
│   │   │   └── expense_assessment/
│   │   ├── database/           # In-memory/local & Supabase PostgreSQL/Storage adapters
│   │   └── utils/              # Shared helper utilities
│   ├── tests/                  # Automated backend tests
│   ├── requirements.txt
│   └── .env.example
├── database/
│   └── schema.sql              # Supabase PostgreSQL schema & prototype RLS policies
└── docs/
    ├── architecture.md         # System & LangGraph architecture
    ├── api_contracts.md        # API & agent I/O contracts
    ├── development_guide.md    # Local setup & coding standards
    └── git_workflow.md         # Branching & PR workflow
```

## Quick Start (Local Development)

### 1. Backend (FastAPI + LangGraph)

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
# Set USE_MOCK_AGENTS=false in .env to run the real 5-agent pipeline (default: true)
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

### 2. Frontend (React + Vite)

```powershell
cd frontend
npm install
copy .env.example .env
# VITE_USE_MOCK_API=false routes /api and /health to http://127.0.0.1:8000 via Vite proxy
npm run dev
```

Open `http://localhost:5173` in your browser.

## Environment Variables

### Backend (`backend/.env`)
- `USE_MOCK_AGENTS` (default: `true`): Controls whether mock runners (`true`) or the 5 real agent runners (`false`) are loaded at startup.
- `ENABLE_SUPABASE` (default: `false`): Enables `SupabaseClaimRepository` and `SupabaseDocumentStorage`. Requires both `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY` (there is no anon-key fallback).
- `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `SUPABASE_STORAGE_BUCKET` (default: `claim-documents`): Supabase connection settings.
- `LLM_PROVIDER`, `LLM_MODEL`, `LLM_API_KEY`, `LLM_BASE_URL`: Optional LLM configuration for `policy_interpretation`; deterministic fallback runs without an LLM key.
- `TESSERACT_CMD` (default: `tesseract`), `MAX_UPLOAD_SIZE_MB` (default: `25`), `LOCAL_UPLOAD_DIR`: Document processing & temporary local storage settings.

### Frontend (`frontend/.env`)
- `VITE_USE_MOCK_API` (default: `false`): When `true`, uses the frontend's in-memory mock service instead of FastAPI.
- `VITE_API_BASE_URL` (default: empty): Leave empty to use Vite's `/api` and `/health` proxy to `http://127.0.0.1:8000`.

## Known Limitations & Security Notes

- **Prototype Auth & RLS**: `database/schema.sql` enables Row-Level Security with permissive policies for `service_role` and `authenticated` roles. Multi-tenant / per-examiner isolation is **not** implemented; the backend requires `SUPABASE_SERVICE_ROLE_KEY` for privileged operations and is intended for single-environment prototype use only.
- **Examiner Review Persistence**: The frontend Human Examiner Review panel records notes and simulated decisions in frontend memory only (clearly labeled `SIMULATED REVIEW ONLY`). No backend persistence endpoint for human review decisions is exposed yet.
- **Live Claim Editing / Document Deletion**: FastAPI does not expose `PATCH /claims/{id}` or `DELETE /claims/{id}/documents/{doc_id}`. In live API mode (`VITE_USE_MOCK_API=false`), these operations are disabled in the UI with explicit status explanations.
- **OCR External Dependency**: Scanned/image-only PDF pages require the `tesseract` binary installed on the host (`TESSERACT_CMD`); text-based PDFs are extracted directly with PyMuPDF.
- **Not Production-Certified**: For synthetic/anonymized data only. Does not constitute regulatory compliance or autonomous claim adjudication.

## Team Module Ownership

| Member | Responsibility | Primary Paths |
| --- | --- | --- |
| Member 1 (Lead) | Backend architecture, FastAPI, schemas, LangGraph orchestration, integration | `backend/app/main.py`, `core/`, `schemas/`, `graph/`, `api/`, `database/` |
| Member 2 | Document Intelligence (PyMuPDF + Tesseract OCR + extraction) | `backend/app/agents/document_intelligence/` |
| Member 3 | Medical Verification & Consistency | `backend/app/agents/medical_verification/` |
| Member 4 | Policy Interpretation & Expense Assessment | `backend/app/agents/policy_interpretation/`, `backend/app/agents/expense_assessment/` |
| Member 5 | Anomaly Detection & Frontend UI | `backend/app/agents/anomaly_detection/`, `frontend/` |

## Documentation

- [System Architecture](docs/architecture.md)
- [API & Agent Contracts](docs/api_contracts.md)
- [Development Guide](docs/development_guide.md)
- [Git Workflow](docs/git_workflow.md)
