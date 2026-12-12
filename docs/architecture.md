# MediClaim AI — System Architecture

## 1. Purpose & Guardrails

MediClaim AI is an AI-assisted medical insurance claim assessment platform for hospitalisation claims. It synthesizes evidence across hospital bills, discharge summaries, prescriptions, and insurance policy documents into a structured report for **human claim reviewers**.

### Non-Negotiable Guardrails

1. **No Autonomous Claim Decisions**: The platform must never automatically approve or reject a claim. Every `AssessmentReport` carries `requires_human_review = True` and an advisory summary only.
2. **No Automated Fraud Declarations**: Anomaly Detection surfaces explainable discrepancies and risk signals with supporting evidence; it never labels a claim as "fraud".
3. **Evidence-Grounded Findings**: Every finding must include a description, severity, supporting evidence, source document reference, page reference, and confidence/uncertainty information.
4. **Deterministic Financial Calculations**: All eligible expense totals, sub-limits, co-pays, deductibles, and non-payable item deductions must be computed in deterministic Python code inside Expense Assessment—never by LLM arithmetic.
5. **Synthetic Data Only**: All development, tests, and demos use synthetic or anonymized records.

## 2. Technology Stack

| Layer | Technology | Role |
| --- | --- | --- |
| Frontend | React + Vite | Claim upload, progress view, human-review report UI |
| Backend API | Python + FastAPI | REST endpoints, request orchestration, validation |
| Data Validation | Pydantic v2 | Strict shared schemas across API, state, and agents |
| AI Orchestration | LangGraph | Stateful directed workflow (`ClaimState`) across 5 agents |
| Database | Supabase PostgreSQL | Claims, documents metadata, agent runs, findings, reports |
| File Storage | Supabase Storage | Uploaded PDF and image claim documents |
| Document Processing | PyMuPDF + Tesseract OCR | Native PDF text/page extraction and OCR fallback |
| LLM Provider | Configurable single common provider | Structured reasoning and semantic extraction via env config |

Supporting Python packages in `backend/requirements.txt`:
- `uvicorn[standard]`: ASGI server for FastAPI.
- `pydantic-settings` and `python-dotenv`: Typed environment-variable configuration.
- `python-multipart`: Multipart file upload support for FastAPI.
- `pillow`: Image conversion bridge between PyMuPDF page rendering and `pytesseract`.
- `pytest`, `pytest-asyncio`, `httpx`: Automated unit and FastAPI endpoint testing.

## 3. High-Level Architecture

```mermaid
flowchart TD
    UI["React + Vite Frontend"] -->|HTTP JSON / Multipart| API["FastAPI Backend (app/main.py, app/api/)"]
    API -->|Persists metadata & reports| DB[("Supabase PostgreSQL")]
    API -->|Stores raw PDFs / images| ST[("Supabase Storage")]
    API -->|Initializes ClaimState & invokes| LG["LangGraph Orchestrator (app/graph/)"]

    subgraph Pipeline["LangGraph Claim Assessment Pipeline"]
        DI["1. Document Intelligence\n(PyMuPDF + Tesseract OCR)"]
        PI["2. Policy Interpretation"]
        MV["3. Medical Verification"]
        AD["4. Anomaly Detection"]
        EA["5. Expense Assessment\n(Deterministic Python Math)"]
        REP["Report Aggregator"]

        DI --> PI
        DI --> MV
        PI --> AD
        MV --> AD
        AD --> EA
        EA --> REP
    end

    LG --> Pipeline
    Pipeline -.->|Shared Config| LLM["Common LLM Provider\n(Env Configurable)"]
    REP -->|Structured AssessmentReport| API
```

## 4. Shared `ClaimState` Flow & Hardening

LangGraph passes a single typed `ClaimState` dictionary through the approved topology:

`document_intelligence` -> (`policy_interpretation` || `medical_verification` in parallel) -> `anomaly_detection` -> `expense_assessment` -> `report_aggregator`

1. **Input State**: `claim` (`Claim`), `documents` (`list[Document]`).
2. **Document Intelligence** populates `extracted_documents` with page-indexed text, OCR confidence, and structured fields (line items, diagnoses, dates, policy clauses).
3. **Policy Interpretation** & **Medical Verification** execute in parallel after Document Intelligence and merge their updates safely into `ClaimState` via reducers (`merge_agent_statuses`, `merge_messages`) without overwriting one another.
4. **Anomaly Detection** executes after both parallel branches complete and populates `anomaly_detection` with explainable, evidence-cited review signals (never fraud determinations).
5. **Expense Assessment** applies policy rules and deterministic Python arithmetic (`Decimal`) to populate `expense_assessment`. When calculations have not run or fail (e.g., in mock mode), `provisional_eligible_amount` stays `None` and `financial_calculation_status` is explicitly `not_calculated` or `failed`—never `"0.00"`.
6. **Dependency & Failure Handling**:
   - Upstream failures are never silently skipped: if a required upstream dependency fails or is skipped, downstream nodes are explicitly marked `skipped` with dependency errors recorded in `agent_statuses` and `errors`.
   - Successful outputs and findings from non-blocked agents are preserved even when another agent fails.
   - `AssessmentReport.assessment_outcome` distinguishes `completed`, `partially_completed`, and `failed`. Claims with failed/incomplete essential agents transition to `ClaimStatus.FAILED` rather than `pending_human_review`.
7. **Report Aggregator** compiles `assessment_report` (`AssessmentReport`) preserving all `EvidenceReference` records, `warnings`, and `unresolved_items`, while keeping `requires_human_review = True`.

## 5. Module Boundaries

- **Shared Core (`app/core/`, `app/schemas/`, `app/graph/`, `app/api/`, `app/database/`)**: Owned by Member 1 (Architecture & Integration Lead). Team members must not make breaking changes to shared schemas or `ClaimState` without PR review.
- **Agent Modules (`app/agents/<agent_name>/`)**: Each of the five agents lives in its own package and exposes `async def run(state: ClaimState) -> dict`, returning only state updates conforming to `ClaimState` and `AgentResult`.
- **Local Standalone Mode**: When `USE_MOCK_AGENTS=true` and `ENABLE_SUPABASE=false` (the default in `.env.example`), the FastAPI service and LangGraph workflow run locally without Supabase or LLM credentials.
