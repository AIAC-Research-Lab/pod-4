"""LangGraph claim assessment workflow and hardened deterministic aggregator."""

from collections.abc import Awaitable, Callable
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any

from langgraph.graph import END, START, StateGraph

from app.graph.mocks import get_default_mock_runners
from app.schemas import (
    AGENT_STATE_DATA_KEYS,
    AgentExecutionStatus,
    AgentName,
    AgentResult,
    AssessmentOutcome,
    AssessmentReport,
    Claim,
    ClaimState,
    ClaimStatus,
    Document,
    FinancialCalculationStatus,
    Finding,
    create_initial_claim_state,
    validate_agent_state_update,
)

AgentRunner = Callable[[ClaimState], Awaitable[dict[str, Any]]]

_TWO_DP = Decimal("0.01")

# Required upstream agents before each node can execute cleanly.
AGENT_DEPENDENCIES: dict[AgentName, tuple[AgentName, ...]] = {
    AgentName.DOCUMENT_INTELLIGENCE: (),
    AgentName.POLICY_INTERPRETATION: (AgentName.DOCUMENT_INTELLIGENCE,),
    AgentName.MEDICAL_VERIFICATION: (AgentName.DOCUMENT_INTELLIGENCE,),
    AgentName.ANOMALY_DETECTION: (
        AgentName.DOCUMENT_INTELLIGENCE,
        AgentName.POLICY_INTERPRETATION,
        AgentName.MEDICAL_VERIFICATION,
    ),
    AgentName.EXPENSE_ASSESSMENT: (
        AgentName.DOCUMENT_INTELLIGENCE,
        AgentName.POLICY_INTERPRETATION,
        AgentName.MEDICAL_VERIFICATION,
        AgentName.ANOMALY_DETECTION,
    ),
}

_SUCCESS_STATUSES = {
    AgentExecutionStatus.COMPLETED,
    AgentExecutionStatus.COMPLETED_WITH_WARNINGS,
}


def _dedupe_preserve_order(items: list[str]) -> list[str]:
    seen: set[str] = set()
    unique: list[str] = []
    for item in items:
        cleaned = item.strip()
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            unique.append(cleaned)
    return unique


def _find_blocked_dependencies(
    agent_name: AgentName,
    agent_statuses: dict[AgentName, AgentResult],
) -> list[str]:
    """Return upstream dependencies that failed, were skipped, or did not run."""
    blocked: list[str] = []
    for dep in AGENT_DEPENDENCIES[agent_name]:
        dep_result = agent_statuses.get(dep)
        if dep_result is None or dep_result.status not in _SUCCESS_STATUSES:
            blocked.append(dep.value)
    return blocked


def _wrap_agent_node(agent_name: AgentName, runner: AgentRunner) -> AgentRunner:
    """Wrap an agent runner with dependency checks, validation, and failure capture."""

    async def _node(state: ClaimState) -> dict[str, Any]:
        data_key = AGENT_STATE_DATA_KEYS[agent_name]
        blocked_by = _find_blocked_dependencies(
            agent_name, state.get("agent_statuses", {})
        )
        if blocked_by:
            dep_error = (
                f"Agent '{agent_name.value}' was blocked because required upstream "
                f"dependency failed or did not complete: {', '.join(blocked_by)}."
            )
            skipped_result = AgentResult(
                agent_name=agent_name,
                status=AgentExecutionStatus.SKIPPED,
                summary=(
                    f"{agent_name.value} skipped due to failed/incomplete dependency: "
                    f"{', '.join(blocked_by)}."
                ),
                data={"blocked_by": blocked_by},
                errors=[dep_error],
            )
            return {
                data_key: {"blocked_by": blocked_by},
                "agent_statuses": {agent_name: skipped_result},
                "errors": [dep_error],
            }

        try:
            raw_update = await runner(state)
            validated = validate_agent_state_update(agent_name, raw_update)
            agent_result = validated["agent_statuses"][agent_name]
            if agent_result.status == AgentExecutionStatus.FAILED:
                combined_errors = list(validated.get("errors", []))
                for err in agent_result.errors:
                    if err not in combined_errors:
                        combined_errors.append(err)
                validated["errors"] = combined_errors
            return validated
        except Exception as exc:
            error_msg = f"Agent '{agent_name.value}' failed: {exc}"
            failed_result = AgentResult(
                agent_name=agent_name,
                status=AgentExecutionStatus.FAILED,
                summary=f"{agent_name.value} failed during execution.",
                errors=[error_msg],
            )
            return {
                data_key: {},
                "agent_statuses": {agent_name: failed_result},
                "errors": [error_msg],
            }

    return _node


