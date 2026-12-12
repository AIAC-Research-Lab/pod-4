# MediClaim AI — Development Guide

## 1. Prerequisites

- **Python**: 3.11+ (tested on Python 3.13)
- **Tesseract OCR** (only required when Member 2 runs real OCR on scanned documents; not needed for mock mode or unit tests)
- **Node.js + npm** (only needed later for `frontend/`)

## 2. Local Backend Setup

Run commands from the repository root or `backend/` directory:

```bash
cd backend
python -m venv .venv

# Windows PowerShell
.\.venv\Scripts\Activate.ps1
# macOS / Linux
# source .venv/bin/activate

pip install -r requirements.txt
cp .env.example .env
```

### Running Without External Credentials

By default, `.env.example` sets:

```env
USE_MOCK_AGENTS=true
ENABLE_SUPABASE=false
```

This allows the FastAPI server, LangGraph workflow skeleton, and test suite to run locally without Supabase or LLM API credentials.

Start the API server from `backend/`:

```bash
uvicorn app.main:app --reload
```

Run tests from `backend/`:

```bash
pytest
```

## 3. Coding & Quality Standards

- **Type Hints**: All functions, methods, and state definitions must use explicit Python type hints.
- **Pydantic Validation**: Validate all API payloads, settings, and agent outputs (`AgentResult`, `Finding`, `EvidenceReference`) through Pydantic models.
- **Deterministic Financial Math**: Use Python (`decimal.Decimal` or exact deterministic arithmetic) for all expense calculations. Never ask an LLM to sum, subtract, or compute percentages for financial figures.
- **No Hardcoded Secrets**: Never commit `.env` files, API keys, or service role tokens. Use `backend/app/core/config.py` (`Settings`).
- **Exception Handling**: Catch and contextualize external service or parsing errors cleanly; surface structured warnings/errors in `ClaimState` rather than crashing silently.
- **Synthetic Data Only**: Never upload or commit real patient PII, PHI, or real insurance policy documents.
- **No Incompatible Agent Formats**: Every agent must expose `async def run(state: ClaimState) -> dict` and populate `agent_statuses` with `AgentResult`.

## 4. Implementing an Agent Module (For Team Members)

1. Work inside your assigned package under `backend/app/agents/<your_agent>/`.
2. Keep helper modules (prompts, parsers, calculators, OCR utilities) inside your agent package or propose shared helpers via PR.
3. Implement `async def run(state: ClaimState) -> dict` matching `docs/api_contracts.md`.
4. Add unit tests for your agent in `backend/tests/` using synthetic fixtures.
5. Do not alter `ClaimState`, shared schemas, or `app/graph/` wiring without coordinating with Member 1 (Integration Lead).
