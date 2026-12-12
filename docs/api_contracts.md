# MediClaim AI — API & Agent Contracts

## 1. API Conventions & Implemented Endpoints

- **Base Prefix**: `/api/v1` (configurable via `API_V1_PREFIX`)
- **Serialization**: JSON (Pydantic v2 models; `Decimal` monetary fields serialize as JSON strings such as `"42500.00"`)
- **Interactive Docs**: Swagger UI at `/docs`, ReDoc at `/redoc`, OpenAPI schema at `/openapi.json`
- **Error Format**: Consistent `ErrorResponse` JSON envelope:

```json
{
  "error_code": "claim_not_found",
  "detail": "Claim '...' was not found.",
  "details": null,
  "timestamp": "2026-12-12T16:30:00Z"
}
```

### Endpoints

| Method | Path | Purpose | Status |
| --- | --- | --- | --- |
| `GET` | `/health` | Service health and runtime mode check (`mock_agents`, `supabase_enabled`) | Implemented (Stage 3) |
| `POST` | `/api/v1/claims` | Create a new synthetic claim record | Implemented (Stage 3) |
| `GET` | `/api/v1/claims` | List registered claims | Implemented (Stage 3) |
| `GET` | `/api/v1/claims/{claim_id}` | Retrieve a single claim record | Implemented (Stage 3) |
| `POST` | `/api/v1/claims/{claim_id}/documents` | Upload and register a claim document (multipart/form-data) | Implemented (Stage 3) |
| `GET` | `/api/v1/claims/{claim_id}/documents` | List documents registered for a claim | Implemented (Stage 3) |
| `POST` | `/api/v1/claims/{claim_id}/assess` | Run the LangGraph claim assessment pipeline | Implemented (Stage 3) |
| `GET` | `/api/v1/claims/{claim_id}/status` | Fetch claim processing and per-agent execution status | Implemented (Stage 3) |
| `GET` | `/api/v1/claims/{claim_id}/report` | Fetch full `AssessmentReport` for human review | Implemented (Stage 3) |

### Request & Response Formats

#### `GET /health`
```json
{
  "status": "ok",
  "app_name": "MediClaim AI",
  "environment": "development",
  "mock_agents": true,
  "supabase_enabled": false
}
```

#### `POST /api/v1/claims` (`201 Created`)
Request body (`ClaimCreateRequest`):
```json
{
  "claim_number": "SYN-CLM-2026-001",
  "policy_number": "SYN-POL-9001",
  "patient_reference": "SYN-PAT-001",
  "hospital_name": "Synthetic General Hospital",
  "admission_date": "2026-10-01",
  "discharge_date": "2026-10-05",
  "claimed_amount": "42500.00",
  "currency": "INR",
  "metadata": {}
}
```
Response body: `Claim` model with `claim_id`, `status: "submitted"`, `created_at`, and `updated_at`.

#### `POST /api/v1/claims/{claim_id}/documents` (`201 Created`)
Multipart form fields:
- `document_type`: one of `hospital_bill`, `discharge_summary`, `prescription`, `policy_document`, `diagnostic_report`, `other`
- `file`: `.pdf`, `.png`, `.jpg`, or `.jpeg` (validated by extension, MIME type, magic signature, and `MAX_UPLOAD_SIZE_MB`)

Response body (`DocumentUploadResponse`):
```json
{
  "document": {
    "document_id": "...",
    "claim_id": "...",
    "document_type": "hospital_bill",
    "file_name": "synthetic_bill.pdf",
    "storage_bucket": "local-temporary",
    "storage_path": "<claim_id>/<uuid>_synthetic_bill.pdf",
    "mime_type": "application/pdf",
    "page_count": null,
    "ocr_applied": false,
    "extracted_payload": {},
    "created_at": "..."
  },
  "storage_mode": "local_temporary",
  "persistence_notice": "Stored in temporary local development storage outside frontend/. Not durable production persistence; Supabase Storage will be used when enabled."
}
```