def _resolve_financial_outcome(
    expense_result: AgentResult | None,
    expense_data: dict[str, Any],
) -> tuple[Decimal | None, FinancialCalculationStatus, list[str]]:
    """Resolve deterministic Decimal financial outcome without fabricating 0.00."""
    if expense_result is None or expense_result.status in {
        AgentExecutionStatus.SKIPPED,
        AgentExecutionStatus.PENDING,
        AgentExecutionStatus.RUNNING,
    }:
        return None, FinancialCalculationStatus.NOT_CALCULATED, []

    if expense_result.status == AgentExecutionStatus.FAILED:
        return None, FinancialCalculationStatus.FAILED, []

    raw_calc_status = str(expense_data.get("calculation_status", "")).strip().lower()
    raw_value = expense_data.get("provisional_eligible_amount")

    if (
        raw_calc_status == FinancialCalculationStatus.NOT_CALCULATED.value
        or raw_value is None
    ):
        return None, FinancialCalculationStatus.NOT_CALCULATED, []

    try:
        amount = Decimal(str(raw_value)).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
    except (InvalidOperation, TypeError, ValueError):
        return (
            None,
            FinancialCalculationStatus.FAILED,
            [f"Expense assessment returned invalid monetary value: {raw_value!r}."],
        )

    if amount < Decimal("0.00"):
        return (
            None,
            FinancialCalculationStatus.FAILED,
            ["Expense assessment returned a negative eligible amount."],
        )

    return amount, FinancialCalculationStatus.CALCULATED, []


def _collect_unresolved_items(
    agent_statuses: dict[AgentName, AgentResult],
    findings: list[Finding],
    financial_status: FinancialCalculationStatus,
) -> list[str]:
    """Collect explicit unresolved items, uncertainty notes, and blocked/failed steps."""
    items: list[str] = []

    for agent_name in AgentName:
        result = agent_statuses.get(agent_name)
        if result is None:
            items.append(f"Agent '{agent_name.value}' did not run.")
            continue

        if result.status == AgentExecutionStatus.FAILED:
            items.append(
                f"Agent '{agent_name.value}' failed: "
                + ("; ".join(result.errors) or result.summary)
            )
        elif result.status == AgentExecutionStatus.SKIPPED:
            items.append(
                f"Agent '{agent_name.value}' did not complete: {result.summary}"
            )

        raw_unresolved = result.data.get("unresolved_items", [])
        if isinstance(raw_unresolved, list):
            for entry in raw_unresolved:
                items.append(str(entry))

    for finding in findings:
        if finding.uncertainty_note:
            items.append(
                f"[{finding.agent_name.value}:{finding.category}] "
                f"{finding.uncertainty_note}"
            )

    if financial_status == FinancialCalculationStatus.NOT_CALCULATED:
        items.append("Provisional eligible expense amount was not calculated.")
    elif financial_status == FinancialCalculationStatus.FAILED:
        items.append("Provisional eligible expense calculation failed.")

    return _dedupe_preserve_order(items)


async def _report_aggregator_node(state: ClaimState) -> dict[str, Any]:
    """Assemble AssessmentReport deterministically while preserving partial results."""
    claim = state["claim"]
    agent_statuses = dict(state.get("agent_statuses", {}))
    warnings = _dedupe_preserve_order(list(state.get("warnings", [])))
    errors = _dedupe_preserve_order(list(state.get("errors", [])))

    all_findings: list[Finding] = []
    succeeded_agents: list[str] = []
    failed_agents: list[str] = []
    skipped_or_incomplete: list[str] = []

    for agent_name in AgentName:
        result = agent_statuses.get(agent_name)
        if result is None:
            skipped_or_incomplete.append(agent_name.value)
            continue

        if result.status in _SUCCESS_STATUSES:
            succeeded_agents.append(agent_name.value)
            # Preserve findings and all EvidenceReference records intact
            all_findings.extend(
                finding.model_copy(deep=True) for finding in result.findings
            )
        elif result.status == AgentExecutionStatus.FAILED:
            failed_agents.append(agent_name.value)
        else:
            skipped_or_incomplete.append(agent_name.value)

        for agent_warning in result.warnings:
            if agent_warning not in warnings:
                warnings.append(agent_warning)

    expense_data = dict(state.get("expense_assessment", {}))
    expense_result = agent_statuses.get(AgentName.EXPENSE_ASSESSMENT)
    provisional_eligible, financial_status, parse_errors = _resolve_financial_outcome(
        expense_result, expense_data
    )
    if parse_errors:
        errors = _dedupe_preserve_order(errors + parse_errors)

    if not failed_agents and not skipped_or_incomplete:
        outcome = AssessmentOutcome.COMPLETED
    elif succeeded_agents:
        outcome = AssessmentOutcome.PARTIALLY_COMPLETED
    else:
        outcome = AssessmentOutcome.FAILED

    unresolved_items = _collect_unresolved_items(
        agent_statuses, all_findings, financial_status
    )

    eligible_text = (
        f"{provisional_eligible} {claim.currency}"
        if provisional_eligible is not None
        else f"not calculated ({financial_status.value})"
    )

    if outcome == AssessmentOutcome.COMPLETED:
        executive_summary = (
            "Assessment workflow completed and requires human reviewer sign-off. "
            f"Collected {len(all_findings)} evidence-cited finding(s); provisional "
            f"eligible amount: {eligible_text}. Findings are advisory review signals "
            "only and never constitute a fraud determination."
        )
    elif outcome == AssessmentOutcome.PARTIALLY_COMPLETED:
        executive_summary = (
            "Assessment workflow partially completed with errors "
            f"(succeeded: {', '.join(succeeded_agents)}; "
            f"failed: {', '.join(failed_agents) or 'none'}; "
            f"blocked/incomplete: {', '.join(skipped_or_incomplete) or 'none'}). "
            f"Preserved {len(all_findings)} finding(s) from completed agents; "
            f"provisional eligible amount: {eligible_text}. Human review is required."
        )
    else:
        executive_summary = (
            "Assessment workflow failed before any domain agent succeeded "
            f"(failed: {', '.join(failed_agents) or 'none'}; "
            f"blocked/incomplete: {', '.join(skipped_or_incomplete) or 'none'}). "
            "Provisional eligible amount is not calculated. Human review is required."
        )

    report = AssessmentReport(
        claim_id=claim.claim_id,
        claim_number=claim.claim_number,
        assessment_outcome=outcome,
        financial_calculation_status=financial_status,
        executive_summary=executive_summary,
        agent_results=agent_statuses,
        findings=all_findings,
        claimed_amount=claim.claimed_amount.quantize(_TWO_DP, rounding=ROUND_HALF_UP),
        provisional_eligible_amount=provisional_eligible,
        currency=claim.currency,
        expense_breakdown=expense_data,
        unresolved_items=unresolved_items,
        warnings=warnings,
        errors=errors,
    )

    return {
        "assessment_report": report,
        "errors": parse_errors,
    }


