import type { HealthResponse } from '../types/api'
import { isMockApiEnabled, requestJson } from './client'
import { mockFetchHealth } from './mockService'

export function fetchHealth(signal?: AbortSignal): Promise<HealthResponse> {
  if (isMockApiEnabled()) {
    return mockFetchHealth()
  }
  return requestJson<HealthResponse>('/health', {
    method: 'GET',
    signal,
  })
}
