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
├── frontend/                   # React + Vite frontend (placeholder)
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
│   │   ├── database/           # Supabase PostgreSQL & Storage integration
│   │   └── utils/              # Shared helper utilities
│   ├── tests/                  # Automated backend tests
│   ├── requirements.txt
│   └── .env.example
├── database/
│   └── schema.sql              # Initial Supabase PostgreSQL schema
└── docs/
    ├── architecture.md         # System & LangGraph architecture
    ├── api_contracts.md        # API & agent I/O contracts
    ├── development_guide.md    # Local setup & coding standards
    └── git_workflow.md         # Branching & PR workflow
```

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
