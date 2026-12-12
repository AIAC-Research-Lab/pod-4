"""Shared enumerations used across schemas, LangGraph state, and agents."""

from enum import Enum


class ClaimStatus(str, Enum):
    """Lifecycle status of a claim.

    Note: MediClaim AI never autonomously sets final approval or rejection.
    """

    SUBMITTED = "submitted"
    PROCESSING = "processing"
    PENDING_HUMAN_REVIEW = "pending_human_review"
    HUMAN_REVIEWED = "human_reviewed"
    FAILED = "failed"


class DocumentType(str, Enum):
    """Supported medical and insurance document categories."""

    HOSPITAL_BILL = "hospital_bill"
    DISCHARGE_SUMMARY = "discharge_summary"
    PRESCRIPTION = "prescription"
    POLICY_DOCUMENT = "policy_document"
    DIAGNOSTIC_REPORT = "diagnostic_report"
    OTHER = "other"


class AgentName(str, Enum):
    """Canonical identifiers for the five assessment agents."""

    DOCUMENT_INTELLIGENCE = "document_intelligence"
    MEDICAL_VERIFICATION = "medical_verification"
    POLICY_INTERPRETATION = "policy_interpretation"
    ANOMALY_DETECTION = "anomaly_detection"
    EXPENSE_ASSESSMENT = "expense_assessment"


class AgentExecutionStatus(str, Enum):
    """Execution status reported by each agent run."""

    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    COMPLETED_WITH_WARNINGS = "completed_with_warnings"
    FAILED = "failed"
    SKIPPED = "skipped"


class FindingSeverity(str, Enum):
    """Severity scale for evidence-backed findings."""

    INFO = "info"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class AssessmentOutcome(str, Enum):
    """Overall execution completeness of the multi-agent assessment workflow."""

    COMPLETED = "completed"
    PARTIALLY_COMPLETED = "partially_completed"
    FAILED = "failed"


class FinancialCalculationStatus(str, Enum):
    """Distinguishes calculated monetary values from uncalculated or failed states."""

    CALCULATED = "calculated"
    NOT_CALCULATED = "not_calculated"
    FAILED = "failed"