#### `POST /api/v1/claims/{claim_id}/assess` (`200 OK` / `409 Conflict`)
Runs the LangGraph workflow (`document_intelligence` -> parallel `policy_interpretation` & `medical_verification` -> `anomaly_detection` -> `expense_assessment` -> `report_aggregator`) and returns `AssessmentRunResponse` containing `claim`, `report` (`AssessmentReport`), `agent_statuses`, `warnings`, and `errors`.
- Returns `409 Conflict` (`assessment_in_progress`) if the claim is currently in `processing` state.
- In default mock mode (`app/graph/mocks.py`), agents return clearly labelled synthetic fixture metadata (`mock_mode: true`, `synthetic_fixture: true`), empty `findings`, `financial_calculation_status: "not_calculated"`, and `provisional_eligible_amount: null` (never `"0.00"`).
- If any essential agent fails, downstream dependent agents are explicitly marked `skipped` with dependency errors, successful agent results/findings are preserved, `report.assessment_outcome` is `"partially_completed"` or `"failed"`, and `claim.status` becomes `"failed"`.

#### `GET /api/v1/claims/{claim_id}/status` (`200 OK`)
Returns `ClaimStatusResponse` (`claim_id`, `claim_number`, `claim_status`, `assessment_outcome`, `financial_calculation_status`, `agent_statuses`, `warnings`, `errors`, `report_available`).

#### `GET /api/v1/claims/{claim_id}/report` (`200 OK`)
Returns the `AssessmentReport` (`requires_human_review: true`, `advisory_status: "pending_human_review"`), or `404` (`assessment_report_not_found`) if assessment has not been run yet.

---

## 2. Shared Pydantic Models & `ClaimState` (`backend/app/schemas/`)

All five agents and API handlers must import shared contracts from `app.schemas`:

### Enumerations (`app/schemas/enums.py`)

- **`ClaimStatus`**: `submitted`, `processing`, `pending_human_review`, `human_reviewed`, `failed` (autonomous approval/rejection statuses are prohibited).
- **`DocumentType`**: `hospital_bill`, `discharge_summary`, `prescription`, `policy_document`, `diagnostic_report`, `other`.
- **`AgentName`**: `document_intelligence`, `medical_verification`, `policy_interpretation`, `anomaly_detection`, `expense_assessment`.
- **`AgentExecutionStatus`**: `pending`, `running`, `completed`, `completed_with_warnings`, `failed`, `skipped`.
- **`FindingSeverity`**: `info`, `low`, `medium`, `high`, `critical`.
- **`AssessmentOutcome`**: `completed`, `partially_completed`, `failed`.
- **`FinancialCalculationStatus`**: `calculated`, `not_calculated`, `failed`.

### Core Models (`claim.py`, `agent.py`, `report.py`)

- **`Claim`**: Core claim metadata (`claim_id`, `claim_number`, `policy_number`, `patient_reference`, `hospital_name`, `admission_date`, `discharge_date`, `claimed_amount: Decimal`, `currency`, `status: ClaimStatus`, `metadata`, `created_at`, `updated_at`). Validates `discharge_date >= admission_date` and 3-letter uppercase ISO `currency`. Monetary `Decimal` fields serialize as JSON strings (`"42500.00"`) to preserve exact precision.
- **`Document`**: Uploaded document reference (`document_id`, `claim_id`, `document_type: DocumentType`, `file_name`, `storage_bucket`, `storage_path`, `mime_type`, `page_count`, `ocr_applied`, `extracted_payload`, `created_at`).
- **`EvidenceReference`**: Grounding pointer (`document_id`, `document_name`, `page_number`, `section`, `quote`, `bounding_box`).
- **`Finding`**: Standardized agent finding (`finding_id`, `agent_name: AgentName`, `category`, `description`, `severity: FindingSeverity`, `supporting_evidence: list[EvidenceReference]`, `source_document`, `source_document_id`, `page_reference`, `confidence`, `uncertainty_note`). `confidence` (`0.0` to `1.0`) is optional. Ordinary factual findings require non-empty `supporting_evidence`; evidence-free findings (`supporting_evidence=[]`) are permitted only when a clear `uncertainty_note` (at least 10 characters) explains why evidence is unavailable—never fabricate evidence.
- **`AgentResult`**: Standardized output envelope for every agent (`agent_name: AgentName`, `status: AgentExecutionStatus`, `summary`, `findings: list[Finding]`, `data: dict[str, Any]`, `confidence`, `warnings: list[str]`, `errors: list[str]`, `executed_at`). Enforces that every finding's `agent_name` matches `AgentResult.agent_name`, `failed` results include `errors`, and `completed_with_warnings` results include `warnings`.
- **`AssessmentReport`**: Final consolidated output (`report_id`, `claim_id`, `claim_number`, `requires_human_review: Literal[True] = True`, `advisory_status: Literal["pending_human_review"] = "pending_human_review"`, `assessment_outcome: AssessmentOutcome`, `financial_calculation_status: FinancialCalculationStatus`, `executive_summary`, `agent_results: dict[AgentName, AgentResult]`, `findings: list[Finding]`, `claimed_amount: Decimal`, `provisional_eligible_amount: Decimal | None`, `currency`, `expense_breakdown`, `unresolved_items: list[str]`, `warnings`, `errors`, `generated_at`). Monetary `Decimal` fields serialize as JSON strings to preserve exact precision, and `provisional_eligible_amount` must be `null` unless `financial_calculation_status == "calculated"`.

