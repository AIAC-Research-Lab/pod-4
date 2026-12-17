import type {
  AgentName,
  AgentResult,
  AssessmentReport,
  ClaimStatusResponse,
  Finding,
} from '../types/api'

export function getAssessmentAgentResults(
  report?: AssessmentReport,
  status?: ClaimStatusResponse,
): Partial<Record<AgentName, AgentResult>> {
  return {
    ...report?.agent_results,
    ...status?.agent_statuses,
  }
}

export function getAssessmentFindings(
  report?: AssessmentReport,
  status?: ClaimStatusResponse,
): Finding[] {
  const findings = [
    ...(report?.findings ?? []),
    ...Object.values(report?.agent_results ?? {}).flatMap(
      (result) => result.findings,
    ),
    ...Object.values(status?.agent_statuses ?? {}).flatMap(
      (result) => result.findings,
    ),
  ]
  return [
    ...new Map(
      findings.map((finding) => [finding.finding_id, finding]),
    ).values(),
  ]
}
