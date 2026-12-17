"""LangGraph-compatible runner for the Policy Interpretation agent."""

from collections.abc import Awaitable, Callable
from statistics import mean
from typing import Any

from app.agents.policy_interpretation.chunker import (
    adapt_extracted_documents,
    chunk_policy_documents,
)
from app.agents.policy_interpretation.interpreter import (
    LlmRequester,
    interpret_retrieved_clauses,
)
from app.agents.policy_interpretation.retriever import retrieve_all_clauses
from app.agents.policy_interpretation.schemas import (
    InterpretationStatus,
    PolicyInterpretationPayload,
)
from app.core.config import Settings
from app.schemas.agent import AgentResult, Finding
from app.schemas.claim import Claim
from app.schemas.enums import AgentExecutionStatus, AgentName, FindingSeverity
from app.schemas.state import ClaimState, validate_agent_state_update

AgentRunner = Callable[[ClaimState], Awaitable[dict[str, Any]]]


def _dedupe_non_empty(items: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for raw in items:
        text = str(raw).strip()
        if text and text not in seen:
            seen.add(text)
            result.append(text)
    return result


def _extract_clinical_query_terms(extracted_documents: Any) -> list[str]:
    """Read diagnosis/procedure terms from upstream extraction without mutating it."""
    if not isinstance(extracted_documents, dict):
        return []
    terms: list[str] = []
    for value in extracted_documents.values():
        if not isinstance(value, dict):
            continue
        diagnoses = value.get("diagnoses")
        if isinstance(diagnoses, list):
            for diag in diagnoses:
                if not isinstance(diag, dict):
                    continue
                name_field = diag.get("name")
                if (
                    isinstance(name_field, dict)
                    and name_field.get("status") == "extracted"
                    and isinstance(name_field.get("value"), str)
                ):
                    terms.append(name_field["value"])
    return _dedupe_non_empty(terms)


def create_policy_interpretation_runner(
    *,
    settings: Settings | None = None,
    llm_requester: LlmRequester | None = None,
) -> AgentRunner:
    """Create a Policy Interpretation runner with optional injected settings/LLM."""

    async def _run(state: ClaimState) -> dict[str, Any]:
        if not isinstance(state, dict) or not isinstance(state.get("claim"), Claim):
            error_msg = "Policy Interpretation requires a valid Claim in ClaimState."
            failed_result = AgentResult(
                agent_name=AgentName.POLICY_INTERPRETATION,
                status=AgentExecutionStatus.FAILED,
                summary="Policy Interpretation failed due to missing or invalid Claim.",
                errors=[error_msg],
            )
            return validate_agent_state_update(
                AgentName.POLICY_INTERPRETATION,
                {
                    "policy_interpretation": {},
                    "agent_statuses": {AgentName.POLICY_INTERPRETATION: failed_result},
                    "warnings": [],
                    "errors": [error_msg],
                },
            )

        claim: Claim = state["claim"]
        documents = list(state.get("documents") or [])
        extracted_documents = state.get("extracted_documents") or {}

        collection = adapt_extracted_documents(extracted_documents, documents)
        warnings = list(collection.warnings)
        unresolved_items: list[str] = []
        findings: list[Finding] = []

        for doc in collection.policy_documents:
            warnings.extend(doc.warnings)
            unresolved_items.extend(doc.unresolved_items)

        source_doc_ids = [
            doc.document_id
            for doc in collection.policy_documents
            if doc.document_id is not None
        ]
        source_doc_names = [doc.file_name for doc in collection.policy_documents]

        # Case 1: No policy document available in extracted_documents
        if collection.missing_policy_document:
            unresolved_msg = (
                f"No readable policy document was available to interpret policy "
                f"'{claim.policy_number}'."
            )
            unresolved_items.append(unresolved_msg)
            findings.append(
                Finding(
                    agent_name=AgentName.POLICY_INTERPRETATION,
                    category="missing_policy_document",
                    description=(
                        f"Policy document for policy '{claim.policy_number}' was not "
                        "found in extracted documents; coverage terms, exclusions, "
                        "and limits remain unverified."
                    ),
                    severity=FindingSeverity.HIGH,
                    supporting_evidence=[],
                    source_document="missing_policy_document",
                    page_reference=None,
                    uncertainty_note=unresolved_msg,
                )
            )
            warnings_clean = _dedupe_non_empty(warnings) or [unresolved_msg]
            payload = PolicyInterpretationPayload(
                policy_number=claim.policy_number,
                interpretation_status=InterpretationStatus.MISSING_POLICY,
                coverage_rules_interpreted=False,
                source_policy_document_ids=source_doc_ids,
                source_policy_document_names=source_doc_names,
                total_chunks_examined=0,
                missing_or_ambiguous_clauses=[unresolved_msg],
                unresolved_items=_dedupe_non_empty(unresolved_items),
                llm_assisted=False,
            ).to_state_dict()
            result = AgentResult(
                agent_name=AgentName.POLICY_INTERPRETATION,
                status=AgentExecutionStatus.COMPLETED_WITH_WARNINGS,
                summary=(
                    f"Policy Interpretation completed with warnings: no policy document "
                    f"was available for policy '{claim.policy_number}'."
                ),
                findings=findings,
                data=payload,
                warnings=warnings_clean,
            )
            return validate_agent_state_update(
                AgentName.POLICY_INTERPRETATION,
                {
                    "policy_interpretation": payload,
                    "agent_statuses": {AgentName.POLICY_INTERPRETATION: result},
                    "warnings": warnings_clean,
                    "errors": [],
                },
            )

        chunks = chunk_policy_documents(collection)

        # Case 2: Policy document(s) present, but all were unreadable or failed
        if not chunks:
            doc_names = ", ".join(source_doc_names) or "policy_document"
            unresolved_msg = (
                f"Policy document(s) ({doc_names}) contained no readable clauses or text "
                f"for policy '{claim.policy_number}'."
            )
            unresolved_items.append(unresolved_msg)
            first_doc = collection.policy_documents[0]
            findings.append(
                Finding(
                    agent_name=AgentName.POLICY_INTERPRETATION,
                    category="unreadable_policy_document",
                    description=(
                        f"Policy document '{first_doc.file_name}' could not be read "
                        "or yielded no extractable policy wording."
                    ),
                    severity=FindingSeverity.HIGH,
                    supporting_evidence=[],
                    source_document=first_doc.file_name,
                    source_document_id=first_doc.document_id,
                    page_reference=None,
                    uncertainty_note=unresolved_msg,
                )
            )
            warnings_clean = _dedupe_non_empty(warnings) or [unresolved_msg]
            payload = PolicyInterpretationPayload(
                policy_number=claim.policy_number,
                interpretation_status=InterpretationStatus.UNREADABLE_POLICY,
                coverage_rules_interpreted=False,
                source_policy_document_ids=source_doc_ids,
                source_policy_document_names=source_doc_names,
                total_chunks_examined=0,
                missing_or_ambiguous_clauses=[unresolved_msg],
                unresolved_items=_dedupe_non_empty(unresolved_items),
                llm_assisted=False,
            ).to_state_dict()
            result = AgentResult(
                agent_name=AgentName.POLICY_INTERPRETATION,
                status=AgentExecutionStatus.COMPLETED_WITH_WARNINGS,
                summary=(
                    f"Policy Interpretation completed with warnings: policy document(s) "
                    f"for '{claim.policy_number}' had no readable wording."
                ),
                findings=findings,
                data=payload,
                warnings=warnings_clean,
            )
            return validate_agent_state_update(
                AgentName.POLICY_INTERPRETATION,
                {
                    "policy_interpretation": payload,
                    "agent_statuses": {AgentName.POLICY_INTERPRETATION: result},
                    "warnings": warnings_clean,
                    "errors": [],
                },
            )

        # Case 3: Retrieve and interpret policy clauses
        query_terms = _extract_clinical_query_terms(extracted_documents)
        retrieved = retrieve_all_clauses(chunks, query_terms=query_terms)
        interpreted = await interpret_retrieved_clauses(
            retrieved,
            default_currency=claim.currency,
            settings=settings,
            llm_requester=llm_requester,
        )

        warnings.extend(interpreted["warnings"])
        missing_or_ambiguous = _dedupe_non_empty(
            interpreted["missing_or_ambiguous_clauses"]
        )
        unresolved_items.extend(missing_or_ambiguous)
        findings.extend(interpreted["findings"])

        rule_count = (
            len(interpreted["coverage_rules"])
            + len(interpreted["waiting_periods"])
            + len(interpreted["exclusions"])
            + len(interpreted["room_rent_limits"])
            + len(interpreted["copayments"])
            + len(interpreted["deductibles"])
            + len(interpreted["sub_limits"])
        )

        if rule_count == 0:
            no_rules_msg = (
                f"Examined {len(chunks)} chunk(s) from policy '{claim.policy_number}', "
                "but no coverage, exclusion, waiting period, room rent, co-payment, "
                "deductible, or sub-limit clauses matched."
            )
            warnings.append(no_rules_msg)
            unresolved_items.append(no_rules_msg)
            first_doc = collection.policy_documents[0]
            findings.append(
                Finding(
                    agent_name=AgentName.POLICY_INTERPRETATION,
                    category="incomplete_policy_clauses",
                    description=no_rules_msg,
                    severity=FindingSeverity.MEDIUM,
                    supporting_evidence=[],
                    source_document=first_doc.file_name,
                    source_document_id=first_doc.document_id,
                    page_reference=None,
                    uncertainty_note=(
                        "Policy text was present, but expected coverage/limit clauses "
                        "could not be identified automatically."
                    ),
                )
            )
            interp_status = InterpretationStatus.NO_RULES_FOUND
            coverage_interpreted = False
        elif collection.unreadable_policy_documents or missing_or_ambiguous:
            interp_status = InterpretationStatus.PARTIAL
            coverage_interpreted = True
            if collection.unreadable_policy_documents:
                unresolved_items.append(
                    "One or more policy documents could not be read: "
                    + ", ".join(collection.unreadable_policy_documents)
                )
        else:
            interp_status = InterpretationStatus.INTERPRETED
            coverage_interpreted = True

        warnings_clean = _dedupe_non_empty(warnings)
        unresolved_clean = _dedupe_non_empty(unresolved_items)

        payload = PolicyInterpretationPayload(
            policy_number=claim.policy_number,
            interpretation_status=interp_status,
            coverage_rules_interpreted=coverage_interpreted,
            source_policy_document_ids=source_doc_ids,
            source_policy_document_names=source_doc_names,
            total_chunks_examined=len(chunks),
            coverage_rules=interpreted["coverage_rules"],
            waiting_periods=interpreted["waiting_periods"],
            exclusions=interpreted["exclusions"],
            room_rent_limits=interpreted["room_rent_limits"],
            copayments=interpreted["copayments"],
            deductibles=interpreted["deductibles"],
            sub_limits=interpreted["sub_limits"],
            missing_or_ambiguous_clauses=missing_or_ambiguous,
            unresolved_items=unresolved_clean,
            llm_assisted=interpreted["llm_assisted"],
        ).to_state_dict()

        confidences = [f.confidence for f in findings if f.confidence is not None]
        avg_confidence = (
            round(mean(confidences), 2) if confidences and rule_count > 0 else None
        )

        exec_status = (
            AgentExecutionStatus.COMPLETED_WITH_WARNINGS
            if warnings_clean or interp_status != InterpretationStatus.INTERPRETED
            else AgentExecutionStatus.COMPLETED
        )
        if exec_status == AgentExecutionStatus.COMPLETED_WITH_WARNINGS and not warnings_clean:
            warnings_clean = [
                "Policy Interpretation completed with partial or ambiguous clauses requiring review."
            ]

        summary = (
            f"Interpreted {rule_count} policy rule(s) across {len(chunks)} chunk(s) "
            f"for policy '{claim.policy_number}' ({interp_status.value})."
        )
        result = AgentResult(
            agent_name=AgentName.POLICY_INTERPRETATION,
            status=exec_status,
            summary=summary,
            findings=findings,
            data=payload,
            confidence=avg_confidence,
            warnings=warnings_clean,
        )

        return validate_agent_state_update(
            AgentName.POLICY_INTERPRETATION,
            {
                "policy_interpretation": payload,
                "agent_statuses": {AgentName.POLICY_INTERPRETATION: result},
                "warnings": warnings_clean,
                "errors": [],
            },
        )

    return _run


async def run(state: ClaimState) -> dict[str, Any]:
    """Execute the Policy Interpretation agent against ClaimState."""
    runner = create_policy_interpretation_runner()
    return await runner(state)