def build_assessment_workflow(
    agent_runners: dict[AgentName, AgentRunner] | None = None,
):
    """Compile the LangGraph workflow preserving the approved execution topology.

    Execution order:
    document_intelligence -> (policy_interpretation || medical_verification)
    -> anomaly_detection -> expense_assessment -> report_aggregator
    """
    runners = get_default_mock_runners()
    if agent_runners:
        runners.update(agent_runners)

    builder = StateGraph(ClaimState)

    for agent_name in AgentName:
        builder.add_node(
            agent_name.value, _wrap_agent_node(agent_name, runners[agent_name])
        )

    builder.add_node("report_aggregator", _report_aggregator_node)

    builder.add_edge(START, AgentName.DOCUMENT_INTELLIGENCE.value)
    builder.add_edge(
        AgentName.DOCUMENT_INTELLIGENCE.value, AgentName.POLICY_INTERPRETATION.value
    )
    builder.add_edge(
        AgentName.DOCUMENT_INTELLIGENCE.value, AgentName.MEDICAL_VERIFICATION.value
    )
    builder.add_edge(
        AgentName.POLICY_INTERPRETATION.value, AgentName.ANOMALY_DETECTION.value
    )
    builder.add_edge(
        AgentName.MEDICAL_VERIFICATION.value, AgentName.ANOMALY_DETECTION.value
    )
    builder.add_edge(
        AgentName.ANOMALY_DETECTION.value, AgentName.EXPENSE_ASSESSMENT.value
    )
    builder.add_edge(AgentName.EXPENSE_ASSESSMENT.value, "report_aggregator")
    builder.add_edge("report_aggregator", END)

    return builder.compile()


def has_failed_or_incomplete_agents(state: ClaimState) -> bool:
    """Return True if any required agent failed, was skipped, or did not complete."""
    statuses = state.get("agent_statuses", {})
    for agent_name in AgentName:
        result = statuses.get(agent_name)
        if result is None or result.status not in _SUCCESS_STATUSES:
            return True
    return False


async def run_claim_assessment(
    claim: Claim,
    documents: list[Document],
    *,
    agent_runners: dict[AgentName, AgentRunner] | None = None,
) -> tuple[Claim, ClaimState]:
    """Execute the LangGraph workflow and return updated Claim and final ClaimState."""
    graph = build_assessment_workflow(agent_runners=agent_runners)
    initial_state = create_initial_claim_state(claim=claim, documents=documents)
    final_state: ClaimState = await graph.ainvoke(initial_state)

    report = final_state.get("assessment_report")
    is_completed = (
        report is not None
        and report.assessment_outcome == AssessmentOutcome.COMPLETED
        and not has_failed_or_incomplete_agents(final_state)
    )
    next_status = (
        ClaimStatus.PENDING_HUMAN_REVIEW if is_completed else ClaimStatus.FAILED
    )
    updated_claim = claim.model_copy(update={"status": next_status})
    return updated_claim, final_state
