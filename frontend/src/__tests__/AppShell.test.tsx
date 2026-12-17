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
    expect(screen.getByText(/Mock Agents \(Read-only\)/i)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Mock Agents/i })).toBeNull()
    expect(screen.getByText(/USE_MOCK_AGENTS/i)).toBeInTheDocument()
    expect(screen.getByText(/backend\/\.env/i)).toBeInTheDocument()
    expect(screen.getByText(/requires backend restart/i)).toBeInTheDocument()
    expect(screen.getByText(/Local Dev Store/i)).toBeInTheDocument()
  })

  it('shows Real Agents (Read-only) badge when backend mock_agents is false', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      new Response(
        JSON.stringify({
          status: 'ok',
          app_name: 'MediClaim AI',
          environment: 'development',
          mock_agents: false,
          supabase_enabled: false,
        }),
        {
          status: 200,
          headers: { 'content-type': 'application/json' },
        },
      ),
    )

    renderApp()

    await waitFor(() => {
      expect(screen.getByText(/API: OK/i)).toBeInTheDocument()
    })
    expect(screen.getByText(/Real Agents \(Read-only\)/i)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Real Agents/i })).toBeNull()
    expect(screen.getByText(/Real 5-agent pipeline active/i)).toBeInTheDocument()
    expect(screen.getByText(/USE_MOCK_AGENTS/i)).toBeInTheDocument()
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
