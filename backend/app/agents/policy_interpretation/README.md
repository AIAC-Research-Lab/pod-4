# Policy Interpretation Agent (`backend/app/agents/policy_interpretation/`)

**Owner:** Member 4 (Policy Interpretation)  
**Branch:** `feature/policy-agent`  
**Contract:** Exposes `async def run(state: ClaimState) -> dict` returning only `policy_interpretation`, `agent_statuses`, `warnings`, and `errors` without mutating `ClaimState`.

---

## 1. What Was Implemented

1. **Structured Rule & Chunk Schemas (`schemas.py`)**:
   - Pydantic v2 models for `PolicySectionChunk`, `RetrievedClause`, and structured rules (`CoverageRule`, `WaitingPeriodRule`, `ExclusionRule`, `RoomRentRule`, `CopaymentRule`, `DeductibleRule`, `SubLimitRule`) plus `PolicyInterpretationPayload` (`to_state_dict()`).
   - Every rule enforces evidence grounding (`EvidenceReference` with document ID/name, 1-based page number, section, and verbatim quote) or requires an explicit `uncertainty_note` of at least 10 characters.
   - Monetary `Decimal` fields serialize as JSON strings (`"5000"`, `"500000.00"`) to preserve exact precision for downstream deterministic Expense Assessment.
2. **Document Intelligence Adapter & Policy Chunker (`chunker.py`)**:
   - Isolates all upstream `extracted_documents` coupling inside `adapt_extracted_documents(...)`.
   - Primarily supports Document Intelligence's `ParsedDocumentResult.to_state_dict()` format (`policy_clauses` + `pages` keyed by `document_id`, inspected on `origin/feature/document-intelligence` commit `54e62a5`), with a fallback for simple `pages` or flat `text` dictionaries.
   - Segments pages by section headers and blank-line paragraphs, splits oversized blocks cleanly, and deduplicates page blocks against pre-extracted `policy_clauses` while capturing additional coverage wording.
3. **Deterministic Keyword/Section Retriever (`retriever.py`)**:
   - Ranks `PolicySectionChunk` items across all 7 rule categories (`coverage`, `waiting_period`, `exclusion`, `room_rent_limit`, `copayment`, `deductible`, `sub_limit`) using section-heading weights, boundary-safe keyword matching, Document Intelligence `clause_type` hints, and optional clinical diagnosis query boosts.
   - Zero vector database dependency.
4. **Deterministic-First & Guarded-LLM Interpreter (`interpreter.py`)**:
   - Extracts coverage sums insured, waiting period durations/types, permanent vs. conditional exclusions, room rent and ICU daily/percentage caps, proportionate deduction indicators, co-payment percentages and age thresholds, deductibles, and procedure sub-limits deterministically.
   - Runs **fully deterministic by default**. Only calls an `openai_compatible` endpoint (via standard-library `urllib.request` using shared `Settings` in `app/core/config.py`) when both `llm_api_key` and `llm_model` are set.
   - Strictly validates any LLM annotations: discards any quote not found verbatim in source chunks and any number not present in the quoted chunk text.
   - Builds standardized `Finding` objects (`AgentName.POLICY_INTERPRETATION`) with verbatim quotes, page references, and explicit `uncertainty_note` when values or page numbers are missing.
5. **LangGraph-Compatible Agent Runner (`runner.py`, `__init__.py`)**:
   - Exposes `run(state: ClaimState) -> dict` and `create_policy_interpretation_runner(settings=..., llm_requester=...)`.
   - Validates every output with `validate_agent_state_update(AgentName.POLICY_INTERPRETATION, ...)`.
   - Handles missing policy documents (`missing_policy`), unreadable/failed policy documents (`unreadable_policy`), incomplete policies (`no_rules_found`), and invalid `ClaimState` inputs explicitly without fabricating rules or mutating input state.

---

## 2. Files Created or Modified

All changes are confined to `backend/app/agents/policy_interpretation/`:

- `backend/app/agents/policy_interpretation/__init__.py` (modified — exports `run`, `create_policy_interpretation_runner`, `PolicyInterpretationPayload`)
- `backend/app/agents/policy_interpretation/schemas.py` (created)
- `backend/app/agents/policy_interpretation/chunker.py` (created)
- `backend/app/agents/policy_interpretation/retriever.py` (created)
- `backend/app/agents/policy_interpretation/interpreter.py` (created)
- `backend/app/agents/policy_interpretation/runner.py` (created)
- `backend/app/agents/policy_interpretation/README.md` (created — this document)
- `backend/app/agents/policy_interpretation/tests/__init__.py` (created)
- `backend/app/agents/policy_interpretation/tests/test_schemas.py` (created)
- `backend/app/agents/policy_interpretation/tests/test_chunker.py` (created)
- `backend/app/agents/policy_interpretation/tests/test_retriever.py` (created)
- `backend/app/agents/policy_interpretation/tests/test_interpreter.py` (created)
- `backend/app/agents/policy_interpretation/tests/test_runner.py` (created)