### LangGraph `ClaimState` (`app/schemas/state.py`)

`ClaimState` is a `TypedDict` compatible with `langgraph.graph.StateGraph`:

- `claim: Claim`
- `documents: list[Document]`
- `extracted_documents: dict[str, Any]`
- `policy_interpretation: dict[str, Any]`
- `medical_verification: dict[str, Any]`
- `anomaly_detection: dict[str, Any]`
- `expense_assessment: dict[str, Any]`
- `agent_statuses: Annotated[dict[AgentName, AgentResult], merge_agent_statuses]`
- `warnings: Annotated[list[str], merge_messages]`
- `errors: Annotated[list[str], merge_messages]`
- `assessment_report: AssessmentReport | None`

The five per-agent payload fields remain flexible `dict[str, Any]` structures for now; typed sub-models (such as expense line items and policy coverage rules) will be introduced later as module outputs stabilize.

Workflow execution order supported by `ClaimState`:
`document_intelligence` -> (`policy_interpretation` || `medical_verification` in parallel) -> `anomaly_detection` -> `expense_assessment` -> report generation.

Helper utilities in `app/schemas/state.py`:
- `create_initial_claim_state(claim, documents=None)` builds a complete initial `ClaimState`.
- `validate_agent_state_update(agent_name, update)` verifies that an agent updates only its own `AGENT_STATE_DATA_KEYS[agent_name]` payload, its own `agent_statuses` entry with a valid `AgentResult`, and optional `warnings`/`errors`.

---

## 3. Common Agent Interface Contract

Every agent module in `backend/app/agents/<agent_name>/` must expose:

```python
async def run(state: ClaimState) -> dict:
    ...
```

### Rules for Every Agent

1. Accept `state: ClaimState` without mutating input collections in place.
2. Return a partial `dict` containing only the `ClaimState` keys owned by that agent:
   - Its agent-specific data key (see below)
   - Updated `agent_statuses` entry containing a valid `AgentResult`
   - Optional `warnings` / `errors` additions
3. Every `Finding` inside `AgentResult.findings` **must** include:
   - `description` (clear explanation)
   - `severity` (`info` | `low` | `medium` | `high` | `critical`)
   - `supporting_evidence` (non-empty `list[EvidenceReference]` for ordinary factual findings; empty only if `uncertainty_note` explains why evidence is unavailable)
   - `source_document` (document ID or filename)
   - `page_reference` (1-based page number or `None` if document-wide, with explanation)
   - Optional `confidence` (`0.0` to `1.0`) and/or `uncertainty_note` (required when `supporting_evidence` is empty)
4. Never emit autonomous claim approval/rejection decisions or fraud declarations.

---

## 4. Individual Agent Input / Output Contracts

### 4.1 Document Intelligence (`backend/app/agents/document_intelligence/`)

