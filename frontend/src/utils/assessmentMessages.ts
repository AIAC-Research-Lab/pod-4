const MOCK_MODE_DIAGNOSTICS = new Set([
  'MOCK_MODE: Frontend mock store active; no backend assessment executed.',
  'MOCK_MODE: Frontend mock fixture active while backend is offline.',
  'MOCK_MODE: Executed frontend mock assessment while backend is unavailable.',
])

export function examinerAssessmentMessages(messages: string[]): string[] {
  return messages
    .map((message) => message.trim())
    .filter((message) => message.length > 0)
    .filter((message) => !MOCK_MODE_DIAGNOSTICS.has(message))
    .map((message) => message.replace(/^MOCK_MODE:\s*/, ''))
}