---

## 3. Dependencies Required

- **No new dependencies were added** to `backend/requirements.txt`.
- Uses existing `pydantic` from `backend/requirements.txt`, shared `app.schemas` / `app.core.config`, and Python 3.11+ standard library modules (`asyncio`, `decimal`, `json`, `re`, `statistics`, `urllib.request`, `unittest`).
- Optional LLM HTTP calls use `urllib.request` in a thread executor (`asyncio.to_thread`) rather than requiring `httpx` at runtime.

---

## 4. How to Run the Module

```python
from app.agents.policy_interpretation import run
from app.schemas import Claim, create_initial_claim_state

# Inside an async context with populated state["extracted_documents"]:
state_update = await run(state)
```

For custom configuration or testing without global environment side effects:

```python
from app.agents.policy_interpretation import create_policy_interpretation_runner
from app.core.config import Settings

runner = create_policy_interpretation_runner(
    settings=Settings(llm_api_key="", llm_model="")  # forces deterministic-only mode
)
state_update = await runner(state)
```

---

## 5. How to Test the Module

Run the unit test suite from `backend/`:

```powershell
# Using Python unittest (verified in Python 3.11 without extra test-runner DLLs)
C:\Python311\python.exe -m unittest discover -s app/agents/policy_interpretation/tests -v
```

In a full environment with `backend/requirements.txt` installed:

```bash
cd backend
pytest app/agents/policy_interpretation/tests -v
```

Coverage includes **success**, **invalid-input**, and **edge-case** tests across `schemas.py`, `chunker.py`, `retriever.py`, `interpreter.py`, and `runner.py`, including `validate_agent_state_update` and parallel reducer checks (`merge_agent_statuses`, `merge_messages`).

---

## 6. Known Limitations

1. **End-to-end `run_claim_assessment` workflow was NOT executed locally:** `langgraph` is not installed in the local Python 3.11 environment and Windows Application Control blocked `pip` on this machine, so full LangGraph graph execution (`app.graph.run_claim_assessment`) could not be run locally.
2. **`pytest` blocked locally by Windows Application Control:** Importing `pytest` fails on `unicodedata` DLL loading in this environment; all 18 unit tests were verified via Python's built-in `unittest` runner instead.
3. **Upstream `Document Intelligence` branch alignment:** `adapt_extracted_documents` in `chunker.py` was written against `origin/feature/document-intelligence` (`54e62a5`), which is not yet merged into `integration`. If Member 3 changes `ParsedDocumentResult.to_state_dict()` before merging, only `adapt_extracted_documents` needs updating.
4. **Deterministic extraction scope:** In deterministic-only mode (default when `llm_api_key` / `llm_model` are unset), complex multi-column policy tables or unusual phrasing may yield partial rules flagged with `uncertainty_note` and listed in `missing_or_ambiguous_clauses` for human review.
5. **No live LLM endpoint test:** Optional LLM enrichment was verified with an injected async mock requester (`llm_requester`) rather than a live external API call.

---

## 7. Integration Instructions (for Member 1 & Member 5)

1. **Workflow wiring (Member 1):** Register `app.agents.policy_interpretation.run` under `AgentName.POLICY_INTERPRETATION` in `agent_runners` when `settings.use_mock_agents` is `False`:
   ```python
   from app.agents.policy_interpretation import run as policy_interpretation_run
   from app.schemas import AgentName

   agent_runners = {
       AgentName.POLICY_INTERPRETATION: policy_interpretation_run,
       # ... other real agent runners
   }
   ```
2. **Reading policy rules downstream (Member 5 — Anomaly Detection & Expense Assessment):**
   Read `state["policy_interpretation"]` (`PolicyInterpretationPayload.to_state_dict()`):
   - Check `interpretation_status` (`"interpreted"`, `"partial"`, `"missing_policy"`, `"unreadable_policy"`, `"no_rules_found"`) and `coverage_rules_interpreted` (`bool`).
   - Consume typed rule lists (`coverage_rules`, `waiting_periods`, `exclusions`, `room_rent_limits`, `copayments`, `deductibles`, `sub_limits`) where all monetary amounts and percentages are stringified `Decimal` values.
   - Inspect `missing_or_ambiguous_clauses` and `unresolved_items` before applying deterministic calculations in Expense Assessment.
3. **Test relocation (optional at PR integration):** Unit tests currently live in `backend/app/agents/policy_interpretation/tests/` per module ownership boundaries; they can remain there or be referenced/moved into `backend/tests/` during integration PR review.
