import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { AppRoutes } from '../App'

function renderApp(initialEntries: string[] = ['/']) {
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: {
        retry: false,
      },
    },
  })

  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={initialEntries}>
        <AppRoutes />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

describe('AppShell & HealthStatusBadge', () => {
  beforeEach(() => {
    vi.stubEnv('VITE_USE_MOCK_API', 'false')
  })

  afterEach(() => {
    vi.unstubAllEnvs()
    vi.restoreAllMocks()
  })

  it('renders advisory guardrails and online mock-mode health badge', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      new Response(
        JSON.stringify({
          status: 'ok',
          app_name: 'MediClaim AI',
          environment: 'development',
          mock_agents: true,
          supabase_enabled: false,
        }),
        {
          status: 200,
          headers: { 'content-type': 'application/json' },
        },
      ),
    )

    renderApp()

    expect(
      screen.getByText(/Advisory Human-in-the-Loop Platform/i),
    ).toBeInTheDocument()
    expect(screen.getByText(/Synthetic Data Only/i)).toBeInTheDocument()

    await waitFor(() => {
      expect(screen.getByText(/API: OK/i)).toBeInTheDocument()
    })
    expect(screen.getByText(/Mock Agents/i)).toBeInTheDocument()
    expect(screen.getByText(/Local Dev Store/i)).toBeInTheDocument()
  })

  it('shows Backend Offline state when /health fails', async () => {
    vi.spyOn(globalThis, 'fetch').mockRejectedValue(
      new Error('Connection refused'),
    )

    renderApp()

    await waitFor(() => {
      expect(screen.getByText(/Backend Offline/i)).toBeInTheDocument()
    })
    expect(screen.getByRole('button', { name: /Retry/i })).toBeInTheDocument()
  })

  it('does not present mock health data as a connected backend', async () => {
    vi.stubEnv('VITE_USE_MOCK_API', 'true')

    renderApp()

    expect(await screen.findByText(/Backend not checked/i)).toBeInTheDocument()
    expect(screen.getByText(/Frontend Mock API/i)).toBeInTheDocument()
    expect(screen.queryByText(/API: OK/i)).toBeNull()
    expect(screen.getByText(/Synthetic Data Only/i)).toBeInTheDocument()
  })
})