- **Owner**: Member 2
- **Expected Input from `ClaimState`**:
  - `claim`: Claim context
  - `documents`: List of `Document` records (paths/bytes/references to bills, discharge summaries, prescriptions, policies)
- **Processing Responsibilities**:
  - Extract page-level text via PyMuPDF and fall back to Tesseract OCR for scanned pages.
  - Structure key entities (bill line items, dates, hospital/doctor info, diagnoses, medications, policy clauses) with page references and OCR confidence.
- **Expected State Output (`dict`)**:
  - `extracted_documents`: Structured extraction dictionary keyed by `document_id`, preserving page numbers and OCR metadata.
  - `agent_statuses`: `{"document_intelligence": AgentResult(...)}`

### 4.2 Medical Verification (`backend/app/agents/medical_verification/`)

- **Owner**: Member 3
- **Expected Input from `ClaimState`**:
  - `claim`: Claim dates and metadata
  - `extracted_documents`: Extracted text and structured clinical/billing entities from Document Intelligence
- **Processing Responsibilities**:
  - Cross-check clinical consistency across discharge summary, prescriptions, diagnostics, and hospital bills (e.g., admission/discharge dates match billed stay days; billed medications/procedures align with documented diagnosis and treatment).
- **Expected State Output (`dict`)**:
  - `medical_verification`: Structured consistency summary and verified clinical facts.
  - `agent_statuses`: `{"medical_verification": AgentResult(...)}` (findings must cite source documents and pages).

### 4.3 Policy Interpretation (`backend/app/agents/policy_interpretation/`)

- **Owner**: Member 4
- **Expected Input from `ClaimState`**:
  - `claim`: Policy number and claim metadata
  - `extracted_documents`: Extracted policy wording, schedule of benefits, and clinical context
- **Processing Responsibilities**:
  - Interpret coverage clauses, exclusions, waiting periods, room-rent limits, co-payment percentages, deductibles, and procedure sub-limits, citing exact policy pages/sections.
- **Expected State Output (`dict`)**:
  - `policy_interpretation`: Machine-readable policy rules (limits, percentages, exclusions, applicability notes) for deterministic expense calculation.
  - `agent_statuses`: `{"policy_interpretation": AgentResult(...)}`

### 4.4 Anomaly Detection (`backend/app/agents/anomaly_detection/`)

- **Owner**: Member 5
- **Expected Input from `ClaimState`**:
  - `claim`: Claim metadata
  - `extracted_documents`: Extracted bills, clinical notes, and policy data
  - `medical_verification`: Clinical consistency findings
  - `policy_interpretation`: Coverage/exclusion context
- **Processing Responsibilities**:
  - Identify explainable anomalies (duplicate line items, date mismatches, unexplained quantity spikes, billing outside admission window, uncorroborated high-cost items).
  - Must frame findings as explainable review signals with uncertainty—never as fraud verdicts.
- **Expected State Output (`dict`)**:
  - `anomaly_detection`: Structured anomaly summary and risk indicators for reviewer attention.
  - `agent_statuses`: `{"anomaly_detection": AgentResult(...)}`

### 4.5 Expense Assessment (`backend/app/agents/expense_assessment/`)

- **Owner**: Member 4
- **Expected Input from `ClaimState`**:
  - `claim`: Claimed amount and currency
  - `extracted_documents`: Itemized bill line items
  - `policy_interpretation`: Deterministic policy rules (sub-limits, co-pay, deductibles, exclusions)
  - `medical_verification` & `anomaly_detection`: Flagged/disallowed/review-needed items
- **Processing Responsibilities**:
  - Categorize billed line items and compute **provisional eligible expenses** using **deterministic Python arithmetic** (`Decimal` or explicit rounding rules—never LLM math).
  - Document deductions and items held for human verification.
- **Expected State Output (`dict`)**:
  - `expense_assessment`: Itemized breakdown, deductions, `claimed_amount`, `provisional_eligible_amount`, and items flagged for human review.
  - `agent_statuses`: `{"expense_assessment": AgentResult(...)}`
