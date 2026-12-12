"""Shared LangGraph ClaimState definition and state reducers/validators."""

from typing import Annotated, Any, TypedDict

from app.schemas.agent import AgentResult
from app.schemas.claim import Claim, Document
from app.schemas.enums import AgentName
from app.schemas.report import AssessmentReport

# Maps each agent to the dedicated ClaimState payload key it owns.
AGENT_STATE_DATA_KEYS: dict[AgentName, str] = {
    AgentName.DOCUMENT_INTELLIGENCE: "extracted_documents",
    AgentName.MEDICAL_VERIFICATION: "medical_verification",
    AgentName.POLICY_INTERPRETATION: "policy_interpretation",
    AgentName.ANOMALY_DETECTION: "anomaly_detection",
    AgentName.EXPENSE_ASSESSMENT: "expense_assessment",
}


def merge_agent_statuses(
    left: dict[AgentName, AgentResult] | None,
    right: dict[AgentName | str, AgentResult | dict[str, Any]] | None,
) -> dict[AgentName, AgentResult]:
    """LangGraph reducer that validates and merges per-agent AgentResult updates."""
    merged: dict[AgentName, AgentResult] = dict(left or {})
    if not right:
        return merged

    for raw_key, raw_result in right.items():
        agent_key = (
            raw_key if isinstance(raw_key, AgentName) else AgentName(str(raw_key))
        )
        result = (
            raw_result
            if isinstance(raw_result, AgentResult)
            else AgentResult.model_validate(raw_result)
        )
        if result.agent_name != agent_key:
            raise ValueError(
                f"Agent status key '{agent_key.value}' does not match "
                f"AgentResult.agent_name '{result.agent_name.value}'."
            )
        merged[agent_key] = result

    return merged


def merge_messages(
    left: list[str] | None,
    right: list[str] | None,
) -> list[str]:
    """LangGraph reducer that appends warning/error lists without mutating inputs."""
    merged = list(left or [])
    if right:
        for item in right:
            text = str(item).strip()
            if text:
                merged.append(text)
    return merged


class ClaimState(TypedDict):
    """Shared LangGraph state passed across all MediClaim AI workflow nodes."""

    claim: Claim
    documents: list[Document]
    extracted_documents: dict[str, Any]
    policy_interpretation: dict[str, Any]
    medical_verification: dict[str, Any]
    anomaly_detection: dict[str, Any]
    expense_assessment: dict[str, Any]
    agent_statuses: Annotated[dict[AgentName, AgentResult], merge_agent_statuses]
    warnings: Annotated[list[str], merge_messages]
    errors: Annotated[list[str], merge_messages]
    assessment_report: AssessmentReport | None


def create_initial_claim_state(
    claim: Claim,
    documents: list[Document] | None = None,
) -> ClaimState:
    """Build a complete, initialized ClaimState for starting a workflow run."""
    return ClaimState(
        claim=claim,
        documents=list(documents or []),
        extracted_documents={},
        policy_interpretation={},
        medical_verification={},
        anomaly_detection={},
        expense_assessment={},
        agent_statuses={},
        warnings=[],
        errors=[],
        assessment_report=None,
    )


def validate_agent_state_update(
    agent_name: AgentName,
    update: dict[str, Any],
) -> dict[str, Any]:
    """Enforce that an agent returns only its permitted state keys and valid AgentResult."""
    if not isinstance(update, dict):
        raise TypeError(
            f"Agent '{agent_name.value}' must return a dict, got {type(update).__name__}."
        )

    expected_data_key = AGENT_STATE_DATA_KEYS[agent_name]
    allowed_keys = {expected_data_key, "agent_statuses", "warnings", "errors"}
    unexpected_keys = set(update.keys()) - allowed_keys
    if unexpected_keys:
        raise ValueError(
            f"Agent '{agent_name.value}' returned unauthorized state keys: "
            f"{sorted(unexpected_keys)}."
        )

    if "agent_statuses" not in update:
        raise ValueError(
            f"Agent '{agent_name.value}' must return 'agent_statuses' with an AgentResult."
        )

    raw_statuses = update["agent_statuses"]
    if not isinstance(raw_statuses, dict):
        raise TypeError("'agent_statuses' must be a dict mapping AgentName to AgentResult.")

    validated_statuses = merge_agent_statuses(None, raw_statuses)
    if set(validated_statuses.keys()) != {agent_name}:
        raise ValueError(
            f"Agent '{agent_name.value}' must update only its own 'agent_statuses' entry."
        )

    normalized = dict(update)
    normalized["agent_statuses"] = validated_statuses

    if expected_data_key in normalized and not isinstance(
        normalized[expected_data_key], dict
    ):
        raise TypeError(
            f"'{expected_data_key}' returned by '{agent_name.value}' must be a dict."
        )

    for log_key in ("warnings", "errors"):
        if log_key in normalized:
            raw_list = normalized[log_key]
            if not isinstance(raw_list, list) or not all(
                isinstance(entry, str) for entry in raw_list
            ):
                raise TypeError(
                    f"'{log_key}' returned by '{agent_name.value}' must be a list[str]."
                )

    return normalized
